from fastapi import FastAPI, UploadFile, File, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
import json, hashlib, os, shutil, sys
import pandas as pd
import numpy as np
from scipy.optimize import linear_sum_assignment

# add the restaurant and receipt_ml folders to path so we can import from them
sys.path.append(os.path.join(os.path.dirname(__file__), "..", "restaurant"))
sys.path.append(os.path.join(os.path.dirname(__file__), "..", "receipt_ml"))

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

# ---- margins endpoint ----
@app.get("/margins")
def get_margins(username: str):
    # load the user's Excel file and compute margins
    users = load_users()
    if username not in users:
        raise HTTPException(404, "Usuario no encontrado.")
    excel_path = users[username].get("excel_path")
    if not excel_path or not os.path.exists(excel_path):
        raise HTTPException(404, "No se ha subido un archivo Excel todavia.")
    try:
        xls = pd.ExcelFile(excel_path)
        # read the sheets — assumes standard sheet names for now
        ing = pd.read_excel(xls, xls.sheet_names[0])
        dsh = pd.read_excel(xls, xls.sheet_names[1])
        rec = pd.read_excel(xls, xls.sheet_names[2])
        # basic margin calculation: cost per dish / sell price
        margins = []
        for _, dish in dsh.iterrows():
            dish_name = dish.iloc[0]
            sell_price = dish.iloc[1]
            # sum ingredient costs for this dish
            dish_recipes = rec[rec.iloc[:, 0] == dish_name]
            cost = 0
            for _, recipe_row in dish_recipes.iterrows():
                ingredient = recipe_row.iloc[1]
                quantity = recipe_row.iloc[2]
                ing_row = ing[ing.iloc[:, 0] == ingredient]
                if not ing_row.empty:
                    unit_price = ing_row.iloc[0, 2]
                    cost += quantity * unit_price
            margin = round((sell_price - cost) / sell_price * 100, 1) if sell_price else 0
            margins.append({
                "dish": dish_name,
                "sell_price": sell_price,
                "cost": round(cost, 2),
                "margin_pct": margin,
                "alert": margin < 30   # flag dishes below 30% margin
            })
        return {"ok": True, "margins": margins}
    except Exception as e:
        raise HTTPException(500, f"Error al procesar el archivo: {e}")

# ---- receipt scan endpoint ----
@app.post("/scan-receipt")
async def scan_receipt_endpoint(username: str, file: UploadFile = File(...)):
    # save the uploaded receipt image temporarily
    img_path = os.path.join(UPLOAD_DIR, f"{username}_receipt_{file.filename}")
    with open(img_path, "wb") as f:
        shutil.copyfileobj(file.file, f)
    try:
        # import the scanner from the restaurant notebook logic
        # for now return a placeholder — we wire the real scanner next
        return {
            "ok": True,
            "items": [],
            "message": "Scanner pendiente de integracion."
        }
    except Exception as e:
        raise HTTPException(500, f"Error al escanear: {e}")
    finally:
        # clean up the temp image
        if os.path.exists(img_path):
            os.remove(img_path)

# ---- health check ----
@app.get("/")
def root():
    return {"status": "ok", "message": "Asesor de Restaurante API"}