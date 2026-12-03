"""
scanner.py — receipt scanner pulled out of CELL 15 so the notebook and the API
run the same code instead of keeping two copies in sync.
"""

import os
import re
import platform
import difflib
import threading

# ---- configuration ----
# MODEL_DIR for a local folder, MODEL_REPO for a Hugging Face Hub repo id.
# Hub is the safer one on a server — Git LFS pointers don't resolve there.
MODEL_DIR = os.getenv(
    "MODEL_DIR",
    os.path.join(os.path.dirname(__file__), "..", "receipts_ml", "modelo_recibos_v3"),
)
MODEL_REPO = os.getenv("MODEL_REPO", "").strip()

# tesseract is already on PATH on Linux, only Windows needs the explicit path
if platform.system() == "Windows":
    import pytesseract
    pytesseract.pytesseract.tesseract_cmd = r"C:\Program Files\Tesseract-OCR\tesseract.exe"


# ---- model loading ----
# cached at module level — reloading per scan costs ~1.5 GB on every request
_MODEL = None
_PROCESSOR = None
_LOAD_LOCK = threading.Lock()
_LOAD_FAILED = False


def _load_scanner():
    """Load model + processor once, return the cached pair after that."""
    global _MODEL, _PROCESSOR, _LOAD_FAILED

    if _MODEL is not None:
        return _MODEL, _PROCESSOR
    if _LOAD_FAILED:
        return None, None

    with _LOAD_LOCK:
        # another thread may have finished loading while this one waited
        if _MODEL is not None:
            return _MODEL, _PROCESSOR
        if _LOAD_FAILED:
            return None, None

        from transformers import AutoConfig, AutoProcessor
        from transformers import LayoutLMv3ForTokenClassification, LiltForTokenClassification
        import torch

        source = MODEL_REPO if MODEL_REPO else MODEL_DIR
        if not MODEL_REPO and not os.path.isdir(MODEL_DIR):
            print(f"[scanner] {MODEL_DIR} no encontrado.")
            _LOAD_FAILED = True
            return None, None

        try:
            # cap the threads — on a shared vCPU the default pool just fights itself
            torch.set_num_threads(int(os.getenv("TORCH_THREADS", "1")))

            # pick the class from the checkpoint, loading LiLT weights into a
            # LayoutLMv3 shell silently initialises the whole network at random
            cfg = AutoConfig.from_pretrained(source)
            clase = (LiltForTokenClassification if cfg.model_type == "lilt"
                     else LayoutLMv3ForTokenClassification)
            mdl = clase.from_pretrained(source)
            print(f"[scanner] Arquitectura: {cfg.model_type}")
            prc = AutoProcessor.from_pretrained(source, apply_ocr=False)
            device = "cuda" if torch.cuda.is_available() else "cpu"

            _MODEL = mdl.to(device).eval()
            _PROCESSOR = prc
            print(f"[scanner] Scanner ML cargado desde {source} en {device}.")
            return _MODEL, _PROCESSOR
        except Exception as e:
            print(f"[scanner] Fallo al cargar el modelo: {e}")
            _LOAD_FAILED = True
            return None, None


def warmup():
    """Preload at API startup so the first real scan isn't the slow one."""
    return _load_scanner()[0] is not None


# ---- inference ----
def _predict_labels(mdl, prc, words, boxes, ruta_img=None):
    """
    Token labels for one page.

    LayoutLMv3 trained on real receipt images, so it gets the real page when
    one is available — feeding it a blank sheet is a train/inference mismatch.
    LiLT has no vision stream at all, so its image tensor is dropped.
    """
    from PIL import Image
    import torch

    device = next(mdl.parameters()).device
    boxes = [[max(0, min(1000, c)) for c in b] for b in boxes]

    if ruta_img and os.path.exists(ruta_img):
        img = Image.open(ruta_img).convert("RGB")
    else:
        img = Image.new("RGB", (224, 224), "white")

    enc = prc(img, words, boxes=boxes, truncation=True,
              padding="max_length", max_length=512, return_tensors="pt")
    wids = enc.word_ids(0)

    es_lilt = getattr(mdl.config, "model_type", "") == "lilt"
    enc = {k: v.to(device) for k, v in enc.items()
           if not (es_lilt and k == "pixel_values")}

    with torch.no_grad():
        logits = mdl(**enc).logits[0]

    id2label = mdl.config.id2label
    labels, seen = ["O"] * len(words), set()
    for pos, wid in enumerate(wids):
        if wid is not None and wid not in seen:
            labels[wid] = id2label[int(logits[pos].argmax())]
            seen.add(wid)
    return labels


def _group_line_items(words, boxes, labels, row_tol=None):
    # group tokens into rows by vertical center, then read each row left to right
    #
    # row_tol scales to the document instead of being a fixed number: a dense
    # restaurant bill has short boxes and needs a tight tolerance, a sparse gas
    # receipt has tall ones and needs a loose one. A fixed value fits whichever
    # document type happened to be sampled most.
    if row_tol is None:
        alturas = sorted(b[3] - b[1] for b in boxes if b[3] > b[1])
        if alturas:
            mediana = alturas[len(alturas) // 2]
            row_tol = max(8, min(40, int(mediana * 1.2)))
        else:
            row_tol = 15
    # receipts photographed at an angle put the price column systematically
    # above or below its own description, so a token's raw y is not its row.
    # fit the skew across the page and group by the deskewed y instead.
    inclinacion = 0.0
    if len(boxes) >= 8:
        xs = [(b[0] + b[2]) / 2 for b in boxes]
        ys = [(b[1] + b[3]) / 2 for b in boxes]
        mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
        var = sum((x - mx) ** 2 for x in xs)
        if var > 0:
            inclinacion = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / var
            inclinacion = 0.0   # TEMP: deskew off, probando si causó la regresión
            
    rows = {}
    for w, b, l in zip(words, boxes, labels):
        if l == "O":
            continue
        yc = int((b[1] + b[3]) / 2 - inclinacion * (b[0] + b[2]) / 2)
        if rows and min(abs(k - yc) for k in rows) <= row_tol:
            key = min(rows, key=lambda k: abs(k - yc))
        else:
            key = yc
        rows.setdefault(key, []).append((b[0], w, l))

    items = []
    for y in sorted(rows):
        toks = sorted(rows[y])
        it = {"desc": [], "qty": None, "unit": None, "price": None, "total": None}
        for x, w, l in toks:
            f = l.split("-", 1)[-1].lower()
            if f == "desc":
                it["desc"].append(w)
            elif f == "qty" and not it["qty"]:
                it["qty"] = w
            elif f == "unit" and not it["unit"]:
                it["unit"] = w
            elif f == "price" and not it["price"]:
                it["price"] = w
            elif f == "total" and not it["total"]:
                it["total"] = w
        it["desc"] = " ".join(it["desc"])
        if it["desc"] or it["price"]:
            items.append(it)
    return items

def _to_image(path):
    """PDFs get page 1 rendered to PNG first, PIL can't open them directly."""
    if not str(path).lower().endswith(".pdf"):
        return path, None
    import fitz, tempfile, uuid
    doc = fitz.open(path)
    if doc.page_count == 0:
        doc.close()
        raise ValueError("El PDF no tiene paginas.")
    pix = doc[0].get_pixmap(dpi=200)    
    temp = os.path.join(tempfile.gettempdir(), f"recibo_{uuid.uuid4().hex[:8]}.png")
    pix.save(temp)
    doc.close()
    return temp, temp                    

def scan_receipt(image_path, lang="spa"):
    """OCR + ML → list of {desc, qty, unit, price, total} dicts.
    Raises on unreadable files, returns [] when the file was fine but had nothing."""
    from PIL import Image, ImageOps, ImageFilter
    import pytesseract

    ruta, temporal = _to_image(image_path)
    try:
        img = Image.open(ruta).convert("L")
        img = ImageOps.autocontrast(img)
        img = img.resize((img.width * 2, img.height * 2), Image.LANCZOS)
        img = img.filter(ImageFilter.SHARPEN)
        W, H = img.size

        d = pytesseract.image_to_data(
            img, lang=lang, output_type=pytesseract.Output.DATAFRAME
        )
        d = d[d.conf > 30].dropna(subset=["text"])
        d = d[d.text.astype(str).str.strip() != ""]

        words = [str(r.text).strip() for _, r in d.iterrows()]
        boxes = [[int(r.left * 1000 / W), int(r.top * 1000 / H),
                  int((r.left + r.width) * 1000 / W),
                  int((r.top + r.height) * 1000 / H)]
                 for _, r in d.iterrows()]

        if not words:
            return []

        mdl, prc = _load_scanner()
        if mdl is None:
            raise RuntimeError(f"El modelo no se pudo cargar desde {MODEL_REPO or MODEL_DIR}")

        # `ruta` is the rendered page for PDFs, so the model sees an image it can
        # actually open — image_path would still be the PDF
        labels = _predict_labels(mdl, prc, words, boxes, ruta_img=ruta)
        return _group_line_items(words, boxes, labels)
    finally:
        # the render is needed through both the OCR and the model pass
        if temporal and os.path.exists(temporal):
            os.remove(temporal)


# ---- price matching ----
def _fallback_match(query, candidates):
    """Plain difflib match → (candidate, score). Used when best_match() isn't passed in."""
    q = query.lower().strip()
    if not q or not candidates:
        return None, 0.0
    best, best_score = None, 0.0
    for c in candidates:
        score = difflib.SequenceMatcher(None, q, str(c).lower().strip()).ratio()
        if score > best_score:
            best, best_score = c, score
    return best, best_score


def _parse_price(raw):
    """'$1,234.50' → 1234.50, or None if it can't be read."""
    if raw is None:
        return None
    cleaned = re.sub(r"[^\d.,]", "", str(raw))
    if not cleaned:
        return None
    # whichever separator comes last is the decimal point
    if "," in cleaned and "." in cleaned:
        cleaned = cleaned.replace(",", "") if cleaned.rfind(".") > cleaned.rfind(",") \
            else cleaned.replace(".", "").replace(",", ".")
    elif "," in cleaned:
        cleaned = cleaned.replace(",", ".")
    try:
        val = float(cleaned)
    except ValueError:
        return None
    return val if val > 0 else None


def match_receipt_items(items, ingredientes_df, ingredient_col, price_col,
                        min_score=0.6, best_match_fn=None):
    """
    Match receipt lines against the ingredients table without writing anything.
    Returns proposals: {receipt_desc, ingredient, old_price, new_price, score, accepted}.

    Kept separate from the write step so nothing changes until the user confirms —
    a wrong price update is worse than a missed one.
    """
    if not items:
        return []

    candidates = ingredientes_df[ingredient_col].astype(str).tolist()
    matcher = best_match_fn or _fallback_match
    proposals = []

    for it in items:
        desc = (it.get("desc") or "").strip()
        new_price = _parse_price(it.get("price"))
        if not desc or new_price is None:
            continue

        match, score = matcher(desc, candidates)
        accepted = match is not None and score >= min_score

        old_price = None
        if match is not None:
            hits = ingredientes_df.index[
                ingredientes_df[ingredient_col].astype(str) == str(match)
            ]
            if len(hits):
                old_price = float(ingredientes_df.at[hits[0], price_col])

        proposals.append({
            "receipt_desc": desc,
            "ingredient": match if accepted else None,
            "old_price": old_price if accepted else None,
            "new_price": new_price,
            "score": round(float(score), 3),
            "accepted": bool(accepted),
        })

    return proposals


def apply_price_updates(proposals, ingredientes_df, ingredient_col, price_col):
    """Write the accepted proposals into the dataframe. Mutates in place."""
    applied = []
    for p in proposals:
        if not p.get("accepted") or not p.get("ingredient"):
            continue
        hits = ingredientes_df.index[
            ingredientes_df[ingredient_col].astype(str) == str(p["ingredient"])
        ]
        if not len(hits):
            continue
        idx = hits[0]
        old = ingredientes_df.at[idx, price_col]
        # nothing to write if the receipt confirms the price we already have
        try:
            if abs(float(old) - float(p["new_price"])) < 0.005:
                continue
        except (TypeError, ValueError):
            pass
        ingredientes_df.at[idx, price_col] = p["new_price"]
        applied.append({
            "ingredient": p["ingredient"],
            "old_price": float(old),
            "new_price": p["new_price"],
        })
    return applied