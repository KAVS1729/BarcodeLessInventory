import os
from decimal import Decimal
from typing import List, Optional
import httpx
from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models import (
    Alias,
    CategoryMargin,
    DraftOrder,
    Invoice,
    PriceAlert,
    Product,
    StockMovement,
    Supplier,
    SupplierProduct,
    User,
    VoiceInput,
)
from app.schemas import (
    AliasCreateRequest,
    DraftOrderCreateRequest,
    PriceAlertActionRequest,
    RenameTempProductRequest,
    VoiceConfirmRequest,
    VoiceConfirmResponse,
    VoiceParseRequest,
    VoiceParseResponse,
    VoiceTranslateRequest,
    VoiceTranslateResponse,
)
from app.security import get_current_user, require_owner
from app.voice_executor import execute_voice_confirmation, execute_voice_undo
from app.voice_matcher import match_product_for_line, get_current_stock_display
from app.voice_parser import parse_english_kirana_text
from app.voice_translator import mock_or_rule_translate

router = APIRouter(prefix="/voice", tags=["Voice Pipeline"])


@router.post("/translate", response_model=VoiceTranslateResponse)
def translate_voice(
    payload: VoiceTranslateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    text_in = payload.original_text.strip()
    if not text_in:
        raise HTTPException(status_code=400, detail="Please say again.")

    result = mock_or_rule_translate(text_in, payload.preferred_language or current_user.preferred_language)

    voice_input = VoiceInput(
        user_id=current_user.id,
        original_text=text_in,
        detected_language=result["detected_language"],
        english_text=result["english_text"],
        number_words_converted=result["number_words_converted"],
        uncertain_terms=result["uncertain_terms"],
        status="TRANSLATED",
    )
    db.add(voice_input)
    db.commit()
    db.refresh(voice_input)

    return VoiceTranslateResponse(
        voice_input_id=voice_input.id,
        detected_language=result["detected_language"],
        english_text=result["english_text"],
        number_words_converted=result["number_words_converted"],
        uncertain_terms=result["uncertain_terms"],
        status=voice_input.status,
    )


@router.post("/stt")
async def speech_to_text(
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
):
    audio_bytes = await file.read()
    if not audio_bytes:
        raise HTTPException(status_code=400, detail="Empty audio file received.")

    # 1. Wispr Flow STT if configured
    wispr_key = settings.WISPR_FLOW_API_KEY or os.getenv("WISPR_FLOW_API_KEY")
    if wispr_key:
        wispr_url = "https://api.wisprflow.ai/v1/audio/transcriptions"
        headers = {"Authorization": f"Bearer {wispr_key}"}
        files = {"file": (file.filename or "recording.webm", audio_bytes, file.content_type or "audio/webm")}
        data = {"language": current_user.preferred_language or "auto"}
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.post(wispr_url, headers=headers, files=files, data=data)
                if resp.status_code == 200:
                    res_data = resp.json()
                    transcript = res_data.get("text", "")
                    if transcript:
                        return {"transcript": transcript, "provider": "wispr_flow"}
        except Exception:
            pass

    # 2. Groq Whisper (whisper-large-v3) if configured
    groq_key = settings.GROQ_API_KEY or settings.LLM_API_KEY or os.getenv("GROQ_API_KEY")
    if groq_key:
        groq_url = "https://api.groq.com/openai/v1/audio/transcriptions"
        headers = {"Authorization": f"Bearer {groq_key}"}
        files = {"file": (file.filename or "recording.webm", audio_bytes, file.content_type or "audio/webm")}
        data = {"model": "whisper-large-v3"}
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.post(groq_url, headers=headers, files=files, data=data)
                if resp.status_code == 200:
                    res_data = resp.json()
                    transcript = res_data.get("text", "")
                    if transcript:
                        return {"transcript": transcript, "provider": "groq_whisper"}
        except Exception:
            pass

    return {
        "transcript": "",
        "provider": "browser_fallback",
        "message": "Neither WISPR_FLOW_API_KEY nor GROQ_API_KEY is configured; using client browser audio fallback.",
    }


@router.post("/parse", response_model=VoiceParseResponse)
def parse_voice(
    payload: VoiceParseRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    voice_input = db.query(VoiceInput).filter(VoiceInput.id == payload.voice_input_id).first()
    original_raw = voice_input.original_text if voice_input else payload.original_text

    parsed = parse_english_kirana_text(payload.english_text, original_raw=original_raw)

    supplier_id = None
    if parsed.vendor_name:
        sup = db.query(Supplier).filter(Supplier.name.ilike(f"%{parsed.vendor_name}%")).first()
        if sup:
            supplier_id = sup.id

    matched_lines = []
    has_yellow = False
    has_red = False

    for idx, l in enumerate(parsed.lines):
        m = match_product_for_line(db, l, supplier_id=supplier_id, line_index=idx)
        if m.confidence == "yellow":
            has_yellow = True
        elif m.confidence == "red":
            has_red = True
        matched_lines.append(m)

    # Determine UI Confirmation Tier
    # Tier A: loose stock (no money) -> one-line card
    # Tier B: bills (all green) -> one Save button summary card
    # Tier C: yellow/unclear -> ask only about unclear lines once
    if parsed.intent in ["LOOSE_STOCK_ADD", "LOOSE_STOCK_SOLD", "STOCK_UPDATE"]:
        tier = "A"
        item_label = matched_lines[0].item_name if matched_lines else "Item"
        qty_label = f"{matched_lines[0].quantity} {matched_lines[0].unit}" if matched_lines else ""
        if parsed.intent == "LOOSE_STOCK_SOLD":
            is_stock_out_term = any(w in original_raw.lower() for w in ["remove", "stock out", "stockout", "reduce", "deduct", "minus", "நீக்கு", "குறை"])
            summary_prompt = f"Stock out {qty_label} {item_label}" if is_stock_out_term else f"Sold {qty_label} {item_label}"
        elif parsed.intent == "STOCK_UPDATE":
            summary_prompt = f"Update {item_label} stock to {qty_label}"
        else:
            summary_prompt = f"Add {qty_label} {item_label}"
    elif parsed.intent == "BILL_IN":
        if has_yellow:
            tier = "C"
            summary_prompt = f"{matched_lines[0].item_name}?"
        else:
            tier = "B"
            vendor_display = parsed.vendor_name or "Wholesale"
            count = len(matched_lines)
            tot = parsed.bill_total_inr or sum((l.line_total_inr or Decimal("0")) for l in matched_lines)
            summary_prompt = f"{vendor_display}, {count} items, Rs {tot:g}"
    elif parsed.intent == "SUPPLIER_QUERY":
        tier = "QUERY"
        summary_prompt = f"{parsed.vendor_name or 'Supplier'} suggested reorder list"
    else:
        tier = "ORDER_DRAFT"
        summary_prompt = f"Draft order for {parsed.vendor_name or 'Supplier'}"

    # Handle SUPPLIER_QUERY payload data
    supplier_query_data = None
    if parsed.intent == "SUPPLIER_QUERY" and supplier_id:
        sup_obj = db.query(Supplier).filter(Supplier.id == supplier_id).first()
        supplier_products = db.query(SupplierProduct).filter(SupplierProduct.supplier_id == supplier_id).all()
        sheet_items = []
        for sp in supplier_products:
            p = sp.product
            curr_stock = get_current_stock_display(p)
            cost_flag = (sp.prev_cost is not None and sp.last_cost != sp.prev_cost)
            needed = max(Decimal("0"), p.target_stock - curr_stock)
            # Round up to pack_size
            pack = sp.pack_size if sp.pack_size and sp.pack_size > 0 else Decimal("1")
            suggested_reorder = (Decimal((needed / pack).__ceil__()) * pack) if needed > 0 else Decimal("0")
            is_low = curr_stock <= p.reorder_level
            sheet_items.append({
                "product_id": p.id,
                "name": p.name,
                "category": p.category,
                "is_loose": p.is_loose,
                "unit": p.display_unit,
                "current_stock": float(curr_stock),
                "reorder_level": float(p.reorder_level),
                "target_stock": float(p.target_stock),
                "pack_size": float(pack),
                "last_cost": float(sp.last_cost),
                "prev_cost": float(sp.prev_cost) if sp.prev_cost else None,
                "cost_changed": cost_flag,
                "suggested_reorder": float(suggested_reorder),
                "is_low": is_low,
            })
        sheet_items.sort(key=lambda x: (not x["is_low"], x["current_stock"]))
        supplier_query_data = {
            "supplier_id": supplier_id,
            "supplier_name": sup_obj.name if sup_obj else parsed.vendor_name,
            "phone": sup_obj.phone if sup_obj else None,
            "items": sheet_items,
        }

    return VoiceParseResponse(
        voice_input_id=payload.voice_input_id,
        intent=parsed.intent,
        tier=tier,
        vendor_name=parsed.vendor_name,
        matched_supplier_id=supplier_id,
        bill_total_inr=parsed.bill_total_inr,
        lines=matched_lines,
        supplier_query_result=supplier_query_data,
        summary_prompt=summary_prompt,
    )


@router.post("/confirm", response_model=VoiceConfirmResponse)
def confirm_voice(
    payload: VoiceConfirmRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return execute_voice_confirmation(db, payload, current_user.id)


@router.post("/undo/{voice_input_id}")
def undo_voice(
    voice_input_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return execute_voice_undo(db, voice_input_id, current_user.id)
