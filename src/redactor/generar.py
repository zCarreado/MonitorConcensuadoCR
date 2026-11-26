"""Redactor de mensajes: LLM afinado (LoRA) con verificación y mensaje de respaldo.

Flujo de `Redactor.redactar(estructura)`:
  1. valida la estructura mínima (rechaza cualquier dato extra);
  2. si el backend es "lora": genera con el modelo, verifica el mensaje y reintenta hasta `max_intentos`;
  3. si ningún intento pasa el verificador (o el backend es "respaldo"): usa el mensaje de respaldo
     configurado (config/mensajes_respaldo.csv), que requiere revisión profesional para uso real.
Las rutas de atención NO las escribe el modelo: el que llama las inserta con `rutas.insertar`.
"""
import csv

from src import config as C
from src.pendientes import PendienteError, es_pendiente
from src.redactor.construir_prompt import cargar_instruccion, construir_prompt
from src.redactor.esquema import validar_estructura
from src.redactor.reglas import cargar_reglas
from src.redactor.verificador import verificar

DEMO_MENSAJES = {
    "prioritario": ("[DEMOSTRACIÓN, no usar con personas reales] Hola. Hemos recibido una señal que sugiere que "
                    "alguien cercano a ti podría estar pasando por un momento muy difícil. Te pedimos que te "
                    "acerques con calma, sin juzgar, y que escuches. Estos servicios pueden ayudar:\n{{RUTAS}}"),
    "atencion": ("[DEMOSTRACIÓN, no usar con personas reales] Hola. Quizá sea un buen momento para escribirle o "
                 "llamar a alguien cercano a ti y preguntarle cómo se siente, con calma y sin juzgar."),
}


class Redactor:
    def __init__(self, backend="respaldo", reglas=None, demo=False, respaldo_csv=None, instruccion=None,
                 modelo_base=None, adapter_dir=None, max_intentos=3, categorias=None):
        self.backend = backend
        self.demo = demo
        self.reglas = reglas or cargar_reglas(demo=demo)
        self.respaldo_csv = respaldo_csv or (C.CONFIG / "mensajes_respaldo.csv")
        self.modelo_base, self.adapter_dir = modelo_base, adapter_dir
        self.max_intentos = max_intentos
        self.categorias = categorias
        self._instruccion = instruccion
        self._lora = None
        if backend == "lora" and not (modelo_base and adapter_dir):
            raise ValueError("El backend 'lora' necesita modelo_base y adapter_dir")

    # ---------- respaldo ----------
    def respaldo(self, banda: str) -> str:
        with open(self.respaldo_csv, encoding="utf-8", newline="") as f:
            for fila in csv.DictReader(f):
                if fila["nivel_banda"] == banda and fila["mensaje"].strip() and not es_pendiente(fila["mensaje"]):
                    if fila.get("solo_demostracion", "").strip().lower() == "true" and not self.demo:
                        raise PendienteError(
                            f"config/mensajes_respaldo.csv: el mensaje para '{banda}' es ficticio, solo para demostración"
                        )
                    return fila["mensaje"].strip()
        if self.demo:
            return DEMO_MENSAJES[banda]
        raise PendienteError(f"config/mensajes_respaldo.csv: falta el mensaje de respaldo para '{banda}'")

    # ---------- LoRA ----------
    def _cargar_lora(self):
        import torch
        from peft import PeftModel
        from transformers import AutoModelForCausalLM, AutoTokenizer
        tok = AutoTokenizer.from_pretrained(self.adapter_dir)
        dtype = torch.bfloat16 if torch.cuda.is_available() else torch.float32
        base = AutoModelForCausalLM.from_pretrained(self.modelo_base, torch_dtype=dtype)
        modelo = PeftModel.from_pretrained(base, self.adapter_dir)
        if torch.cuda.is_available():
            modelo = modelo.to("cuda")
        modelo.eval()
        self._lora = (modelo, tok, torch)

    def _generar(self, prompt: str, muestreo: bool) -> str:
        if self._lora is None:
            self._cargar_lora()
        modelo, tok, torch = self._lora
        ids = tok(prompt, return_tensors="pt").to(modelo.device)
        with torch.no_grad():
            out = modelo.generate(**ids, max_new_tokens=320, do_sample=muestreo,
                                  temperature=0.7 if muestreo else None, top_p=0.9 if muestreo else None,
                                  pad_token_id=tok.pad_token_id or tok.eos_token_id)
        texto = tok.decode(out[0][ids["input_ids"].shape[1]:], skip_special_tokens=True)
        return texto.split("###")[0].strip()

    # ---------- API ----------
    def redactar(self, estructura: dict) -> dict:
        est = validar_estructura(estructura, categorias_permitidas=self.categorias)
        banda = est["nivel_banda"]
        intentos = []
        if self.backend == "lora":
            if self._instruccion is None:
                self._instruccion = cargar_instruccion()
            prompt = construir_prompt(self._instruccion, est)
            for i in range(self.max_intentos):
                msg = self._generar(prompt, muestreo=i > 0)
                viol = verificar(msg, banda, self.reglas)
                intentos.append(viol)
                if not viol:
                    return {"mensaje": msg, "origen": "lora", "violaciones": intentos}
        msg = self.respaldo(banda)
        viol = verificar(msg, banda, self.reglas)
        if viol:      # un mensaje de respaldo defectuoso es un error de configuración, no se envía
            raise PendienteError(f"El mensaje de respaldo para '{banda}' no pasa el verificador: {viol}")
        return {"mensaje": msg, "origen": "respaldo", "violaciones": intentos}
