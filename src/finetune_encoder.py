"""Afinamiento supervisado de un codificador en español (BETO, RoBERTa-BNE, ...).

Pérdida: entropía cruzada ponderada por clase (pesos inversos a la frecuencia).
Parada temprana y selección del mejor punto por F1 macro en validación.
Guarda logits de val y test, que luego usan calibrate.py, thresholds.py y evaluate.py.

Uso (GPU recomendada, p. ej. Colab):
    python -m src.finetune_encoder --nombre beto    --modelo dccuchile/bert-base-spanish-wwm-cased
    python -m src.finetune_encoder --nombre roberta --modelo PlanTL-GOB-ES/roberta-base-bne
Verifica en Hugging Face que los identificadores de modelo sigan vigentes.
"""
import argparse
from pathlib import Path

import numpy as np
import pandas as pd
import torch
from sklearn.metrics import f1_score
from torch import nn
from transformers import (AutoModelForSequenceClassification, AutoTokenizer, DataCollatorWithPadding,
                          EarlyStoppingCallback, Trainer, TrainingArguments, set_seed)

from src import config as C


class TextosDS(torch.utils.data.Dataset):
    def __init__(self, textos, etiquetas, tok, max_len):
        self.enc = tok(list(textos), truncation=True, max_length=max_len)
        self.y = [C.CLASES.index(int(y)) for y in etiquetas]

    def __len__(self):
        return len(self.y)

    def __getitem__(self, i):
        item = {k: v[i] for k, v in self.enc.items()}
        item["labels"] = self.y[i]
        return item


class EntrenadorPonderado(Trainer):
    def __init__(self, *args, pesos=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.pesos = pesos

    def compute_loss(self, model, inputs, return_outputs=False, **kwargs):
        labels = inputs.pop("labels")
        outputs = model(**inputs)
        w = self.pesos.to(outputs.logits.device)
        loss = nn.CrossEntropyLoss(weight=w)(outputs.logits, labels)
        return (loss, outputs) if return_outputs else loss


def pesos_de_clase(y, peso_max):
    conteo = np.bincount([C.CLASES.index(int(v)) for v in y], minlength=len(C.CLASES)).astype(float)
    conteo[conteo == 0] = 1.0
    w = conteo.sum() / (len(C.CLASES) * conteo)
    return torch.tensor(np.minimum(w, peso_max), dtype=torch.float)


def metricas(pred):
    y = pred.label_ids
    p = pred.predictions.argmax(-1)
    return {"macro_f1": f1_score(y, p, average="macro", labels=list(range(len(C.CLASES))), zero_division=0)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--modelo", required=True, help="identificador en Hugging Face")
    ap.add_argument("--nombre", required=True, help="nombre de la carpeta de salida (p. ej. beto)")
    ap.add_argument("--epocas", type=int, default=6)
    ap.add_argument("--lr", type=float, default=2e-5)
    ap.add_argument("--batch", type=int, default=16)
    ap.add_argument("--max_len", type=int, default=256)
    ap.add_argument("--peso_max", type=float, default=10.0)
    ap.add_argument("--semilla", type=int, default=C.SEMILLA)
    args = ap.parse_args()

    set_seed(args.semilla)
    tr = pd.read_csv(C.SPLITS / "train.csv")
    va = pd.read_csv(C.SPLITS / "val.csv")
    te = pd.read_csv(C.SPLITS / "test.csv")

    tok = AutoTokenizer.from_pretrained(args.modelo)
    modelo = AutoModelForSequenceClassification.from_pretrained(args.modelo, num_labels=len(C.CLASES))
    ds_tr = TextosDS(tr[C.COL_TEXTO], tr[C.COL_NIVEL], tok, args.max_len)
    ds_va = TextosDS(va[C.COL_TEXTO], va[C.COL_NIVEL], tok, args.max_len)
    ds_te = TextosDS(te[C.COL_TEXTO], te[C.COL_NIVEL], tok, args.max_len)

    out = Path(C.SALIDAS) / args.nombre
    out.mkdir(parents=True, exist_ok=True)
    targs = TrainingArguments(
        output_dir=str(out / "ckpt"),
        num_train_epochs=args.epocas,
        learning_rate=args.lr,
        per_device_train_batch_size=args.batch,
        per_device_eval_batch_size=args.batch * 2,
        weight_decay=0.01,
        warmup_ratio=0.1,
        eval_strategy="epoch",
        save_strategy="epoch",
        save_total_limit=2,
        load_best_model_at_end=True,
        metric_for_best_model="macro_f1",
        greater_is_better=True,
        fp16=torch.cuda.is_available(),
        seed=args.semilla,
        report_to="none",
    )
    trainer = EntrenadorPonderado(
        model=modelo, args=targs, train_dataset=ds_tr, eval_dataset=ds_va,
        data_collator=DataCollatorWithPadding(tok), compute_metrics=metricas,
        callbacks=[EarlyStoppingCallback(early_stopping_patience=2)],
        pesos=pesos_de_clase(tr[C.COL_NIVEL], args.peso_max),
    )
    trainer.train()
    trainer.save_model(str(out / "modelo"))          # mejor punto por F1 de validacion; lo usa la app (fase 4)
    tok.save_pretrained(str(out / "modelo"))

    for nombre, ds, d in [("val", ds_va, va), ("test", ds_te, te)]:
        pred = trainer.predict(ds)
        np.save(out / f"{nombre}_logits.npy", pred.predictions)
        np.save(out / f"{nombre}_y.npy", d[C.COL_NIVEL].values)
    print(f"Logits guardados en {out}. Siguiente paso: calibrate, thresholds y evaluate.")


if __name__ == "__main__":
    main()
