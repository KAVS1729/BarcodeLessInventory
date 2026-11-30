import re
from decimal import Decimal
from typing import List, Optional
from app.schemas import ParsedLineSchema, ParsedPayloadSchema

INTENT_BILL_IN = "BILL_IN"
INTENT_LOOSE_ADD = "LOOSE_STOCK_ADD"
INTENT_LOOSE_SOLD = "LOOSE_STOCK_SOLD"
INTENT_SUPPLIER_QUERY = "SUPPLIER_QUERY"
INTENT_ORDER_DRAFT = "ORDER_DRAFT"


def parse_english_kirana_text(english_text: str, original_raw: str = "") -> ParsedPayloadSchema:
    cleaned = english_text.strip()
    raw = original_raw if original_raw else cleaned
    lower = cleaned.lower()

    # 1. Check SUPPLIER_QUERY: e.g. "Murugan Traders arrived, what do we need?"
    if "arrived" in lower or "what do we need" in lower or "what need" in lower or "enna venum" in lower:
        vendor_match = re.search(r"^(.*?)\s+(?:arrived|vandhachu|aaya)", cleaned, re.IGNORECASE)
        vendor = vendor_match.group(1).strip() if vendor_match else "Murugan Traders"
        line = ParsedLineSchema(
            intent=INTENT_SUPPLIER_QUERY,
            raw_text=raw,
            vendor_name=vendor,
        )
        return ParsedPayloadSchema(intent=INTENT_SUPPLIER_QUERY, vendor_name=vendor, lines=[line])

    # 2. Check ORDER_DRAFT: e.g. "Order 50 kg rice and 20 kg sugar"
    if lower.startswith("order") or "order podu" in lower:
        items = []
        vendor = None
        matches = re.findall(r"(\d+(?:\.\d+)?)\s*(kg|g|l|ml|pcs|pack|boxes)?\s+([^,]+?)(?:and|,|$)", cleaned, re.IGNORECASE)
        if matches:
            for qty_str, unit_str, name_str in matches:
                name_clean = name_str.replace("order", "").strip()
                if not name_clean:
                    continue
                items.append(ParsedLineSchema(
                    intent=INTENT_ORDER_DRAFT,
                    raw_text=raw,
                    item_name=name_clean,
                    quantity=Decimal(qty_str),
                    unit=(unit_str or "pcs").lower(),
                    vendor_name=vendor,
                ))
        if not items:
            items.append(ParsedLineSchema(intent=INTENT_ORDER_DRAFT, raw_text=raw, item_name=cleaned))
        return ParsedPayloadSchema(intent=INTENT_ORDER_DRAFT, vendor_name=vendor, lines=items)

    # 3. Check LOOSE_STOCK_ADD: e.g. "Add 25 kg Ponni rice to loose stock" or "Add idli rice 10kg to loose stock"
    # Never trigger if wholesale supplier or price/rate is mentioned
    is_loose_add = (
        ("add" in lower or "சேர்" in lower or "சேர்த்தாச்சு" in lower or "daalo" in lower or "loose stock" in lower)
        and ("loose" in lower or "loose stock" in lower)
        and not any(v in lower for v in ["murugan", "morgan", "morugan", "lakshmi", "laxmi", "annapoorna", "annapurna", "trader", "wholesale", "price", "rate", "rupees", "₹"])
    )
    if is_loose_add:
        qty_match = re.search(r"(\d+(?:\.\d+)?)\s*(kg|kilo|g|gram|l|litre|liter|ml|pcs|piece|pieces|packet|packets|pack|boxes)\b", cleaned, re.IGNORECASE)
        qty = Decimal("1")
        unit = "kg"
        if qty_match:
            qty = Decimal(qty_match.group(1))
            unit = qty_match.group(2).lower()
            if unit in ["piece", "pieces", "packet", "packets", "pack", "boxes"]:
                unit = "pcs"
            elif unit == "kilo":
                unit = "kg"
            elif unit == "gram":
                unit = "g"
            elif unit in ["litre", "liter"]:
                unit = "l"

        name = cleaned
        name = re.sub(r"\b(?:add|சேர்|சேர்த்தாச்சு|daalo|to\s+loose\s+stock|loose\s+stock)\b", " ", name, flags=re.IGNORECASE)
        name = re.sub(r"\d+(?:\.\d+)?\s*(?:kg|kilo|g|gram|l|litre|liter|ml|pcs|piece|pieces|packet|packets|pack|boxes)\b", " ", name, flags=re.IGNORECASE)
        name = re.sub(r"[,;:\-_]+", " ", name)
        name = " ".join(name.split()).strip()

        line = ParsedLineSchema(
            intent=INTENT_LOOSE_ADD,
            raw_text=raw,
            item_name=name or cleaned,
            quantity=qty,
            unit=unit,
        )
        return ParsedPayloadSchema(intent=INTENT_LOOSE_ADD, lines=[line])

    # 4. Check LOOSE_STOCK_SOLD: e.g. "Sold 2 kg Toor dal" or "toor dal 2kg sold" or "2 kg toor dal வித்தாச்சு"
    # Never trigger if wholesale supplier or "wholesale" or price/rate is mentioned
    has_supplier = any(w in lower for w in ["murugan", "morgan", "morugan", "murgan", "lakshmi", "laxmi", "annapoorna", "annapurna", "wholesale", "trader", "traders"])
    is_sold_keyword = bool(re.search(r"\b(?:sold|bika|becha|vithachu)\b|வித்தாச்சு|(?<!whole)\bsale\b", lower))
    has_cost = bool(re.search(r"(?:price|rate|cost|\bat\b|@|\brs\.?\b|\binr\b|₹|ரூபா|रुपये)\s*[:=]?\s*\d+", lower))

    if is_sold_keyword and not has_supplier and not has_cost:
        qty_match = re.search(r"(\d+(?:\.\d+)?)\s*(kg|kilo|g|gram|l|litre|liter|ml|pcs|piece|pieces|packet|packets|pack|boxes)\b", cleaned, re.IGNORECASE)
        qty = Decimal("1")
        unit = "kg"
        if qty_match:
            qty = Decimal(qty_match.group(1))
            unit = qty_match.group(2).lower()
            if unit in ["piece", "pieces", "packet", "packets", "pack", "boxes"]:
                unit = "pcs"
            elif unit == "kilo":
                unit = "kg"
            elif unit == "gram":
                unit = "g"
            elif unit in ["litre", "liter"]:
                unit = "l"

        name = cleaned
        name = re.sub(r"\b(?:sold|bika|becha|vithachu|sale)\b|வித்தாச்சு", " ", name, flags=re.IGNORECASE)
        name = re.sub(r"\d+(?:\.\d+)?\s*(?:kg|kilo|g|gram|l|litre|liter|ml|pcs|piece|pieces|packet|packets|pack|boxes)\b", " ", name, flags=re.IGNORECASE)
        name = re.sub(r"[,;:\-_]+", " ", name)
        name = " ".join(name.split()).strip()

        line = ParsedLineSchema(
            intent=INTENT_LOOSE_SOLD,
            raw_text=raw,
            item_name=name or cleaned,
            quantity=qty,
            unit=unit,
        )
        return ParsedPayloadSchema(intent=INTENT_LOOSE_SOLD, lines=[line])

    # 5. Default: BILL_IN (Wholesale / Supplier Inward)
    # Handles:
    # - "Received from Murugan Traders: 50 kg Ponni rice at 52 per kg, total 2600"
    # - "Gold Winner Sunflower Oil, 25 pcs, ₹180, Morgan Traders"
    # - "add idli rice 10kg price 60 rupees murugan trader"
    # - "50 kg sugar 42 rupees lakshmi wholesale"
    vendor = None
    if any(w in lower for w in ["murugan", "morgan", "morugan", "murgan"]):
        vendor = "Murugan Traders"
    elif any(w in lower for w in ["lakshmi", "laxmi"]):
        vendor = "Lakshmi Wholesale"
    elif any(w in lower for w in ["annapoorna", "annapurna"]):
        vendor = "Annapoorna Agencies"
    else:
        v_match = re.search(r"(?:from|received from)\s+([^:,]+?)(?::|\s+-\s+|,|\s+\d)", cleaned, re.IGNORECASE)
        if v_match:
            vendor = v_match.group(1).strip()
        else:
            vendor = "Murugan Traders"  # Default Kirana wholesale supplier

    # Extract Total if present
    bill_total = None
    tot_match = re.search(r"(?:total|moththam|kul)\s*(?:is|inr|rs|₹)?\s*(\d+(?:\.\d+)?)", cleaned, re.IGNORECASE)
    if tot_match:
        bill_total = Decimal(tot_match.group(1))

    # Extract Rate / Unit cost
    rate = None
    rate_match = re.search(
        r"(?:(?:price|rate|cost|\bat\b|@|per\s*kg|\brs\.?\b|\binr\b|₹|ரூபா|रुपये)\s*[:=]?\s*(\d+(?:\.\d+)?)|(\d+(?:\.\d+)?)\s*(?:\brupees\b|\brs\b|\binr\b|₹|ரூபா|रुपये|per\s*kg|\/))",
        cleaned,
        re.IGNORECASE
    )
    if rate_match:
        rate = Decimal(rate_match.group(1) or rate_match.group(2))

    # Extract Quantity and Unit
    qty = Decimal("1")
    unit = "pcs"
    qty_match = re.search(r"(\d+(?:\.\d+)?)\s*(kg|kilo|g|gram|l|litre|liter|ml|pcs|piece|pieces|packet|packets|pack|boxes)\b", cleaned, re.IGNORECASE)
    if qty_match:
        qty = Decimal(qty_match.group(1))
        unit = qty_match.group(2).lower()
        if unit in ["piece", "pieces", "packet", "packets", "pack", "boxes"]:
            unit = "pcs"
        elif unit == "kilo":
            unit = "kg"
        elif unit == "gram":
            unit = "g"
        elif unit in ["litre", "liter"]:
            unit = "l"

    # Clean product item name
    clean_item = cleaned
    clean_item = re.sub(r"\b(?:murugan|morgan|morugan|murgan|lakshmi|laxmi|annapoorna|annapurna)(?:\s+(?:traders?|trade|wholesale|agencies|distributors?))?\b", " ", clean_item, flags=re.IGNORECASE)
    clean_item = re.sub(r"\b(?:traders?|wholesale|agencies|distributors?)\b", " ", clean_item, flags=re.IGNORECASE)
    clean_item = re.sub(r"(?:total|moththam|kul)\s*(?:is|inr|rs|₹)?\s*\d+(?:\.\d+)?", " ", clean_item, flags=re.IGNORECASE)
    clean_item = re.sub(r"(?:price|rate|cost|\bat\b|@|\brs\.?\b|\binr\b|₹|ரூபா|रुपये)\s*[:=]?\s*\d+(?:\.\d+)?\s*(?:\brupees\b|\brs\b|\binr\b|₹|ரூபா|रुपये|per\s*(?:kg|pcs|l|g)?|\/)?", " ", clean_item, flags=re.IGNORECASE)
    clean_item = re.sub(r"\d+(?:\.\d+)?\s*(?:\brupees\b|\brs\b|\binr\b|₹|ரூபா|रुपये|per\s*(?:kg|pcs|l|g)?|\/)", " ", clean_item, flags=re.IGNORECASE)
    clean_item = re.sub(r"\b(?:rupees|rupee|rs|inr|₹|ரூபா|रुपये|price|rate|cost)\b", " ", clean_item, flags=re.IGNORECASE)
    clean_item = re.sub(r"\d+(?:\.\d+)?\s*(?:kg|kilo|g|gram|l|litre|liter|ml|pcs|piece|pieces|packet|packets|pack|boxes)\b", " ", clean_item, flags=re.IGNORECASE)
    clean_item = re.sub(r"\b(?:add|சேர்|daalo|received|from|total|bill|to\s+loose\s+stock|loose\s+stock)\b", " ", clean_item, flags=re.IGNORECASE)
    clean_item = re.sub(r"[,;:\-_]+", " ", clean_item)
    clean_item = " ".join(clean_item.split()).strip()

    unit_cost = rate
    line_tot = bill_total if bill_total else ((qty * unit_cost) if unit_cost else Decimal("0"))
    final_bill_total = bill_total if bill_total else (line_tot if line_tot > 0 else Decimal("0"))

    line = ParsedLineSchema(
        intent=INTENT_BILL_IN,
        raw_text=raw,
        item_name=clean_item or cleaned,
        quantity=qty,
        unit=unit,
        unit_cost_inr=unit_cost,
        line_total_inr=line_tot,
        vendor_name=vendor,
    )
    return ParsedPayloadSchema(
        intent=INTENT_BILL_IN,
        vendor_name=vendor,
        bill_total_inr=final_bill_total,
        lines=[line]
    )
