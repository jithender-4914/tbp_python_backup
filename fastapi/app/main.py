import os
import time
from pathlib import Path
from typing import Optional, Sequence
import bcrypt
import joblib
import numpy as np
import pandas as pd
import cv2
import mysql.connector
import requests
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

app = FastAPI(title="Crop Yield Prediction API")

_VALID_ROLES = {"admin", "user"}
_DB_ROLE_BY_APP_ROLE = {"admin": "ADMIN", "user": "FARMER"}


def _verify_password(plain_password: str, stored_password: str) -> bool:
    if not stored_password:
        return False

    # Support bcrypt-hashed rows and plain text rows.
    if stored_password.startswith("$2"):
        return bcrypt.checkpw(plain_password.encode("utf-8"), stored_password.encode("utf-8"))
    return plain_password == stored_password


def get_connection():
    return mysql.connector.connect(
        host=os.getenv("DB_HOST", "localhost"),
        user=os.getenv("DB_USER", "root"),
        password=os.getenv("DB_PASSWORD", "4914"),
        database=os.getenv("DB_NAME", "crop_insurance"),
    )

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
_FRONTEND_DIR = _PROJECT_ROOT / "frontend"
_PAGE_BY_ROLE = {
    "admin": _FRONTEND_DIR / "login-admin.html",
    "user": _FRONTEND_DIR / "login-user.html",
}
_DASHBOARD_BY_ROLE = {
    "admin": _FRONTEND_DIR / "dashboard-admin.html",
    "user": _FRONTEND_DIR / "dashboard-user.html",
}

app.mount("/frontend", StaticFiles(directory=str(_FRONTEND_DIR)), name="frontend")


@app.get("/")
def home_page():
    return FileResponse(_FRONTEND_DIR / "index.html")


@app.get("/register")
def register_page():
    return FileResponse(_FRONTEND_DIR / "register.html")


@app.get("/login/{role}")
def login_page(role: str):
    role = role.lower()
    page = _PAGE_BY_ROLE.get(role)
    if not page:
        raise HTTPException(status_code=404, detail="Role not found")
    return FileResponse(page)


@app.post("/login/{role}")
def login_submit(role: str, username: str = Form(...), password: str = Form(...)):
    role = role.lower()
    username = username.strip()
    if role not in _VALID_ROLES:
        raise HTTPException(status_code=404, detail="Role not found")
    if not username or not password:
        return RedirectResponse(url=f"/login/{role}?error=invalid", status_code=303)
    db_role = _DB_ROLE_BY_APP_ROLE[role]

    conn = None
    cursor = None
    try:
        conn = get_connection()
        cursor = conn.cursor(dictionary=True)
        cursor.execute(
            """
            SELECT id, name, email, password, role
            FROM users
            WHERE role = %s AND (name = %s OR email = %s)
            LIMIT 1
            """,
            (db_role, username, username),
        )
        user = cursor.fetchone()
        if not user or not _verify_password(password, str(user.get("password", ""))):
            return RedirectResponse(url=f"/login/{role}?error=invalid", status_code=303)

        display_name = user.get("name") or user.get("email") or username
        return RedirectResponse(url=f"/dashboard/{role}?name={display_name}", status_code=303)
    except mysql.connector.Error as exc:
        raise HTTPException(status_code=500, detail=f"Database error: {str(exc)}")
    finally:
        if cursor is not None:
            cursor.close()
        if conn is not None:
            conn.close()


@app.post("/register")
def register_submit(
    role: str = Form(...),
    username: str = Form(...),
    email: str = Form(...),
    password: str = Form(...),
    confirm_password: str = Form(...),
):
    email = email.strip().lower()

    if role not in _VALID_ROLES:
        return RedirectResponse(url="/register?error=role", status_code=303)
    if not username or not email or not password:
        return RedirectResponse(url=f"/register?error=required&role={role}", status_code=303)
    if password != confirm_password:
        return RedirectResponse(url=f"/register?error=mismatch&role={role}", status_code=303)
    db_role = _DB_ROLE_BY_APP_ROLE[role]

    conn = None
    cursor = None
    try:
        conn = get_connection()
        cursor = conn.cursor(dictionary=True)
        cursor.execute(
            """
            SELECT id
            FROM users
            WHERE role = %s AND (name = %s OR email = %s)
            LIMIT 1
            """,
            (db_role, username, email),
        )
        existing = cursor.fetchone()
        if existing:
            return RedirectResponse(url=f"/register?error=exists&role={role}", status_code=303)

        hashed_password = bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")
        cursor.execute(
            """
            INSERT INTO users (name, email, password, role)
            VALUES (%s, %s, %s, %s)
            """,
            (username, email, hashed_password, db_role),
        )
        conn.commit()
        return RedirectResponse(url=f"/dashboard/{role}?name={username}", status_code=303)
    except mysql.connector.Error as exc:
        raise HTTPException(status_code=500, detail=f"Database error: {str(exc)}")
    finally:
        if cursor is not None:
            cursor.close()
        if conn is not None:
            conn.close()


@app.get("/dashboard/{role}")
def dashboard_page(role: str):
    role = role.lower()
    page = _DASHBOARD_BY_ROLE.get(role)
    if not page:
        raise HTTPException(status_code=404, detail="Role not found")
    return FileResponse(page)

# ------------------------------------------------------------------
# District GPS coordinates
# ------------------------------------------------------------------
district_coords = {
    "Srikakulam": (18.30,83.90),
    "Vizianagaram": (18.11,83.40),
    "Visakhapatnam": (17.69,83.22),
    "East Godavari": (17.00,81.78),
    "West Godavari": (16.92,81.33),
    "Krishna": (16.31,80.44),
    "Guntur": (16.30,80.45),
    "Prakasam": (15.34,79.57),
    "Nellore": (14.44,79.99),
    "Kurnool": (15.83,78.04),
    "Kadapa": (14.47,78.82),
    "Anantapur": (14.68,77.60),
    "Chittoor": (13.22,79.10),
    "Adilabad": (19.67,78.53),
    "Nizamabad": (18.67,78.10),
    "Karimnagar": (18.44,79.13),
    "Warangal": (17.98,79.60),
    "Khammam": (17.25,80.15),
    "Nalgonda": (17.05,79.27),
    "Mahbubnagar": (16.74,77.99),
    "Rangareddy": (17.36,78.49),
    "Hyderabad": (17.38,78.47),
    "Medak": (18.05,78.26)
}

# ------------------------------------------------------------------
# Average district climate (example values – replace with real data)
# ------------------------------------------------------------------
district_climate = {
    "Srikakulam": (1150, 32, 23),
    "Vizianagaram": (1100, 32, 23),
    "Visakhapatnam": (1200, 31, 24),
    "East Godavari": (1250, 31, 24),
    "West Godavari": (1200, 32, 24),
    "Krishna": (1050, 33, 24),
    "Guntur": (950, 34, 24),
    "Prakasam": (850, 35, 25),
    "Nellore": (900, 34, 25),
    "Kurnool": (650, 36, 24),
    "Kadapa": (700, 35, 24),
    "Anantapur": (550, 36, 23),
    "Chittoor": (750, 34, 23),
    "Adilabad": (1000, 33, 22),
    "Nizamabad": (1050, 33, 23),
    "Karimnagar": (1000, 34, 23),
    "Warangal": (1050, 34, 23),
    "Khammam": (1100, 33, 24),
    "Nalgonda": (900, 35, 24),
    "Mahbubnagar": (700, 36, 24),
    "Rangareddy": (850, 34, 24),
    "Hyderabad": (800, 34, 25),
    "Medak": (900, 33, 23)
}

# ------------------------------------------------------------------
# Coastal districts
# ------------------------------------------------------------------
COASTAL_DISTRICTS = {
"Srikakulam","Vizianagaram","Visakhapatnam",
"East Godavari","West Godavari","Krishna",
"Guntur","Prakasam","Nellore"
}

# ------------------------------------------------------------------
# ICAR Agro Ecological Zones
# ------------------------------------------------------------------
ICAR_AEZ = {
"Srikakulam":2,"Vizianagaram":2,"Visakhapatnam":2,
"East Godavari":2,"West Godavari":2,"Krishna":2,
"Guntur":3,"Prakasam":3,"Nellore":3,
"Kurnool":4,"Kadapa":4,"Anantapur":5,"Chittoor":4,
"Adilabad":1,"Nizamabad":1,"Karimnagar":2,
"Warangal":2,"Khammam":2,"Nalgonda":3,
"Mahbubnagar":4,"Rangareddy":3,"Hyderabad":3,"Medak":3
}

# ------------------------------------------------------------------
# FAO crop constants
# ------------------------------------------------------------------
FAO_WATER = {"rice":1200,"maize":600,"cotton":700,"groundnut":500,"gram":450}
TEMP_SENS = {"rice":0.8,"maize":0.6,"cotton":0.5,"groundnut":0.4,"gram":0.45}
CROP_LIMITS = {
    "groundnut": (10, 35),
    "maize": (30, 80),
    "gram": (20, 40),
    "rice": (40, 100),
}

# ------------------------------------------------------------------
# Load trained models
# ------------------------------------------------------------------
_WORKSPACE_ROOT = _PROJECT_ROOT.parent
MODEL_PATH = _PROJECT_ROOT / "models" / "crop_models.pkl"
models = joblib.load(str(MODEL_PATH))

_YIELD_HISTORY_CANDIDATES = [
    _WORKSPACE_ROOT / "historical_yield.csv",
    _WORKSPACE_ROOT / "historical_yield .csv",
]
_YIELD_HISTORY_PATH = next((p for p in _YIELD_HISTORY_CANDIDATES if p.exists()), None)
if _YIELD_HISTORY_PATH is None:
    raise RuntimeError(
        "historical_yield.csv not found. Expected at workspace root "
        "(e.g. C:\\Users\\jithe\\OneDrive\\Desktop\\fastapi5\\historical_yield.csv)."
    )

YIELD_HISTORY = pd.read_csv(str(_YIELD_HISTORY_PATH))
# ✅ Normalize columns (THIS fixes your error)
YIELD_HISTORY.columns = YIELD_HISTORY.columns.str.strip().str.lower()
YIELD_HISTORY["crop"] = YIELD_HISTORY["crop"].astype(str).str.lower().str.strip()
YIELD_HISTORY["district"] = YIELD_HISTORY["district"].astype(str).str.strip()
YIELD_HISTORY["year"] = pd.to_numeric(YIELD_HISTORY["year"], errors="coerce")
YIELD_HISTORY["yield"] = pd.to_numeric(YIELD_HISTORY["yield"], errors="coerce")
YIELD_HISTORY = YIELD_HISTORY.dropna(subset=["crop", "district", "year", "yield"])

# ------------------------------------------------------------------
# API request
# ------------------------------------------------------------------
class RequestModel(BaseModel):
    crop:str
    latitude:float
    longitude:float
    year:int

# ------------------------------------------------------------------
# Find nearest district
# ------------------------------------------------------------------
def find_nearest_district(lat,lon):
    nearest=None
    min_dist=1e9

    for d,(dlat,dlon) in district_coords.items():
        dist=(lat-dlat)**2+(lon-dlon)**2
        if dist<min_dist:
            min_dist=dist
            nearest=d

    return nearest


def get_past_yields(crop: str, district: str, year: int):
    df = YIELD_HISTORY[
        (YIELD_HISTORY["crop"] == crop.lower())
        & (YIELD_HISTORY["district"] == district)
    ].sort_values("year")

    if df.empty:
        fallback = float(models[crop]["dist_means"].get(district, models[crop]["yield_mean"]))
        return fallback, fallback, fallback

    prev = df[df["year"] < year]

    if len(prev) >= 2:
        lag1 = float(prev.iloc[-1]["yield"])
        lag2 = float(prev.iloc[-2]["yield"])
        roll3 = float(prev.tail(3)["yield"].mean())
    else:
        mean_yield = float(df["yield"].mean())
        lag1 = mean_yield
        lag2 = mean_yield
        roll3 = mean_yield

    return lag1, lag2, roll3


def get_rainfall_7_days(latitude: float, longitude: float, district: str) -> list[float]:
    url = "https://api.open-meteo.com/v1/forecast"
    params = {
        "latitude": latitude,
        "longitude": longitude,
        "daily": "precipitation_sum",
        "past_days": 7,
        "forecast_days": 0,
        "timezone": "auto",
    }

    try:
        response = requests.get(url, params=params, timeout=12)
        response.raise_for_status()
        payload = response.json()
        rainfall_values = payload.get("daily", {}).get("precipitation_sum", [])
        rainfall_7_days = [float(value or 0.0) for value in rainfall_values][-7:]
        if rainfall_7_days:
            return rainfall_7_days
    except requests.RequestException as exc:
        print(f"RAINFALL_FETCH_ERROR: {exc}")
    except (ValueError, TypeError, KeyError) as exc:
        print(f"RAINFALL_PARSE_ERROR: {exc}")

    fallback_total = float(district_climate[district][0])
    return [fallback_total / 7.0] * 7


def rainfall_damage_risk(crop: str, rainfall_7_days: Sequence[float]) -> str:
    total_rainfall = float(sum(rainfall_7_days))
    crop = crop.lower().strip()

    if crop == "rice":
        if total_rainfall < 30:
            return "HIGH"
        if total_rainfall < 70:
            return "MODERATE"
        if total_rainfall > 220:
            return "HIGH"
        return "LOW"

    if crop == "maize":
        if total_rainfall < 20:
            return "HIGH"
        if total_rainfall < 45:
            return "MODERATE"
        if total_rainfall > 160:
            return "HIGH"
        return "LOW"

    if crop == "groundnut":
        if total_rainfall < 15:
            return "HIGH"
        if total_rainfall < 35:
            return "MODERATE"
        if total_rainfall > 120:
            return "HIGH"
        return "LOW"

    if crop == "gram":
        if total_rainfall < 12:
            return "HIGH"
        if total_rainfall < 30:
            return "MODERATE"
        if total_rainfall > 110:
            return "HIGH"
        return "LOW"

    if total_rainfall < 20 or total_rainfall > 180:
        return "HIGH"
    if total_rainfall < 40 or total_rainfall > 140:
        return "MODERATE"
    return "LOW"


def calculate_weather_stress_score(rainfall_total: float, temp_max: float, temp_min: float) -> float:
    rainfall_penalty = min(abs(rainfall_total - 60.0) / 60.0, 1.5)
    heat_penalty = max(0.0, temp_max - 33.0) / 10.0
    cold_penalty = max(0.0, 18.0 - temp_min) / 10.0
    score = (rainfall_penalty * 0.4) + (heat_penalty * 0.35) + (cold_penalty * 0.25)
    return float(max(0.0, min(1.0, score)))


def validate_with_ai(crop: str, yield_value: float) -> str:
    api_key = os.getenv("OPENROUTER_API_KEY", "").strip()
    if not api_key:
        return "SKIPPED"

    prompt = f"""
Crop: {crop}
Predicted Yield: {yield_value} quintals/hectare

Is this realistic for Indian agriculture?
Respond only with:
- VALID
- TOO HIGH
- TOO LOW
""".strip()

    try:
        response = requests.post(
            "https://openrouter.ai/api/v1/chat/completions",
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
                "HTTP-Referer": os.getenv("OPENROUTER_HTTP_REFERER", "http://localhost"),
                "X-Title": os.getenv("OPENROUTER_APP_NAME", "FastAPI Crop Prediction"),
            },
            json={
                "model": os.getenv("OPENROUTER_MODEL", "openai/gpt-4o-mini"),
                "messages": [{"role": "user", "content": prompt}],
                "temperature": 0,
            },
            timeout=15,
        )
        response.raise_for_status()
        content = response.json()["choices"][0]["message"]["content"].strip().upper()
        if "TOO HIGH" in content:
            return "TOO HIGH"
        if "TOO LOW" in content:
            return "TOO LOW"
        if "VALID" in content:
            return "VALID"
    except requests.RequestException as exc:
        print(f"OPENROUTER_ERROR: {exc}")
    except (KeyError, TypeError, ValueError) as exc:
        print(f"OPENROUTER_PARSE_ERROR: {exc}")

    return "UNAVAILABLE"

# ------------------------------------------------------------------
# Prediction endpoint
# ------------------------------------------------------------------
@app.post("/predict")
def predict(req:RequestModel):

    crop=req.crop.lower()

    if crop not in models:
        return {"error":"Unsupported crop"}
    if crop not in FAO_WATER or crop not in TEMP_SENS:
        return {"error": f"Crop constants are not configured for '{crop}'"}

    district=find_nearest_district(req.latitude,req.longitude)

    if district is None:
        return {"error":"Location outside supported districts"}

    lat,lon=district_coords[district]

    rainfall_7_days = get_rainfall_7_days(req.latitude, req.longitude, district)
    total_rainfall = float(sum(rainfall_7_days))
    if total_rainfall < 10:
        total_rainfall = total_rainfall * 10
    rainfall,temp_max,temp_min=district_climate[district]
    rainfall = total_rainfall

    model=models[crop]

    rainfall_anomaly=rainfall-650
    heat_anomaly=temp_max-30

    heat_days=max(0,(temp_max-30)*2)
    cold=max(0,15-temp_min)

    wc=FAO_WATER[crop]
    ts=TEMP_SENS[crop]

    aez=ICAR_AEZ.get(district,3)
    coast=1 if district in COASTAL_DISTRICTS else 0

    trend=float(req.year-model["base_year"])
    lag1, lag2, roll3 = get_past_yields(crop, district, req.year)
    print("LAGS:", lag1, lag2, roll3)

    features=np.array([[
        rainfall,
        temp_max,
        temp_min,
        temp_max-temp_min,
        heat_days,
        heat_anomaly,
        rainfall_anomaly,
        max(0,-rainfall_anomaly),
        max(0,rainfall_anomaly),
        heat_days*ts,
        aez,
        coast,
        aez*rainfall,
        coast*rainfall,
        cold,
        wc,
        ts,
        trend,
        lag1,
        lag2,
        roll3,
        np.log1p(lag1),
        0,
        0.5,
        0
    ]])

    X_scaled=model["scaler"].transform(features)

    pred_q=model["model"].predict(X_scaled)

    predicted_yield=model["quantile"].inverse_transform(
        pred_q.reshape(-1,1)
    )[0][0]

    predicted_yield = float(predicted_yield)
    print("RAW:", predicted_yield)

    predicted_yield_q = predicted_yield / 100

    low, high = CROP_LIMITS.get(crop, (10, 100))
    if predicted_yield_q < low:
        predicted_yield_q = low
    elif predicted_yield_q > high:
        predicted_yield_q = high

    final_yield = round(predicted_yield_q, 2)
    print("FINAL:", final_yield)
    print("RAIN:", total_rainfall)

    rain_risk = rainfall_damage_risk(crop, rainfall_7_days)
    validation = validate_with_ai(crop, final_yield)
    stress_score = calculate_weather_stress_score(total_rainfall, temp_max, temp_min)

    conn = None
    cursor = None
    try:
        conn = get_connection()
        cursor = conn.cursor()

        print("INSERT API HIT")

        # Fallback IDs for predict API without auth
        farmer_id = 44 
        crop_id = 1

        print("FINAL YIELD USED FOR DB:", final_yield)
        cursor.execute("""
        INSERT INTO field_images
        (image_path, farmer_id, crop_id, stress_score, predicted_yield, latitude, longitude, season_year)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
        """, (
            f"uploads/{time.time()}.png",
            farmer_id,
            crop_id,
            round(stress_score, 6),
            final_yield,
            req.latitude,
            req.longitude,
            req.year
        ))

        print("BEFORE COMMIT")
        conn.commit()
        print("AFTER COMMIT")
    except Exception as e:
        print("DB ERROR:", e)
    finally:
        if cursor is not None:
            cursor.close()
        if conn is not None:
            conn.close()

    return {
        "district":district,
        "coordinates":{
            "latitude":lat,
            "longitude":lon
        },
        "crop":crop,
        "rainfall_total": round(total_rainfall, 2),
        "average_temp_max":temp_max,
        "average_temp_min":temp_min,
        "predicted_yield":final_yield,
        "stress_score": round(stress_score, 6),
        "rainfall_risk": rain_risk,
        "ai_validation": validation,
    }


# ------------------------------------------------------------------
# Crop image stress analysis
# ------------------------------------------------------------------
_ALLOWED_CONTENT_TYPES = {"image/jpeg", "image/png", "image/jpg", "image/webp"}
_MAX_IMAGE_BYTES = 10 * 1024 * 1024  # 10 MB


def _compute_stress_score(contents: bytes) -> dict:
    np_arr = np.frombuffer(contents, np.uint8)
    img_bgr = cv2.imdecode(np_arr, cv2.IMREAD_COLOR)
    if img_bgr is None:
        raise HTTPException(
            status_code=422,
            detail="Image decoding failed. Ensure the file is a valid, uncorrupted image.",
        )

    img_rgb = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2RGB)
    r_mean = float(np.mean(img_rgb[:, :, 0]))
    g_mean = float(np.mean(img_rgb[:, :, 1]))
    b_mean = float(np.mean(img_rgb[:, :, 2]))
    denom = g_mean + r_mean
    stress_score = float((g_mean - r_mean) / denom) if denom > 0 else 0.0
    
    stress_score = float(stress_score)
    if stress_score < 0:
        stress_score = abs(stress_score)
    if stress_score > 1.0:
        stress_score = 1.0

    return {
        "r_mean": r_mean,
        "g_mean": g_mean,
        "b_mean": b_mean,
        "stress_score": stress_score,
    }


@app.post("/analyze")
async def analyze(
    file: UploadFile = File(...),
    cropId: int = Form(...),
    seasonYear: int = Form(...),
    latitude: Optional[float] = Form(None),
    longitude: Optional[float] = Form(None),
):
    # Validate content type
    if file.content_type not in _ALLOWED_CONTENT_TYPES:
        raise HTTPException(
            status_code=415,
            detail=f"Unsupported image type '{file.content_type}'. Use JPEG, PNG, or WebP.",
        )

    # Read & size-check
    contents = await file.read()
    if len(contents) > _MAX_IMAGE_BYTES:
        raise HTTPException(
            status_code=413,
            detail="Image exceeds the 10 MB size limit.",
        )
    if len(contents) == 0:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")

    metrics = _compute_stress_score(contents)

    return {
        "cropId": cropId,
        "seasonYear": seasonYear,
        "latitude": latitude,
        "longitude": longitude,
        "r_mean": round(metrics["r_mean"], 4),
        "g_mean": round(metrics["g_mean"], 4),
        "b_mean": round(metrics["b_mean"], 4),
        "stress_score": round(metrics["stress_score"], 6),
    }


@app.post("/predict-and-store")
async def predict_and_store(
    email: str = Form(...),
    crop: str = Form(...),
    latitude: float = Form(...),
    longitude: float = Form(...),
    year: int = Form(...),
    file: UploadFile = File(...),
):
    if file.content_type not in _ALLOWED_CONTENT_TYPES:
        raise HTTPException(
            status_code=415,
            detail=f"Unsupported image type '{file.content_type}'. Use JPEG, PNG, or WebP.",
        )

    contents = await file.read()
    if len(contents) > _MAX_IMAGE_BYTES:
        raise HTTPException(status_code=413, detail="Image exceeds the 10 MB size limit.")
    if len(contents) == 0:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")

    conn = None
    cursor = None

    try:
        conn = get_connection()
        cursor = conn.cursor(dictionary=True)

        cursor.execute("SELECT * FROM users WHERE email=%s", (email.strip().lower(),))
        user = cursor.fetchone()
        if not user:
            raise HTTPException(status_code=404, detail="User not found")

        farmer_id = user["id"]

        req = RequestModel(crop=crop, latitude=latitude, longitude=longitude, year=year)
        pred = predict(req)
        if "error" in pred:
            raise HTTPException(status_code=400, detail=pred["error"])

        metrics = _compute_stress_score(contents)

        predicted_yield = pred["predicted_yield"]
        print("FINAL YIELD USED FOR DB:", predicted_yield)
        cursor.execute(
            """
            INSERT INTO field_images
            (image_path, farmer_id, crop_id, stress_score, predicted_yield, latitude, longitude, season_year)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                "uploads/sample.png",
                farmer_id,
                1,
                metrics["stress_score"],
                predicted_yield,
                latitude,
                longitude,
                year
            ),
        )
        conn.commit()
        saved_id = cursor.lastrowid
        print("LAST INSERT ID:", saved_id)

        cursor.execute("SELECT * FROM field_images WHERE id=%s", (saved_id,))
        saved = cursor.fetchone()
        print("SAVED ROW:", saved)

        return {
            "district": pred.get("district", ""),
            "predicted_yield": predicted_yield,
            "stress_score": round(metrics["stress_score"], 4),
            "rainfall_total": pred.get("rainfall_total", 0.0),
            "rainfall_risk": pred.get("rainfall_risk", "")
        }
    except mysql.connector.Error as exc:
        raise HTTPException(status_code=500, detail=f"Database error: {str(exc)}")
    finally:
        if cursor is not None:
            cursor.close()
        if conn is not None:
            conn.close()


@app.get("/users")
def list_users():
    conn = None
    cursor = None
    try:
        conn = get_connection()
        cursor = conn.cursor(dictionary=True)
        cursor.execute("SELECT * FROM users")
        return {"users": cursor.fetchall()}
    except mysql.connector.Error as exc:
        raise HTTPException(status_code=500, detail=f"Database error: {str(exc)}")
    finally:
        if cursor is not None:
            cursor.close()
        if conn is not None:
            conn.close()


@app.get("/field-images")
def list_field_images():
    conn = None
    cursor = None
    try:
        conn = get_connection()
        cursor = conn.cursor(dictionary=True)
        cursor.execute("SELECT * FROM field_images")
        return {"field_images": cursor.fetchall()}
    except mysql.connector.Error as exc:
        raise HTTPException(status_code=500, detail=f"Database error: {str(exc)}")
    finally:
        if cursor is not None:
            cursor.close()
        if conn is not None:
            conn.close()

@app.get("/admin/data")
def get_admin_data(district: str):
    conn = None
    cursor = None
    try:
        conn = get_connection()
        cursor = conn.cursor(dictionary=True)

        cursor.execute("""
        SELECT f.farmer_id, f.crop_id, f.predicted_yield, f.stress_score, f.latitude, f.longitude
        FROM field_images f
        WHERE f.id = (
            SELECT id
            FROM field_images f2
            WHERE f2.farmer_id = f.farmer_id
              AND f2.crop_id = f.crop_id
            ORDER BY f2.created_at DESC
            LIMIT 1
        )
        ORDER BY f.stress_score DESC
        """)

        all_data = cursor.fetchall()
        
        filtered_data = []
        for row in all_data:
            lat = row.get("latitude")
            lon = row.get("longitude")
            if lat is None or lon is None:
                continue
            
            row_district = find_nearest_district(float(lat), float(lon))
            if row_district == district:
                filtered_data.append({
                    "farmer_id": row["farmer_id"],
                    "crop_id": row["crop_id"],
                    "predicted_yield": row["predicted_yield"],
                    "stress_score": row["stress_score"] or 0.0
                })
        
        # Sort by stress_score DESC
        filtered_data.sort(key=lambda x: x["stress_score"], reverse=True)
        return filtered_data
    except Exception as e:
        print("Admin Data Error:", e)
        return []
    finally:
        if cursor: cursor.close()
        if conn: conn.close()