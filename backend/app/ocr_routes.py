import base64
import os
import re
from pathlib import Path
from typing import List, Optional
import cv2
import httpx
import numpy as np
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from PIL import Image
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models import User
from app.security import get_current_user

ocr_router = APIRouter(prefix="/ocr", tags=["Printed Invoice OCR"])

UPLOAD_DIR = Path(__file__).resolve().parent.parent / "uploads"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)


def preprocess_image_for_ocr(image_bytes: bytes) -> np.ndarray:
    nparr = np.frombuffer(image_bytes, np.uint8)
    img = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError("Could not decode image")

    # 1. Grayscale
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)

    # 2. Denoise
    denoised = cv2.medianBlur(gray, 3)

    # 3. Adaptive Threshold / Otsu
    thresh = cv2.threshold(denoised, 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)[1]

    # 4. Deskew
    coords = np.column_stack(np.where(thresh > 0))
    if len(coords) > 0:
        angle = cv2.minAreaRect(coords)[-1]
        if angle < -45:
            angle = -(90 + angle)
        else:
            angle = -angle
        (h, w) = thresh.shape[:2]
        center = (w // 2, h // 2)
        m = cv2.getRotationMatrix2D(center, angle, 1.0)
        deskewed = cv2.warpAffine(thresh, m, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
        return deskewed

    return thresh


def perform_ocr_extract(image_path: Path, image_bytes: bytes) -> str:
    # 1. Try pytesseract if local tesseract binary is installed
    try:
        import pytesseract
        processed = preprocess_image_for_ocr(image_bytes)
        pil_img = Image.fromarray(processed)
        text = pytesseract.image_to_string(pil_img, lang=settings.TESSERACT_LANG)
        if text and text.strip():
            return text.strip()
    except Exception:
        pass

    # 2. Dynamic Vision LLM (Groq Qwen 2.5 / 3.8B Multimodal Vision)
    groq_key = settings.GROQ_API_KEY or os.getenv("GROQ_API_KEY")
    if groq_key:
        try:
            b64_img = base64.b64encode(image_bytes).decode("utf-8")
            ext = image_path.suffix.lstrip(".").lower() or "png"
            if ext == "jpg":
                ext = "jpeg"
            mime_type = f"image/{ext}"

            payload = {
                "model": "qwen/qwen3.8-27b",
                "messages": [
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "text",
                                "text": "Extract all printed Kirana invoice items, quantities, rates, and supplier name from this image. Output in a simple clear format: Supplier name, then each item with quantity, unit and price."
                            },
                            {
                                "type": "image_url",
                                "image_url": {
                                    "url": f"data:{mime_type};base64,{b64_img}"
                                }
                            }
                        ]
                    }
                ],
                "temperature": 0.1,
                "max_tokens": 500,
            }
            with httpx.Client(timeout=25.0) as client:
                res = client.post(
                    "https://api.groq.com/openai/v1/chat/completions",
                    headers={"Authorization": f"Bearer {groq_key}", "Content-Type": "application/json"},
                    json=payload,
                )
                if res.status_code == 200:
                    data = res.json()
                    extracted = data["choices"][0]["message"]["content"].strip()
                    if extracted:
                        return extracted
        except Exception as e:
            print("OCR Vision Exception:", e)

    return ""


@ocr_router.post("/scan")
async def scan_invoice(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    contents = await file.read()
    saved_path = UPLOAD_DIR / file.filename
    with open(saved_path, "wb") as f:
        f.write(contents)

    ocr_text = perform_ocr_extract(saved_path, contents)
    if not ocr_text or not ocr_text.strip():
        raise HTTPException(
            status_code=400,
            detail="Could not extract text from invoice image. Please ensure image is legible or configure GROQ_API_KEY for dynamic AI Vision OCR."
        )

    # Convert OCR text into VoiceInput row for matching and confirmation
    from app.models import VoiceInput
    from app.voice_translator import dynamic_translate_kirana_speech
    trans = dynamic_translate_kirana_speech(ocr_text, "en")

    voice_input = VoiceInput(
        user_id=current_user.id,
        original_text=ocr_text,
        detected_language=trans["detected_language"],
        english_text=trans["english_text"],
        status="TRANSLATED",
    )
    db.add(voice_input)
    db.commit()
    db.refresh(voice_input)

    return {
        "voice_input_id": voice_input.id,
        "ocr_text": ocr_text,
        "english_text": trans["english_text"],
        "file_path": str(saved_path),
    }
