from fastapi import FastAPI, UploadFile, File, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
import json, hashlib, os, shutil, sys, uuid
import pandas as pd
import numpy as np
from scipy.optimize import linear_sum_assignment

# add the restaurant and receipts_ml folders to path so we can import from them
sys.path.append(os.path.join(os.path.dirname(__file__), "..", "restaurant"))
sys.path.append(os.path.join(os.path.dirname(__file__), "..", "receipts_ml"))

import restaurant_core as rc      # matching engine, loader and margins from the notebook
import margins_sql                # margin query against the SQLite database

app = FastAPI(title="Asesor de Restaurante API")

# allow Bubble.io and any frontend to call this API
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# store uploaded Excel files and user data here
UPLOAD_DIR = "uploads"
USERS_FILE = "users.json"
os.makedirs(UPLOAD_DIR, exist_ok=True)

# how confident a fuzzy match has to be before we propose a price update
MIN_MATCH_SCORE = float(os.getenv("MIN_MATCH_SCORE", "0.6"))
BASELINE_DROP = 0.30   # same threshold as CELL 12

# the ML scanner only runs where the model and Tesseract are installed, which is
# the local machine, not the Render deploy. Set SCANNER_ENABLED=1 to turn it on.
SCANNER_ENABLED = os.getenv("SCANNER_ENABLED", "0") == "1"


def _get_scanner():
    """Imported lazily so the server never pulls torch in unless it has to."""
    import scanner
    return scanner


# ---- auth helpers ----
def load_users():
    if not os.path.exists(USERS_FILE):
        return {}
    with open(USERS_FILE, encoding="utf-8") as f:
        return json.load(f)

def save_users(users):
    with open(USERS_FILE, "w", encoding="utf-8") as f:
        json.dump(users, f, ensure_ascii=False, indent=2)

def hash_password(pw):
    return hashlib.sha256(pw.encode()).hexdigest()


# ---- request/response models ----
class LoginRequest(BaseModel):
    username: str
    password: str

class RegisterRequest(BaseModel):
    username: str
    password: str
    restaurant_name: str


# ---- auth endpoints ----
@app.post("/register")
def register(req: RegisterRequest):
    users = load_users()
    if req.username in users:
        raise HTTPException(400, "Ese nombre de usuario ya existe.")
    if len(req.password) < 6:
        raise HTTPException(400, "La contrasena debe tener al menos 6 caracteres.")
    users[req.username] = {
        "password": hash_password(req.password),
        "restaurant_name": req.restaurant_name,
        "excel_path": None
    }
    save_users(users)
    return {"ok": True, "message": "Cuenta creada."}


@app.post("/login")
def login(req: LoginRequest):
    users = load_users()
    if req.username not in users:
        raise HTTPException(401, "Usuario no encontrado.")
    if users[req.username]["password"] != hash_password(req.password):
        raise HTTPException(401, "Contrasena incorrecta.")
    user = users[req.username]
    return {
        "ok": True,
        "username": req.username,
        "restaurant_name": user["restaurant_name"],
        "excel_path": user.get("excel_path")
    }


# ---- excel upload endpoint ----
@app.post("/upload-excel")
async def upload_excel(username: str, file: UploadFile = File(...)):
    # save the uploaded Excel file to disk under the user's name
    ext = os.path.splitext(file.filename)[1]
    save_path = os.path.join(UPLOAD_DIR, f"{username}_costos{ext}")
    with open(save_path, "wb") as f:
        shutil.copyfileobj(file.file, f)
    # update the user's excel path in users.json
    users = load_users()
    if username in users:
        users[username]["excel_path"] = save_path
        save_users(users)
    return {"ok": True, "path": save_path}


# ---- shared helpers ----
def _user_excel(username):
    # look up the user's Excel and make sure it's actually there
    users = load_users()
    if username not in users:
        raise HTTPException(404, "Usuario no encontrado.")
    path = users[username].get("excel_path")
    if not path or not os.path.exists(path):
        raise HTTPException(404, "No se ha subido un archivo Excel todavia.")
    return path


def _baseline_path(username):
    return os.path.join(UPLOAD_DIR, f"{username}_baseline.json")


def _resolve_ing(excel_path):
    """Resolve the sheets and columns properly instead of guessing by position."""
    tables, report = rc.load_tables(excel_path)
    if tables is None:
        raise HTTPException(422, "; ".join(report["problems"]) or "No se pudo leer el archivo.")
    return tables, report


# ---- margins endpoint ----
@app.get("/margins")
def get_margins(username: str):
    # full pipeline: assign_sheets + resolve_columns + compute_margins
    excel_path = _user_excel(username)
    try:
        tables, report = _resolve_ing(excel_path)
        m = rc.compute_margins(tables["ingredients"], tables["dishes"], tables["recipes"])

        # baseline holds the last seen margin per dish, for drop alerts
        bpath = _baseline_path(username)
        baseline = {}
        if os.path.exists(bpath):
            with open(bpath, encoding="utf-8") as f:
                baseline = json.load(f)

        margins = []
        for _, row in m.iterrows():
            dish = str(row["dish"])
            pct = float(row["margin_pct"])
            prev = baseline.get(dish)
            # two different signals: a thin margin now, vs a margin that fell
            drop = round((prev - pct) / prev, 3) if prev else None
            margins.append({
                "dish": dish,
                "sell_price": float(row["sell_price"]),
                "cost": float(row["cost"]),
                "margin": float(row["margin"]),
                "margin_pct": pct,
                "baseline_pct": prev,
                "drop_pct": drop,
                "alert_low": pct < 30,
                "alert_drop": bool(drop is not None and drop >= BASELINE_DROP),
            })

        # report carries the trust gate confidence so the frontend can show it
        return {"ok": True, "margins": margins, "report": report}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(500, f"Error al procesar el archivo: {e}")


@app.post("/save-baseline")
def save_baseline(username: str):
    """Snapshot current margins so later calls can flag drops against them."""
    excel_path = _user_excel(username)
    tables, _ = _resolve_ing(excel_path)
    m = rc.compute_margins(tables["ingredients"], tables["dishes"], tables["recipes"])
    snap = {str(r["dish"]): float(r["margin_pct"]) for _, r in m.iterrows()}
    with open(_baseline_path(username), "w", encoding="utf-8") as f:
        json.dump(snap, f, ensure_ascii=False, indent=2)
    return {"ok": True, "dishes": len(snap)}

# ---- margins from the SQL database ----
@app.get("/margins-sql")
def get_margins_sql():
    # same figures as /margins, computed by the SQL query instead of pandas
    try:
        margins = []
        for row in margins_sql.get_margins():
            margins.append({
                "dish": row["dish"],
                "sell_price": row["sale_price"],
                "cost": row["cost"],
                "margin": row["profit"],
                "margin_pct": row["margin_pct"],
                "alert_low": row["margin_pct"] < 30,
            })
        return {"ok": True, "margins": margins}
    except Exception as e:
        raise HTTPException(500, f"Error al consultar la base de datos: {e}")

# ---- receipt scan endpoint ----
@app.post("/scan-receipt")
async def scan_receipt_endpoint(username: str, file: UploadFile = File(...)):
    # scans the receipt and proposes updates, writes nothing until /apply-prices
    if not SCANNER_ENABLED:
        raise HTTPException(
            503,
            "El escaner ML no esta disponible en esta instalacion. "
            "Se ejecuta localmente desde el notebook."
        )

    excel_path = _user_excel(username)
    scanner = _get_scanner()

    # uuid in the name so two uploads of "recibo.jpg" don't overwrite each other
    safe_name = os.path.basename(file.filename or "receipt.jpg")
    img_path = os.path.join(UPLOAD_DIR, f"{username}_{uuid.uuid4().hex[:8]}_{safe_name}")

    try:
        with open(img_path, "wb") as f:
            shutil.copyfileobj(file.file, f)

        items = scanner.scan_receipt(img_path)
        if not items:
            return {"ok": True, "items": [], "proposals": [],
                    "message": "No se extrajeron lineas del recibo."}

        tables, _ = _resolve_ing(excel_path)
        ing = tables["ingredients"]

        proposals = scanner.match_receipt_items(
            items, ing, "ingredient", "price", min_score=MIN_MATCH_SCORE
        )
        n_ok = sum(1 for p in proposals if p["accepted"])

        return {
            "ok": True,
            "items": items,
            "proposals": proposals,
            "message": f"{len(items)} linea(s) extraida(s), {n_ok} coincidencia(s)."
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(500, f"Error al escanear: {e}")
    finally:
        if os.path.exists(img_path):
            os.remove(img_path)


# ---- apply prices endpoint ----
@app.post("/apply-prices")
async def apply_prices(username: str, proposals: list[dict]):
    # the only place we write back to the user's Excel
    excel_path = _user_excel(username)
    try:
        tables, report = _resolve_ing(excel_path)
        ing = tables["ingredients"]
        applied = scanner.apply_price_updates(proposals, ing, "ingredient", "price")

        if applied:
            # write only the ingredients sheet back, leave the others untouched
            hoja = report["sheets"]["ingredients"]["sheet"]
            original = pd.read_excel(excel_path, sheet_name=hoja)
            col_precio = report["columns"]["ingredients"]["price"]["column"]
            col_ing = report["columns"]["ingredients"]["ingredient"]["column"]
            for a in applied:
                mask = original[col_ing].astype(str) == str(a["ingredient"])
                original.loc[mask, col_precio] = a["new_price"]

            with pd.ExcelWriter(excel_path, engine="openpyxl",
                                mode="a", if_sheet_exists="replace") as w:
                original.to_excel(w, sheet_name=hoja, index=False)

        return {"ok": True, "applied": applied, "count": len(applied)}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(500, f"Error al aplicar precios: {e}")


# ---- health check ----
@app.get("/")
def root():
    return {
        "status": "ok",
        "message": "Asesor de Restaurante API",
        "scanner_enabled": SCANNER_ENABLED,
    }