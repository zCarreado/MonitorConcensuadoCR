#!/bin/sh
# Prueba de humo con datos sintéticos (solo scikit-learn; no requiere GPU ni internet).
set -e
python -m src.make_synthetic
python -m src.data_utils --entrada datos/dataset.csv
python -m src.baseline_tfidf
python -m src.calibrate --modelo baseline
python -m src.thresholds --modelo baseline
python -m src.evaluate --modelos baseline
