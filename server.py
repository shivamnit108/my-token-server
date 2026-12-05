import base64
import io
import os
import re
import sqlite3
from typing import List

from fastapi import FastAPI, HTTPException
from google import genai
from PIL import Image
from pydantic import BaseModel

# ================= SERVER CONFIG =================
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY")
ADMIN_SECRET = os.environ.get("ADMIN_SECRET", "my_secret_admin_123")
MODEL_NAME = "gemini-3.5-flash-lite"

COST_PER_CODING = 25  # 25 tokens per coding question
COST_PER_MCQ = 5      # 5 tokens per MCQ
DB_FILE = "tokens.db"
# =================================================

app = FastAPI()


def get_genai_client():
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        raise HTTPException(
            status_code=500,
            detail="GEMINI_API_KEY is not set in Render Environment Variables.",
        )
    return genai.Client(api_key=api_key)


def init_db():
    conn = sqlite3.connect(DB_FILE)
    cur = conn.cursor()
    cur.execute("""
        CREATE TABLE IF NOT EXISTS licenses (
            code TEXT PRIMARY KEY,
            total_tokens INTEGER NOT NULL,
            remaining_tokens INTEGER NOT NULL
        )
    """)
    cur.execute(
        "INSERT OR IGNORE INTO licenses (code, total_tokens, remaining_tokens) VALUES (?, ?, ?)",
        ("DEMO-25", 25, 25),
    )
    conn.commit()
    conn.close()


init_db()


class VerifyRequest(BaseModel):
    code: str


class CreateCodeRequest(BaseModel):
    admin_secret: str
    code: str
    tokens: int


class SolveRequest(BaseModel):
    code: str
    mode: str = "coding"
    images: List[str]


@app.get("/")
def health_check():
    return {"status": "Server is Live! Go to /docs to manage codes."}


@app.post("/admin/create_code")
def create_or_topup_code(req: CreateCodeRequest):
    if req.admin_secret != ADMIN_SECRET:
        raise HTTPException(status_code=403, detail="Wrong Admin Secret")

    code = req.code.strip().upper()
    conn = sqlite3.connect(DB_FILE)
    cur = conn.cursor()
    cur.execute("SELECT total_tokens, remaining_tokens FROM licenses WHERE code = ?", (code,))
    row = cur.fetchone()

    if row:
        new_total = row[0] + req.tokens
        new_rem = row[1] + req.tokens
        cur.execute(
            "UPDATE licenses SET total_tokens = ?, remaining_tokens = ? WHERE code = ?",
            (new_total, new_rem, code),
        )
    else:
        new_total = req.tokens
        new_rem = req.tokens
        cur.execute(
            "INSERT INTO licenses (code, total_tokens, remaining_tokens) VALUES (?, ?, ?)",
            (code, new_total, new_rem),
        )

    conn.commit()
    conn.close()
    return {
        "status": "ok",
        "code": code,
        "remaining_tokens": new_rem,
        "total_tokens": new_total,
    }


@app.post("/verify")
def verify_code(req: VerifyRequest):
    code = req.code.strip().upper()
    conn = sqlite3.connect(DB_FILE)
    cur = conn.cursor()
    cur.execute("SELECT total_tokens, remaining_tokens FROM licenses WHERE code = ?", (code,))
    row = cur.fetchone()
    conn.close()

    if not row:
        raise HTTPException(status_code=401, detail="Invalid Code! Please check your code.")

    return {
        "valid": True,
        "code": code,
        "total_tokens": row[0],
        "remaining_tokens": row[1],
    }


@app.post("/solve")
def solve_question(req: SolveRequest):
    code = req.code.strip().upper()
    cost = COST_PER_CODING if req.mode == "coding" else COST_PER_MCQ

    conn = sqlite3.connect(DB_FILE)
    cur = conn.cursor()
    cur.execute("SELECT total_tokens, remaining_tokens FROM licenses WHERE code = ?", (code,))
    row = cur.fetchone()

    if not row:
        conn.close()
        raise HTTPException(status_code=401, detail="Invalid Code")

    total_tokens, remaining_tokens = row
    if remaining_tokens < cost:
        conn.close()
        raise HTTPException(
            status_code=402,
            detail=f"Insufficient Tokens! Need {cost}, available {remaining_tokens}.",
        )

    pil_images = []
    for b64_img in req.images:
        img_bytes = base64.b64decode(b64_img)
        pil_images.append(Image.open(io.BytesIO(img_bytes)))

    if req.mode == "mcq":
        prompt = (
            "Look at the multiple-choice question in this screenshot. "
            "Identify the single correct option letter: A, B, C, or D. "
            "Reply with ONLY one uppercase letter (A, B, C, or D)."
        )
    else:
        prompt = (
            "You are an expert competitive programmer. Analyze these screenshots of a coding problem "
            "(LeetCode / HackerRank). Detect the programming language visible in the editor (default C++). "
            "Return ONLY the clean, complete, ready-to-type code solution matching the editor's function signature. "
            "Do NOT include markdown fences (```), explanations, or comments."
        )

    try:
        client = get_genai_client()
        response = client.models.generate_content(
            model=MODEL_NAME,
            contents=[prompt, *pil_images],
        )
        result_text = (response.text or "").strip()
        result_text = re.sub(r"^```[a-zA-Z0-9+#]*\n?", "", result_text)
        result_text = re.sub(r"\n?```$", "", result_text).strip()
    except HTTPException:
        conn.close()
        raise
    except Exception as e:
        conn.close()
        raise HTTPException(status_code=500, detail=f"AI Error: {str(e)}")

    new_remaining = remaining_tokens - cost
    cur.execute("UPDATE licenses SET remaining_tokens = ? WHERE code = ?", (new_remaining, code))
    conn.commit()
    conn.close()

    return {
        "result": result_text,
        "cost": cost,
        "remaining_tokens": new_remaining,
        "total_tokens": total_tokens,
    }
