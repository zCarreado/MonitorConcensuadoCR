"""Clasificador que corre LOCALMENTE (el texto de la persona nunca sale de este proceso).

Carga lo que dejó la fase 2 en salidas/<modelo>/:
  - baseline: modelo.joblib (TF-IDF + regresión logística)
  - beto/roberta: carpeta modelo/ (transformers; requiere torch)
y aplica la temperatura de calibración de calibracion.json.
"""
import json
from pathlib import Path

import numpy as np
from scipy.special import softmax

from src import config as C


class ClasificadorLocal:
    def __init__(self, directorio):
        d = Path(directorio)
        self.nombre = d.name
        cal = d / "calibracion.json"
        self.T = float(json.loads(cal.read_text())["temperatura"]) if cal.exists() else 1.0
        self._tipo = None
        if (d / "modelo.joblib").exists():
            import joblib
            obj = joblib.load(d / "modelo.joblib")
            self._vec, self._clf = obj["vec"], obj["clf"]
            self._tipo = "sklearn"
        elif (d / "modelo").is_dir():
            import torch
            from transformers import AutoModelForSequenceClassification, AutoTokenizer
            self._tok = AutoTokenizer.from_pretrained(d / "modelo")
            self._hf = AutoModelForSequenceClassification.from_pretrained(d / "modelo").eval()
            self._torch = torch
            self._tipo = "hf"
        else:
            raise FileNotFoundError(f"No hay modelo en {d} (se esperaba modelo.joblib o la carpeta modelo/). "
                                    "¿Ya corriste la fase 2?")

    def _logits(self, texto: str) -> np.ndarray:
        if self._tipo == "sklearn":
            proba = self._clf.predict_proba(self._vec.transform([texto]))[0]
            completo = np.zeros(len(C.CLASES))
            completo[[C.CLASES.index(k) for k in self._clf.classes_]] = proba
            return np.log(np.clip(completo, 1e-12, 1.0))
        enc = self._tok(texto, truncation=True, max_length=256, return_tensors="pt")
        with self._torch.no_grad():
            return self._hf(**enc).logits[0].numpy()

    def clasificar_largo(self, texto: str, ventana: int = 120, max_ventanas: int = 400) -> dict:
        """Clasifica un texto largo por ventanas de `ventana` palabras (con solapamiento del 20 %) y devuelve el resultado
        de la ventana de mayor riesgo; p_algo es el máximo entre ventanas. Los modelos de transformers solo ven ~256
        tokens, así que sin esto un texto largo se analizaría únicamente en su comienzo."""
        palabras = texto.split()
        if len(palabras) <= ventana:
            r = self.clasificar(texto)
            r["ventanas"] = 1
            return r
        paso = max(1, int(ventana * 0.8))
        mejor, max_algo, n = None, 0.0, 0
        for ini in range(0, len(palabras), paso):
            r = self.clasificar(" ".join(palabras[ini:ini + ventana]))
            n += 1
            max_algo = max(max_algo, r["p_algo"])
            if mejor is None or r["p_alto"] > mejor["p_alto"]:
                mejor = r
            if n >= max_ventanas or ini + ventana >= len(palabras):
                break
        mejor = dict(mejor)
        mejor["p_algo"], mejor["ventanas"] = max_algo, n
        return mejor

    def clasificar(self, texto: str) -> dict:
        p = softmax(self._logits(texto) / self.T)
        alto = [i for i, k in enumerate(C.CLASES) if k >= C.NIVEL_ALTO_MIN]
        algo = [i for i, k in enumerate(C.CLASES) if k >= 1]
        return {"probs": [float(x) for x in p], "nivel_pred": int(C.CLASES[int(p.argmax())]),
                "p_alto": float(p[alto].sum()), "p_algo": float(p[algo].sum()), "modelo": self.nombre}
