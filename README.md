# Asesor de Restaurante

Master's thesis artefact — a restaurant margin monitor with a fine-tuned receipt scanner.

A small restaurant tracks ingredient costs in a spreadsheet, but nobody updates it
after every delivery, so margins drift out of date without anyone noticing. This tool
closes that loop: photograph a receipt, and the ingredient prices, the dish margins
and the alerts all update themselves.

Two components:
- **Margin monitor** — reads a restaurant's own Excel workbook, works out the cost and
  margin of every dish, and flags margins that have dropped since last time.
- **Receipt scanner** — LayoutLMv3 fine-tuned over three rounds on 180 labelled
  receipts, extracting line items from receipt photos.

Pipeline: receipt photo → Tesseract OCR → LayoutLMv3 → line items → match against
ingredients → update prices → recompute margins → save to Excel.

Process documentation: see [PROCESS.md](PROCESS.md).
Contextual review: see [CONTEXTUAL_REVIEW.md](CONTEXTUAL_REVIEW.md).

---

## What makes this more than a wrapper

The workbook is not a template. `assign_sheets()` and `resolve_columns()` work out
which sheet holds ingredients and which column holds prices, using the Hungarian
algorithm over a blend of header similarity and column-content signals. A sheet called
"Productos para comprar" resolves to ingredients with no configuration.

Matching is precision-first throughout: a wrong price update is worse than a missed
one, because it silently corrupts the cost base the restaurant makes decisions from.
`best_match_unambiguous()` refuses to choose when two ingredients score too closely,
so a truncated line reading "Tortilla" is rejected rather than coin-flipping between
"Tortilla de maíz" and "Tortilla de harina".

Nothing is written without a backup. Every price update copies the previous version of
the workbook into `Restaurant/historial/` with a timestamp first.

---

## Setup

### 1. Clone with Git LFS

The trained models are stored in Git LFS. A plain clone only pulls pointer files and
the notebook fails with a confusing error when loading the model.

```bash
git lfs install
git clone <repo-url>
cd "Final Project Repo"
git lfs pull
```

Check it worked — the weights file should be hundreds of MB, not hundreds of bytes:

```bash
dir receipts_ml\modelo_recibos_v3
```

### 2. Tesseract OCR

Not a pip package, it has to be installed separately.

- Windows installer: https://github.com/UB-Mannheim/tesseract/wiki
- Install to the default location: `C:\Program Files\Tesseract-OCR\`
- **Tick the Spanish language pack during install** — the scanner runs with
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
pip install torch --index-url https://download.pytorch.org/whl/cu124
```

The separate torch line installs the CUDA build. CPU-only works but the scanner takes
a few seconds per receipt instead of a fraction of one. `api/requirements.txt` covers
the margin pipeline only; the scanner also needs `transformers`, `pytesseract`,
`Pillow` and `PyMuPDF`.

---

## Running it

Open `Restaurant/asesor_restaurante_en(NEW).ipynb`:

```bash
conda activate receipts
cd Restaurant
python -m notebook
```

### Cell run order

The notebook is not run-all safe. From a fresh kernel run cells 1 to 6 in order.

| Cell | What it does |
|------|--------------|
| 1  | Libraries |
| 2  | Configuration and paths — finds the repo root, picks which model to load |
| 3  | Imports the matching engine, vocabulary, loader and margins from `api/restaurant_core.py` |
| 4  | Snapshot and alerts — `make_snapshot()`, `detect_alerts()` |
| 5  | Run — loads the workbook, shows how it was interpreted, prints margins and alerts |
| 6  | ML scanner — imports `api/scanner.py`, defines `update_prices_from_receipt()` |
| 6b | Random receipt picker (testing only) |
| 7  | Validation: how the matcher handles realistic near-misses |
| 8  | Validation: row grouping tolerance across a sample (defines `_ocr`) |
| 9  | Corpus composition breakdown |
| 10 | Demo — scans a receipt, shows the proposed changes, then applies them |
| 11 | Validation: row tolerance on a single receipt (needs cell 8 first) |
| 12 | Validation: adaptive tolerance vs a fixed value |
| 13 | Batch evaluation over the whole corpus |

Cells 7 to 13 are validation and demo cells, run individually afterwards. Cells 11 and
12 need cell 8 first, since that is where `_ocr` is defined.

Cell 2 prints every resolved path with OK or FALTA, and is the single place that
decides which model version loads. If anything reads FALTA, stop there — later cells
fail in less obvious ways.

### Quick demo

After cell 6:

```python
ruta = os.path.join(str(REPO_ROOT / "Restaurant" / "recibos_demo"), "IMG_2828.JPG")
items = scan_receipt(ruta)
update_prices_from_receipt(items=items, dry_run=True)
```

`dry_run=True` shows which prices would change without touching the workbook. Drop it
to write for real.

First scan takes 10-20 seconds while the model loads, then it stays cached.

---

## Folder structure
Final Project Repo/
+-- api/
| +-- restaurant_core.py matching engine, vocabulary, loader, margins
| +-- scanner.py OCR + model inference + price matching
| +-- main.py FastAPI backend (exploratory, not part of the artefact)
| +-- requirements.txt
+-- Restaurant/
| +-- asesor_restaurante_en(NEW).ipynb main notebook
| +-- costos_restaurante.xlsx example workbook
| +-- recibos_demo/ demo receipts
| +-- historial/ timestamped workbook backups
+-- receipts_ml/
| +-- modelo_recibos/ v1, kept for comparison
| +-- modelo_recibos_v2/ v2
| +-- modelo_recibos_v3/ v3, current
| +-- entrenamiento_recibos.ipynb training notebook
| +-- train_data_v3.json 180 labelled receipts
| +-- Receipt Scanner/ the receipt corpus
+-- Financial/
+-- app/ Streamlit version, superseded


`restaurant_core.py` and `scanner.py` live in `api/` and are imported by both the
notebook and the backend, so there is only ever one copy of the logic.

---

## The model

LayoutLMv3ForTokenClassification, fine-tuned from `microsoft/layoutlmv3-base`.
11 BIO labels: O, B/I-DESC, B/I-QTY, B/I-UNIT, B/I-PRICE, B/I-TOTAL.

| Version | Receipts | Global P/R | B-DESC recall | Pipeline |
|---------|----------|-----------|---------------|----------|
| v1 | 100 | 97% / 97% | — | — |
| v2 | 149 | 99% / 99% | 63% | 45% |
| v3 | 180 | 97% / 97% | 77% | **61%** |

The v3 test split is randomly redrawn and contains dense supermarket receipts, so it
is a harder test set than v2's — the two global figures are not directly comparable,
and the drop from 99% to 97% is not a regression. What matters is B-DESC recall, which
was the bottleneck, and the pipeline figure.

### Token accuracy is not pipeline accuracy

Measured across all 897 receipts, v2 scored 99% at the token level but only **45%** of
receipts yielded a usable description-and-price pair. That gap is the most useful
result in the project: a token-level metric rewards the model for labelling the
thousands of `O` tokens correctly, while the pipeline only works when the right tokens
land on the same row and parse.

Round 3 lifted that figure to **61%** — a 36% relative improvement from 31 additional
receipts. v3 also extracts 2.3 lines per receipt against v2's 1.7, with 61% of those
lines complete against 52%.

The gains are unevenly distributed. Snack receipts, the largest category at 377, rose
from 53% to 79%; toll receipts from 0% to 31%. Flight receipts fell from 46% to 31%,
the one clear regression, on a sample of 26.

This distinction is not novel: the ICDAR 2019 SROIE competition scores receipt
extraction at the field level rather than per token, for the same reason. See
[CONTEXTUAL_REVIEW.md](CONTEXTUAL_REVIEW.md).

### Known limitations

- **B-UNIT sits near 0%.** The corpus is consumer expense receipts, which rarely carry
  unit words. Where units do appear they are overwhelmingly SAT service codes and fuel
  litres, not the kg and pza a restaurant supplier uses.
- **Skew correction is a single global fit.** Photographs taken at an angle put the
  price column below its own description, which previously paired every price with the
  wrong item. Row grouping now corrects for page skew, but the fit is one straight line
  across the whole document, so it drifts near the page edges and can still separate a
  line item from its price at the bottom of a long receipt.
- **Descriptions are the bottleneck, not prices.** In a breakdown of incomplete lines,
  24 were missing a description against only 3 missing a price.
- **Matching is conservative by design.** Ingredients whose names are close to each
  other are rejected rather than guessed, so some genuine matches are missed.
- **The pipeline evaluation measures output, not correctness.** It counts a receipt as
  successful when it yields a description-and-price pair, and cannot detect whether the
  pair is correctly matched — a limitation that concealed the skew defect above until
  the extracted values were read against the source images by hand.