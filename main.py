import base64
import io
import os

import httpx
from dotenv import load_dotenv
from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from PIL import Image
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address

load_dotenv()

limiter = Limiter(key_func=get_remote_address)

app = FastAPI(title="AI Image Detector")
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

AIORNOT_API_KEY = os.getenv("AIORNOT_API_KEY")
AIORNOT_API_URL = "https://api.aiornot.com/v1/reports/image"
MAX_IMAGE_SIZE = 10 * 1024 * 1024


def compress_image(image_bytes: bytes, max_size_kb: int = 150) -> bytes:
    img = Image.open(io.BytesIO(image_bytes))
    if img.mode in ("RGBA", "P"):
        img = img.convert("RGB")

    max_dim = 800
    if img.width > max_dim or img.height > max_dim:
        img.thumbnail((max_dim, max_dim), Image.LANCZOS)

    output = io.BytesIO()
    quality = 80
    img.save(output, format="JPEG", quality=quality)

    while output.tell() > max_size_kb * 1024 and quality > 15:
        quality -= 10
        output = io.BytesIO()
        img.save(output, format="JPEG", quality=quality)

    return output.getvalue()


@app.post("/api/analyze")
@limiter.limit("8/minute")
async def analyze_image(request: Request, file: UploadFile = File(...)):
    if not AIORNOT_API_KEY:
        raise HTTPException(
            status_code=500,
            detail="API key not configured.",
        )

    content_type = file.content_type or ""
    if not content_type.startswith("image/"):
        raise HTTPException(status_code=400, detail="File must be an image")

    image_bytes = await file.read()

    if len(image_bytes) > MAX_IMAGE_SIZE:
        raise HTTPException(status_code=400, detail="Image too large. Max size: 10MB")

    compressed = compress_image(image_bytes)
    image_b64 = base64.b64encode(compressed).decode("utf-8")

    async with httpx.AsyncClient(timeout=30.0) as client:
        try:
            response = await client.post(
                AIORNOT_API_URL,
                headers={
                    "Authorization": f"Bearer {AIORNOT_API_KEY}",
                    "Content-Type": "application/json",
                },
                json={"object": f"data:image/jpeg;base64,{image_b64}"},
            )
            response.raise_for_status()
        except httpx.HTTPStatusError as e:
            if e.response.status_code == 401:
                raise HTTPException(status_code=401, detail="Invalid API key.")
            elif e.response.status_code == 429:
                raise HTTPException(status_code=429, detail="API rate limit exceeded. Try again later.")
            else:
                raise HTTPException(status_code=502, detail=f"Detection API error: {e.response.text}")
        except httpx.RequestError as e:
            raise HTTPException(status_code=502, detail=f"Failed to reach detection API: {str(e)}")

    data = response.json()
    report = data.get("report", {})

    verdict = report.get("verdict", "unknown")
    ai_confidence = report.get("ai", {}).get("confidence", 0)
    human_confidence = report.get("human", {}).get("confidence", 0)

    total = ai_confidence + human_confidence
    if total > 0:
        ai_pct = round((ai_confidence / total) * 100, 1)
        human_pct = round((human_confidence / total) * 100, 1)
    else:
        ai_pct = 0.0
        human_pct = 100.0

    return {
        "verdict": verdict,
        "ai_percentage": ai_pct,
        "real_percentage": human_pct,
        "filename": file.filename,
    }


@app.get("/api/health")
async def health():
    return {"status": "ok", "api_key_set": bool(AIORNOT_API_KEY)}


app.mount("/", StaticFiles(directory="static", html=True), name="static")
