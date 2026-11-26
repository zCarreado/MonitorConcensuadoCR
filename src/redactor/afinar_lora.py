"""Ajuste supervisado (SFT) con LoRA del modelo redactor. Requiere GPU, torch, transformers y peft.

Aprende  P(mensaje | instrucción + estructura mínima)  con la pérdida solo sobre los tokens del mensaje.

Uso (ejemplo; el modelo base lo elige el equipo según licencia y recursos):
    python -m src.redactor.afinar_lora --modelo_base "<id del modelo en Hugging Face>" --nombre redactor
Antes: python -m src.redactor.preparar_pares
NOTA: este script no se pudo ejecutar donde se preparó (sin GPU/torch/internet). Pruébalo primero con
--epocas 1 y pocos pares.
"""
import argparse
import json
from pathlib import Path

import torch
from peft import LoraConfig, get_peft_model
from transformers import (AutoModelForCausalLM, AutoTokenizer, EarlyStoppingCallback, Trainer,
                          TrainingArguments, set_seed)

from src import config as C
from src.redactor.construir_prompt import cargar_instruccion, construir_prompt


def leer_jsonl(ruta):
    return [json.loads(l) for l in Path(ruta).read_text(encoding="utf-8").splitlines() if l.strip()]


class ParesDS(torch.utils.data.Dataset):
    def __init__(self, items, tok, instruccion, max_len):
        self.ej = []
        for it in items:
            p = tok(construir_prompt(instruccion, it["estructura"]), add_special_tokens=True)["input_ids"]
            m = tok(it["mensaje"], add_special_tokens=False)["input_ids"] + [tok.eos_token_id]
            ids = (p + m)[:max_len]
            labels = ([-100] * len(p) + m)[:max_len]          # pérdida solo en el mensaje
            self.ej.append({"input_ids": ids, "labels": labels})

    def __len__(self):
        return len(self.ej)

    def __getitem__(self, i):
        return self.ej[i]


def collate(batch, pad_id):
    n = max(len(b["input_ids"]) for b in batch)
    ids = torch.tensor([b["input_ids"] + [pad_id] * (n - len(b["input_ids"])) for b in batch])
    lab = torch.tensor([b["labels"] + [-100] * (n - len(b["labels"])) for b in batch])
    att = torch.tensor([[1] * len(b["input_ids"]) + [0] * (n - len(b["input_ids"])) for b in batch])
    return {"input_ids": ids, "labels": lab, "attention_mask": att}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--modelo_base", required=True)
    ap.add_argument("--nombre", default="redactor")
    ap.add_argument("--epocas", type=int, default=3)
    ap.add_argument("--lr", type=float, default=2e-4)
    ap.add_argument("--batch", type=int, default=4)
    ap.add_argument("--max_len", type=int, default=768)
    ap.add_argument("--r", type=int, default=16)
    ap.add_argument("--alfa", type=int, default=32)
    ap.add_argument("--dropout", type=float, default=0.05)
    ap.add_argument("--semilla", type=int, default=C.SEMILLA)
    args = ap.parse_args()

    if not torch.cuda.is_available():
        raise SystemExit("No se detectó CUDA. Instala PyTorch con soporte para tu GPU antes de afinar el redactor.")

    set_seed(args.semilla)
    tok = AutoTokenizer.from_pretrained(args.modelo_base)
    if tok.pad_token is None:
        tok.pad_token = tok.eos_token
    dtype = torch.bfloat16 if torch.cuda.is_available() else torch.float32
    modelo = AutoModelForCausalLM.from_pretrained(args.modelo_base, torch_dtype=dtype)
    modelo = get_peft_model(modelo, LoraConfig(r=args.r, lora_alpha=args.alfa, lora_dropout=args.dropout,
                                               target_modules="all-linear", task_type="CAUSAL_LM"))
    modelo.print_trainable_parameters()

    instr = cargar_instruccion()
    tr = ParesDS(leer_jsonl(C.DATOS_REDACTOR / "train.jsonl"), tok, instr, args.max_len)
    va = ParesDS(leer_jsonl(C.DATOS_REDACTOR / "val.jsonl"), tok, instr, args.max_len)
    out = Path(C.SALIDAS) / args.nombre
    targs = TrainingArguments(
        output_dir=str(out / "ckpt"), num_train_epochs=args.epocas, learning_rate=args.lr,
        per_device_train_batch_size=args.batch, per_device_eval_batch_size=args.batch,
        eval_strategy="epoch", save_strategy="epoch", save_total_limit=2, load_best_model_at_end=True,
        metric_for_best_model="eval_loss", greater_is_better=False, warmup_ratio=0.05,
        bf16=torch.cuda.is_available(), seed=args.semilla, report_to="none", remove_unused_columns=False,
    )
    trainer = Trainer(model=modelo, args=targs, train_dataset=tr, eval_dataset=va,
                      data_collator=lambda b: collate(b, tok.pad_token_id),
                      callbacks=[EarlyStoppingCallback(early_stopping_patience=2)])
    trainer.train()
    adapter = out / "adapter"
    modelo.save_pretrained(str(adapter))
    tok.save_pretrained(str(adapter))
    (adapter / "base_model.txt").write_text(args.modelo_base, encoding="utf-8")
    print(f"Adaptador guardado en {adapter}")


if __name__ == "__main__":
    main()
