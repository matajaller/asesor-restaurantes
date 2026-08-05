# Asesor de Restaurante

Master's thesis project — restaurant margin monitor with an ML receipt scanner.

Two components:
- **Margin monitor** — reads an Excel file with ingredients, dishes and recipes,
  computes margins per dish and alerts when a margin drops 30% or more.
- **Receipt scanner** — LayoutLMv3 fine-tuned on 149 labeled receipts, extracts
  line items from receipt photos and updates ingredient prices from them.

Pipeline: receipt photo -> Tesseract OCR -> LayoutLMv3 -> line items ->
match against ingredients -> update prices -> recompute margins -> save to Excel.

---

## Setup

### 1. Clone with Git LFS

The trained models are stored in Git LFS. A plain clone only pulls pointer
files and the notebook will fail with a confusing error when loading the model.

```bash
git lfs install
git clone <repo-url>
cd "Final Project Repo"
git lfs pull
```

Check it worked — the file should be hundreds of MB, not a few hundred bytes:

```bash
dir receipts_ml\modelo_recibos_v2
```

### 2. Tesseract OCR

Not a pip package, it has to be installed separately.

- Download the Windows installer from
  https://github.com/UB-Mannheim/tesseract/wiki
- Install to the default location: `C:\Program Files\Tesseract-OCR\`
- **During install, tick the Spanish language pack** — the scanner runs with
  `lang="spa"` and returns nothing without it.

Verify:

```bash
tesseract --version
tesseract --list-langs
```

`spa` has to appear in that list.

### 3. Python environment

```bash
conda create -n receipts python=3.11
conda activate receipts
pip install -r api/requirements.txt
```

---

## Running the notebook

Open `Restaurant/asesor_restaurante_en(NEW).ipynb`:

```bash
conda activate receipts
cd Restaurant
python -m notebook
```

### Cell run order

The notebook is not run-all safe. From a fresh kernel run these in order:

| Cell | What it does |
|------|--------------|
| 1  | Libraries |
| 2  | Paths and configuration — finds the repo root, defines MODEL_PATH, RECIBOS_DIR, RESTAURANT_FILE |
| 3  | Imports the matching engine, vocabulary, loader and margins from `api/restaurant_core.py` |
| 4  | Snapshot and alerts — `make_snapshot()`, `detect_alerts()` |
| 5  | Run — loads the Excel, shows how it was interpreted, prints margins and alerts |
| 6  | ML scanner — imports `api/scanner.py`, defines `update_prices_from_receipt()` |
| 6b | Random receipt picker (testing only) |
| 7  | Validation: how the matcher handles realistic near-misses |
| 8  | Validation: row grouping tolerance across a sample (defines `_ocr`) |
| 9  | Corpus composition breakdown |
| 10 | Demo — scans a receipt, shows the proposed changes, then applies them |
| 11 | Validation: row tolerance on a single receipt (needs cell 8 first) |
| 12 | Validation: adaptive tolerance vs a fixed value |

From a fresh kernel run cells 1 to 6 in order. Cells 7 to 12 are validation and
demo cells that can be run individually afterwards — cells 11 and 12 need cell 8
first, since that is where `_ocr` is defined.

CELL 2 prints every resolved path with OK or FALTA. If anything reads FALTA,
stop there — later cells will fail in less obvious ways.

### Quick test

After cell 15:

```python
ruta = receta_aleatoria()
items = scan_receipt(ruta)
for it in items:
    print(it)
```

First scan takes 10-20 seconds while the model loads, then it stays cached.

To see which prices would change without writing anything to the Excel:

```python
update_prices_from_receipt(items=items, dry_run=True)
```

---

## Folder structure
Final Project Repo/
+-- api/
| +-- main.py FastAPI backend
| +-- scanner.py scanner logic, shared with the notebook
| +-- requirements.txt
+-- Restaurant/
| +-- asesor_restaurante_en.ipynb main notebook
| +-- costos_restaurante.xlsx template Excel
+-- receipts_ml/
| +-- modelo_recibos/ v1 model, kept for comparison
| +-- modelo_recibos_v2/ v2 model, current
| +-- entrenamiento_recibos.ipynb training notebook
| +-- Receipt Scanner/
| +-- Receipts (General)/Recibos/ 897 original receipts
| +-- receipts_png/ 1086 rendered PNGs
+-- Financial/
+-- app/ Streamlit version, kept as backup

`scanner.py` lives in `api/` and is imported by both the notebook and the
backend, so the two always run the same extraction code.

---

## Model

LayoutLMv3ForTokenClassification, fine-tuned from `microsoft/layoutlmv3-base`.
11 BIO labels: O, B/I-DESC, B/I-QTY, B/I-UNIT, B/I-PRICE, B/I-TOTAL.

| Version | Receipts | Global P/R |
|---------|----------|-----------|
| v1 | 100 | 97% / 97% |
| v2 | 149 | 99% / 99% |

### Known limitations

- **B-UNIT sits at 0%.** The training corpus is consumer expense receipts,
  which don't contain unit words (kg, pza, lt). Documented as a data
  limitation, not a bug.
- **Domain mismatch.** The corpus is 868 expense receipts — snack (377),
  gas (158), parking, taxi, tolls, software subscriptions — and contains no
  supplier invoices. The reported accuracy is measured on single-purchase
  consumer receipts, not on the multi-line supplier invoices the restaurant
  tool consumes in production. A third training round on supplier invoices
  is planned to measure and close this gap.
- `row_tol=40` in `_group_line_items()` was tuned against consumer receipts
  and will need re-tuning for denser invoice layouts.

---

## Current status

Working:
- Margin monitor, end to end in the notebook
- Receipt scanner, end to end in the notebook
- Price matching with a confidence threshold (`min_score`, default 0.6)

In progress:
- FastAPI backend deployed at https://asesor-restaurantes.onrender.com —
  the endpoints respond, but `/margins` still uses a simplified calculation
  and the scanner endpoint needs a host with more memory than the current
  plan provides
- Bubble.io frontend — login page done, remaining pages not built yet

The notebook is the working demo. The hosted app is not finished.