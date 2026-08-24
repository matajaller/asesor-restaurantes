"""
restaurant_core.py — matching engine, vocabulary, flexible loader and margins,
pulled out of CELLs 3/4/5/11 so the notebook and the API run the same code.
"""

import re
import unicodedata
from difflib import SequenceMatcher
import os
import numpy as np
import pandas as pd
from scipy.optimize import linear_sum_assignment


# ---- matching engine (CELL 3) ----
# The reusable piece: compare text regardless of accents, case, or typos.
def normalize(t):
    t = str(t).strip().lower()
    t = "".join(c for c in unicodedata.normalize("NFD", t) if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9\s]", " ", t)).strip()


def _score(value, words):
    n = normalize(value)
    return max((SequenceMatcher(None, n, normalize(w)).ratio() for w in words), default=0)


def best_match(value, vocab, threshold=0.72):
    """Which concept a value maps to, or None if nothing beats the threshold."""
    best, score = None, 0.0
    for concept, words in vocab.items():
        s = _score(value, words)
        if s > score:
            best, score = concept, s
    return best if score >= threshold else None


def best_match_scored(value, vocab, threshold=0.0):
    """Same as best_match but hands back the score too, so callers can filter themselves."""
    best, score = None, 0.0
    for concept, words in vocab.items():
        s = _score(value, words)
        if s > score:
            best, score = concept, s
    return (best, score) if score >= threshold else (None, score)


# ---- vocabulary (CELL 4) ----
# How each SHEET and each COLUMN can be named across different restaurants' files.
# NOTE: the WORDS stay in Spanish on purpose -- they're the terms that appear in
# the files (domain data), not developer-facing text.
SHEET_VOCAB = {
    "ingredients": ["ingredientes", "insumos", "productos", "materia prima", "inventario", "compras"],
    "dishes":      ["platillos", "menu", "carta", "productos de venta", "comidas", "comida"],
    "recipes":     ["recetas", "receta", "preparacion", "escandallo", "escandallos", "composicion"],
}

COLUMN_VOCAB = {
    "ingredient": ["ingrediente", "insumo", "producto", "materia prima", "articulo", "nombre"],
    "unit":       ["unidad", "medida", "um"],
    "price":      ["precio", "costo", "precio unitario", "costo unitario", "precio compra"],
    "dish":       ["platillo", "producto", "nombre", "item", "receta"],
    "sell_price": ["precio de venta", "precio venta", "venta", "pvp", "precio publico"],
    "quantity":   ["cantidad", "cant", "porcion", "qty"],
}

EXPECTED = {"ingredients": ["ingredient", "unit", "price"],
            "dishes": ["dish", "sell_price"],
            "recipes": ["dish", "ingredient", "quantity"]}
REQUIRED = {"ingredients": ["ingredient", "price"],
            "dishes": ["dish", "sell_price"],
            "recipes": ["dish", "ingredient", "quantity"]}
SPANISH  = {"ingredients": "Ingredientes", "dishes": "Platillos", "recipes": "Recetas",
            "ingredient": "ingrediente", "unit": "unidad", "price": "precio",
            "dish": "platillo", "sell_price": "precio de venta", "quantity": "cantidad"}

UNIT_VALUES = ["kg", "g", "gr", "gramo", "gramos", "kilo", "kilogramo", "l", "lt", "litro", "ml",
               "pieza", "piezas", "pza", "pz", "porcion", "porciones", "unidad", "unidades", "taza",
               "cucharada", "cucharadita", "manojo", "oz", "lb", "paquete", "lata"]

CONCEPTS = ["ingredients", "dishes", "recipes"]

# results sheets carry dish + price columns so they score like inputs, name them
# explicitly to keep the assignment off them
SHEET_EXCLUDE = ["ganancias", "resultados", "margenes", "instrucciones"]

FOUND_THRESHOLD = 0.55   # min blended score for a sheet to count as "found"


# ---- content signals: read the DATA when headers don't help (CELL 5) ----
def _numeric(series):
    v = pd.to_numeric(series, errors="coerce")
    return v.notna().mean() >= 0.8, v          # is this column mostly numbers?


def _unit_ratio(series):                        # fraction of values that look like units
    vals = series.dropna().astype(str)
    return 0 if len(vals) == 0 else sum(_score(v, UNIT_VALUES) >= 0.9 for v in vals) / len(vals)


def _overlap(series, known):                    # fraction of values found in a known name set
    vals = {normalize(v) for v in series.dropna().astype(str)}
    kn = {normalize(v) for v in known} if known is not None else set()
    return 0 if not vals else len(vals & kn) / len(vals)


def _column_fit(cols, concept):
    """How well a sheet's columns cover the concept's REQUIRED (distinctive) roles."""
    ss = [max((_score(c, COLUMN_VOCAB[r]) for c in cols), default=0) for r in REQUIRED[concept]]
    return sum(ss) / len(ss) if ss else 0


# ---- flexible loader (CELL 5) ----
def assign_sheets(xls, overrides=None):
    overrides = overrides or {}
    sheets = xls.sheet_names
    out = {c: (None, 0.0, "auto") for c in CONCEPTS}
    used, remaining = set(), []
    for c in CONCEPTS:                                      # forced sheets first
        if c in overrides:
            s = overrides[c]
            if s in sheets:
                out[c] = (s, 1.0, "manual"); used.add(s)
            else:
                out[c] = (None, 0.0, "manual_error")
        else:
            remaining.append(c)
    avail = [s for s in sheets if s not in used
             and not any(_score(s, [x]) >= 0.85 for x in SHEET_EXCLUDE)]
    if remaining and avail:
        cbs = {s: list(pd.read_excel(xls, s, nrows=0).columns) for s in avail}
        M = np.zeros((len(remaining), len(avail)))
        for i, concept in enumerate(remaining):
            for j, s in enumerate(avail):
                M[i, j] = (_score(s, SHEET_VOCAB[concept]) + _column_fit(cbs[s], concept)) / 2
        rows, cix = linear_sum_assignment(M, maximize=True)
        for i, j in zip(rows, cix):
            conf = round(float(M[i, j]), 2)
            out[remaining[i]] = (avail[j] if conf >= FOUND_THRESHOLD else None, conf, "auto")
    return out


def resolve_columns(df, concept, ingredient_names=None, dish_names=None,
                    threshold=0.72, overrides=None):
    """Manual overrides FIRST, then header match, then content inference for gaps.
    Returns {role:(col, conf, source)} and the renamed df.
    source is 'manual', 'nombre' (header), or 'contenido' (inferred from data)."""
    overrides = overrides or {}
    roles = EXPECTED[concept]; cols = list(df.columns); resolution = {}

    # 1) forced columns (user override) win outright
    for role, colname in overrides.items():
        if role in roles and colname in cols:
            resolution[role] = (colname, 1.0, "manual")

    # 2) header-based optimal assignment over whatever's left
    taken = {col for col, _, _ in resolution.values()}
    free_roles = [r for r in roles if r not in resolution]
    free = [c for c in cols if c not in taken]
    if free and free_roles:
        M = np.array([[_score(c, COLUMN_VOCAB[r]) for r in free_roles] for c in free])
        rows, cix = linear_sum_assignment(M, maximize=True)
        for ci, ri in zip(rows, cix):
            if M[ci, ri] >= threshold:
                resolution[free_roles[ri]] = (free[ci], round(float(M[ci, ri]), 2), "nombre")

    # 3) content inference for REQUIRED roles still missing
    free = [c for c in cols if c not in {col for col, _, _ in resolution.values()}]

    def numeric_free():
        return [(c, pd.to_numeric(df[c], errors="coerce")) for c in free if _numeric(df[c])[0]]

    for role in REQUIRED[concept]:
        if role in resolution:
            continue
        if role in ("price", "sell_price", "quantity"):
            nums = numeric_free()
            if nums:   # quantities small (min median), prices larger (max median)
                c = (min if role == "quantity" else max)(nums, key=lambda x: x[1].median())[0]
                resolution[role] = (c, None, "contenido"); free.remove(c)
        else:          # ingredient / dish -> cross-sheet value overlap, else leftover text
            known = ingredient_names if role == "ingredient" else dish_names
            if concept == "recipes" and known is not None:
                best = max(free, key=lambda c: _overlap(df[c], known), default=None)
                if best is not None and _overlap(df[best], known) >= 0.3:
                    resolution[role] = (best, None, "contenido"); free.remove(best)
            if role not in resolution:
                txt = [c for c in free if not _numeric(df[c])[0]]
                if txt:
                    resolution[role] = (txt[0], None, "contenido"); free.remove(txt[0])

    # 4) unit (optional): text column whose values look like units
    if "unit" in roles and "unit" not in resolution:
        cand = [(c, _unit_ratio(df[c])) for c in free]
        cand = [(c, r) for c, r in cand if r >= 0.5]
        if cand:
            pick = max(cand, key=lambda x: x[1])[0]
            resolution["unit"] = (pick, None, "contenido")

    renamed = df.rename(columns={col: role for role, (col, _, _) in resolution.items()})
    return resolution, renamed


# ---- margins (CELL 11) ----
def compute_margins(ing, dsh, rec):
    """Join recipes with ingredient prices -> cost per dish, then margin vs sell price."""
    r = rec.merge(ing[["ingredient", "price"]], on="ingredient", how="left")
    r["line_cost"] = r["quantity"] * r["price"]              # cost of each ingredient in the dish
    cost = r.groupby("dish")["line_cost"].sum().reset_index(name="cost")
    m = dsh.merge(cost, on="dish")
    m["margin"] = (m["sell_price"] - m["cost"]).round(2)     # profit per dish ($)
    m["margin_pct"] = (m["margin"] / m["sell_price"] * 100).round(1)
    return m.sort_values("margin_pct")                       # worst first


# ---- headless loader for the API ----
def load_tables(excel_path, sheet_overrides=None, column_overrides=None):
    """
    Same pipeline as the notebook's trust gate, but returns the report instead of
    printing it, so any caller can hand confidence back to the user.
    Returns (tables, report). tables is None when a required concept is missing.
    """
    # read every sheet up front and close the handle, otherwise Windows keeps the
    # file locked and Excel can't save over it while the kernel is alive
    with pd.ExcelFile(excel_path) as xls:
        assigned = assign_sheets(xls, sheet_overrides)
        crudas = {s: pd.read_excel(xls, s) for s in xls.sheet_names}

    report = {"sheets": {}, "columns": {}, "problems": []}

    raw = {}
    for concept, (sheet, conf, source) in assigned.items():
        report["sheets"][concept] = {"sheet": sheet, "confidence": conf, "source": source}
        if sheet is None:
            report["problems"].append(f"No se identifico la hoja de {SPANISH[concept]}.")
        else:
            raw[concept] = crudas[sheet]

    if len(raw) < len(CONCEPTS):
        return None, report

    # ingredients and dishes first, their names feed the recipes matching
    tables = {}
    for concept in ("ingredients", "dishes", "recipes"):
        ing_names = tables["ingredients"]["ingredient"].tolist() if "ingredients" in tables else None
        dsh_names = tables["dishes"]["dish"].tolist() if "dishes" in tables else None
        resolution, renamed = resolve_columns(
            raw[concept], concept, ing_names, dsh_names,
            overrides=(column_overrides or {}).get(concept)
        )
        report["columns"][concept] = {
            role: {"column": col, "confidence": conf, "source": src}
            for role, (col, conf, src) in resolution.items()
        }
        faltan = [r for r in REQUIRED[concept] if r not in resolution]
        if faltan:
            report["problems"].append(
                f"En {SPANISH[concept]} faltan: {', '.join(SPANISH[r] for r in faltan)}."
            )
        tables[concept] = renamed

    if report["problems"]:
        return None, report
    return tables, report

# ---- writing prices back ----
def save_prices(excel_path, applied, report, backup_dir="historial"):
    """
    Write updated ingredient prices into the original workbook, keeping a dated
    copy of the previous version first.

    The working file keeps its name so nothing else has to be repointed; every
    update leaves a timestamped snapshot in historial/ next to it.
    Returns (rows written, backup path).
    """
    if not applied:
        return 0, None

    import shutil
    from datetime import datetime

    # snapshot the file as it stands before touching anything
    carpeta = os.path.join(os.path.dirname(os.path.abspath(excel_path)), backup_dir)
    os.makedirs(carpeta, exist_ok=True)
    base = os.path.splitext(os.path.basename(excel_path))[0]
    ext = os.path.splitext(excel_path)[1]
    sello = datetime.now().strftime("%Y-%m-%d_%H%M%S")
    respaldo = os.path.join(carpeta, f"{base}_{sello}{ext}")
    shutil.copy2(excel_path, respaldo)

    hoja = report["sheets"]["ingredients"]["sheet"]
    col_ing = report["columns"]["ingredients"]["ingredient"]["column"]
    col_precio = report["columns"]["ingredients"]["price"]["column"]

    original = pd.read_excel(excel_path, sheet_name=hoja)
    escritos = 0
    for a in applied:
        mask = original[col_ing].astype(str).str.strip() == str(a["ingredient"]).strip()
        if mask.any():
            original.loc[mask, col_precio] = a["new_price"]
            escritos += int(mask.sum())

    # mode="a" + replace keeps every other sheet in the workbook untouched
    with pd.ExcelWriter(excel_path, engine="openpyxl",
                        mode="a", if_sheet_exists="replace") as w:
        original.to_excel(w, sheet_name=hoja, index=False)

    return escritos, respaldo

def _score_contenido(value, candidate):
    """
    Blend plain similarity with whole-token containment.

    Receipts pad names with descriptors — "LIMON AGRIO SUPREMO" for "Limón" —
    and SequenceMatcher punishes the extra words, scoring 0.42 on what is really
    an exact hit. If every token of the ingredient appears as a token in the
    description, that's strong evidence regardless of length.
    Token-level, not substring, so "Ajo" doesn't match "AJONJOLI".
    """
    base = _score(value, [candidate])
    t_val = set(normalize(value).split())
    t_cand = [t for t in normalize(candidate).split() if t]
    if t_cand and all(t in t_val for t in t_cand):
        # contained outright — floor it high, but keep the ratio's ordering above that
        return max(base, 0.88)
    return base

def best_match_unambiguous(value, candidates, margin=0.08, confident=0.85):
    """
    Score every candidate, and refuse to choose when the top two are too close.

    A truncated line like 'Tortilla' scores about the same against
    'Tortilla de maiz' and 'Tortilla de harina', so picking one is a coin flip.
    But a strong score is trustworthy even with a close runner-up: 'Tortilla de
    har' at 0.91 is a real match, not a guess. So the margin only arbitrates
    below `confident`.
    Returns (match, score), or (None, 0.0) when the call is too close.
    """
    puntajes = sorted(
        ((c, _score_contenido(value, str(c))) for c in candidates),
        key=lambda x: x[1], reverse=True
    )
    if not puntajes:
        return None, 0.0
    mejor, punto = puntajes[0]
    if punto >= confident:
        return mejor, punto
    if len(puntajes) > 1 and (punto - puntajes[1][1]) < margin:
        return None, 0.0          # weak and ambiguous, not worth the risk
    return mejor, punto

# ---- writing margins back ----
def save_margins(excel_path, margins_df, sheet_name=None):
    """
    Write the computed margins into the results sheet of the workbook.

    Kept separate from the ingredients write: this sheet is output, so it gets
    replaced wholesale every run rather than patched row by row.
    Margen % goes in as a fraction to match how the sheet already stores it.
    """
    # context manager so Windows releases the file, otherwise Excel can't save
    # over it while the kernel is still alive
    with pd.ExcelFile(excel_path) as xls:
        hojas = xls.sheet_names

    # find the results sheet by name, it's deliberately excluded from assign_sheets
    if sheet_name is None:
        for s in hojas:
            if any(_score(s, [x]) >= 0.85 for x in ("ganancias", "resultados", "margenes")):
                sheet_name = s
                break
    if sheet_name is None:
        raise ValueError(f"No se encontro una hoja de resultados. Hojas: {hojas}")

    salida = pd.DataFrame({
        "Platillo":        margins_df["dish"],
        "Precio de venta": margins_df["sell_price"],
        "Costo":           margins_df["cost"],
        "Ganancia":        margins_df["margin"],
        "Margen %":        (margins_df["margin_pct"] / 100).round(6),
    })

    with pd.ExcelWriter(excel_path, engine="openpyxl",
                        mode="a", if_sheet_exists="replace") as w:
        salida.to_excel(w, sheet_name=sheet_name, index=False)

    return sheet_name, len(salida)