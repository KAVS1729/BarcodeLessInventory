import re
from decimal import Decimal
from typing import List, Optional
from app.schemas import ParsedLineSchema, ParsedPayloadSchema

INTENT_BILL_IN = "BILL_IN"
INTENT_LOOSE_ADD = "LOOSE_STOCK_ADD"
INTENT_LOOSE_SOLD = "LOOSE_STOCK_SOLD"
INTENT_SUPPLIER_QUERY = "SUPPLIER_QUERY"
INTENT_ORDER_DRAFT = "ORDER_DRAFT"
INTENT_STOCK_UPDATE = "STOCK_UPDATE"


def parse_english_kirana_text(english_text: str, original_raw: str = "") -> ParsedPayloadSchema:
    cleaned = english_text.strip()
    raw = original_raw if original_raw else cleaned
    lower = cleaned.lower()

    # 1. Check SUPPLIER_QUERY: e.g. "Murugan Traders", "murugan traders", "Murugan Traders arrived, what do we need?", "Murugan traders reorder"
    known_suppliers_map = {
        "murugan": "Murugan Traders",
        "morgan": "Murugan Traders",
        "morugan": "Murugan Traders",
        "murgan": "Murugan Traders",
        "lakshmi": "Lakshmi Wholesale",
        "laxmi": "Lakshmi Wholesale",
        "annapoorna": "Annapoorna Agencies",
        "annapurna": "Annapoorna Agencies",
    }
    has_supplier_keyword = False
    matched_vendor = None
    for kw, vname in known_suppliers_map.items():
        if kw in lower:
            has_supplier_keyword = True
            matched_vendor = vname
            break

    is_query_phrase = any(w in lower for w in [
        "arrived", "what do we need", "what need", "enna venum", "reorder", "suggest",
        "suggestion", "suggestions", "order sheet", "theva", "need", "vandhachu", "aaya"
    ])
    has_cost = bool(re.search(r"(?:price|rate|cost|\bat\b|@|\brs\.?\b|\binr\b|₹|ரூபா|रुपये)\s*[:=]?\s*\d+", lower))
    has_stock_in_action = any(w in lower for w in ["received", "invoice", "bill", "stock in", "stockin", "சேர்", "சேர்த்தாச்சு", "daalo"])
    has_item_qty = bool(re.search(r"\b\d+(?:\.\d+)?\s*(?:kg|kilo|g|gram|l|litre|liter|ml|pcs|piece|pieces|packet|packets|pack|boxes)\b", lower))

    # Trigger SUPPLIER_QUERY if:
    # 1. It explicitly asks what's needed / arrived / reorder from a supplier
    # 2. Or the user spelled a supplier name without cost, without stock in action, and without item quantity!
    if has_supplier_keyword and (is_query_phrase or (not has_cost and not has_stock_in_action and not has_item_qty)):
        line = ParsedLineSchema(
            intent=INTENT_SUPPLIER_QUERY,
            raw_text=raw,
            vendor_name=matched_vendor,
        )
        return ParsedPayloadSchema(intent=INTENT_SUPPLIER_QUERY, vendor_name=matched_vendor, lines=[line])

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

    # 3. Check STOCK_UPDATE: e.g. "Update idli rice stock to 10 kg" or "Set Tata Salt stock to 25 pcs"
    is_stock_kw = any(w in lower for w in ["stock", "இருப்பு"])
    is_action_kw = any(w in lower for w in ["update", "set", "மாத்து", "ஆக்கு", "பண்ணு", "change", "adjust", "aakku", "pannu", "maathu"])
    if is_stock_kw and is_action_kw:
        qty_m = re.search(r"(\d+(?:\.\d+)?)\s*(kg|kilo|g|gram|l|litre|liter|ml|pcs|piece|pieces|packet|packets|pack|boxes)\b", cleaned, re.I)
        qty = Decimal("1")
        unit = "pcs"
        if qty_m:
            qty = Decimal(qty_m.group(1))
            unit = qty_m.group(2).lower()
            if unit in ["piece", "pieces", "packet", "packets", "pack", "boxes"]:
                unit = "pcs"
            elif unit == "kilo":
                unit = "kg"
            elif unit == "gram":
                unit = "g"
            elif unit in ["litre", "liter"]:
                unit = "l"

        name = cleaned
        name = re.sub(r"(?:\b(?:update|set|change|adjust|stock|to|as|is|aakku|pannu|maathu)\b|மாத்து|ஆக்கு|பண்ணு|இருப்பு)", " ", name, flags=re.I)
        name = re.sub(r"\d+(?:\.\d+)?\s*(?:kg|kilo|g|gram|l|litre|liter|ml|pcs|piece|pieces|packet|packets|pack|boxes)\b", " ", name, flags=re.I)
        name = re.sub(r"[,;:\-_]+", " ", name)
        name = " ".join(name.split()).strip()

        line = ParsedLineSchema(
            intent=INTENT_STOCK_UPDATE,
            raw_text=raw,
            item_name=name or cleaned,
            quantity=qty,
            unit=unit,
        )
        return ParsedPayloadSchema(intent=INTENT_STOCK_UPDATE, lines=[line])

    # 4. Check LOOSE_STOCK_ADD: e.g. "Add 25 kg Ponni rice to loose stock" or "Add idli rice 10kg to loose stock"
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

    # 5. Check Stock Out / Stock Removal / Sold:
    # e.g. "Remove 5 pcs Tata Salt from inventory stock"
    #      "Stock out 10 pcs Gold Winner Sunflower Oil"
    #      "Remove 2 kg Ponni rice from stock"
    #      "Reduce 3 packets Aashirvaad Atta"
    #      "Sold 2 kg Toor dal" or "toor dal 2kg sold" or "2 kg toor dal வித்தாச்சு"
    has_supplier_bill = any(w in lower for w in ["murugan", "morgan", "morugan", "murgan", "lakshmi", "laxmi", "annapoorna", "annapurna", "wholesale", "trader", "traders"]) and any(w in lower for w in ["from", "received", "bill", "invoice"])
    is_stock_out_keyword = bool(re.search(
        r"\b(?:sold|bika|becha|vithachu|sale|remove|stock\s*out|stockout|reduce|deduct|minus|kam\s*karo|hatao|nikalo|take\s*out)\b|வித்தாச்சு|நீக்கு|குறை",
        lower
    ))
    has_cost = bool(re.search(r"(?:price|rate|cost|\bat\b|@|\brs\.?\b|\binr\b|₹|ரூபா|रुपये)\s*[:=]?\s*\d+", lower))

    if is_stock_out_keyword and not has_supplier_bill and not has_cost:
        qty_match = re.search(r"(\d+(?:\.\d+)?)\s*(kg|kilo|g|gram|l|litre|liter|ml|pcs|piece|pieces|packet|packets|pack|boxes)\b", cleaned, re.IGNORECASE)
        qty = Decimal("1")
        unit = "pcs"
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
        else:
            num_match = re.search(r"\b(\d+(?:\.\d+)?)\b", cleaned)
            if num_match:
                qty = Decimal(num_match.group(1))

        name = cleaned
        name = re.sub(r"\b(?:sold|bika|becha|vithachu|sale|remove|stock\s*out|stockout|reduce|deduct|minus|kam\s*karo|hatao|nikalo|take\s*out)\b|வித்தாச்சு|நீக்கு|குறை", " ", name, flags=re.IGNORECASE)
        name = re.sub(r"\b(?:from\s+inventory\s+stock|from\s+inventory|from\s+stock|to\s+stock|inventory\s+stock|inventory|stock|the\s+item|specific\s+item|item|particular\s+item|the|specific|particular)\b", " ", name, flags=re.IGNORECASE)
        name = re.sub(r"\d+(?:\.\d+)?\s*(?:kg|kilo|g|gram|l|litre|liter|ml|pcs|piece|pieces|packet|packets|pack|boxes)\b", " ", name, flags=re.IGNORECASE)
        name = re.sub(r"\b\d+(?:\.\d+)?\b", " ", name)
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

    # 6. Default: BILL_IN (Wholesale / Supplier Inward or Multi-line OCR Bill)
    vendor = None
    if any(w in lower for w in ["murugan", "morgan", "morugan", "murgan"]):
        vendor = "Murugan Traders"
    elif any(w in lower for w in ["lakshmi", "laxmi"]):
        vendor = "Lakshmi Wholesale"
    elif any(w in lower for w in ["annapoorna", "annapurna"]):
        vendor = "Annapoorna Agencies"
    else:
        v_match = re.search(r"(?:from|received from|supplier\s*[:=]?)\s*([^:,\n]+?)(?::|\s+-\s+|,|\s+\d|\n|$)", cleaned, re.IGNORECASE)
        if v_match:
            vendor = v_match.group(1).strip()
        else:
            vendor = "Murugan Traders"

    # Multi-line handling (e.g. from printed invoice OCR)
    raw_lines = [l.strip() for l in cleaned.split("\n") if l.strip()]
    if len(raw_lines) > 1:
        extracted_lines = []
        overall_total = None

        for l in raw_lines:
            tot_m = re.search(r"^(?:total|moththam|grand total)\s*[:=]?\s*(?:rs\.?|inr|₹)?\s*(\d+(?:\.\d+)?)", l, re.I)
            if tot_m:
                overall_total = Decimal(tot_m.group(1))
                continue

            qty_m = re.search(r"(\d+(?:\.\d+)?)\s*(kg|kilo|g|gram|l|litre|liter|ml|pcs|piece|pieces|packet|packets|pack|boxes)\b", l, re.I)
            rate_m = re.search(r"(?:(?:price|rate|cost|\bat\b|@|per\s*kg|\brs\.?\b|\binr\b|₹|ரூபா|रुपये)\s*[:=]?\s*(\d+(?:\.\d+)?)|(\d+(?:\.\d+)?)\s*(?:\brupees\b|\brs\b|\binr\b|₹|ரூபா|रुपये|per\s*kg|\/))", l, re.I)
            line_tot_m = re.search(r"(?:=|total|tot)\s*[:=]?\s*(?:rs\.?|inr|₹)?\s*(\d+(?:\.\d+)?)", l, re.I)

            if qty_m and (rate_m or line_tot_m):
                q = Decimal(qty_m.group(1))
                u = qty_m.group(2).lower()
                if u in ["piece", "pieces", "packet", "packets", "pack", "boxes"]:
                    u = "pcs"
                elif u == "kilo":
                    u = "kg"
                elif u == "gram":
                    u = "g"
                elif u in ["litre", "liter"]:
                    u = "l"

                r = Decimal(rate_m.group(1) or rate_m.group(2)) if rate_m else None
                lt = Decimal(line_tot_m.group(1)) if line_tot_m else (q * r if r else Decimal("0"))

                clean_l = l
                clean_l = re.sub(r"^[-\*\#\d\.\)]+", " ", clean_l)
                clean_l = re.sub(r"\b(?:supplier|items?|invoice|bill|traders?|wholesale|agencies)\b", " ", clean_l, flags=re.I)
                clean_l = re.sub(r"\d+(?:\.\d+)?\s*(?:kg|kilo|g|gram|l|litre|liter|ml|pcs|piece|pieces|packet|packets|pack|boxes)\b", " ", clean_l, flags=re.I)
                clean_l = re.sub(r"(?:price|rate|cost|\bat\b|@|\brs\.?\b|\binr\b|₹|ரூபா|रुपये)\s*[:=]?\s*\d+(?:\.\d+)?", " ", clean_l, flags=re.I)
                clean_l = re.sub(r"\d+(?:\.\d+)?\s*(?:\brupees\b|\brs\b|\binr\b|₹|ரூபா|रुपये|per\s*(?:kg|pcs|l|g)?|\/)", " ", clean_l, flags=re.I)
                clean_l = re.sub(r"(?:=|total|tot)\s*[:=]?\s*(?:rs\.?|inr|₹)?\s*\d+(?:\.\d+)?", " ", clean_l, flags=re.I)
                clean_l = re.sub(r"[@=:\-\*#]+", " ", clean_l)
                clean_l = " ".join(clean_l.split()).strip()

                extracted_lines.append(ParsedLineSchema(
                    intent=INTENT_BILL_IN,
                    raw_text=l,
                    item_name=clean_l or l,
                    quantity=q,
                    unit=u,
                    unit_cost_inr=r,
                    line_total_inr=lt,
                    vendor_name=vendor,
                ))

        if extracted_lines:
            tot_calc = sum((line.line_total_inr or Decimal("0")) for line in extracted_lines)
            return ParsedPayloadSchema(
                intent=INTENT_BILL_IN,
                vendor_name=vendor,
                bill_total_inr=overall_total if overall_total else tot_calc,
                lines=extracted_lines,
            )

    # Single line fallback
    bill_total = None
    tot_match = re.search(r"(?:total|moththam|kul)\s*(?:is|inr|rs|₹)?\s*(\d+(?:\.\d+)?)", cleaned, re.IGNORECASE)
    if tot_match:
        bill_total = Decimal(tot_match.group(1))

    rate = None
    rate_match = re.search(
        r"(?:(?:price|rate|cost|\bat\b|@|per\s*kg|\brs\.?\b|\binr\b|₹|ரூபா|रुपये)\s*[:=]?\s*(\d+(?:\.\d+)?)|(\d+(?:\.\d+)?)\s*(?:\brupees\b|\brs\b|\binr\b|₹|ரூபா|रुपये|per\s*kg|\/))",
        cleaned,
        re.IGNORECASE
    )
    if rate_match:
        rate = Decimal(rate_match.group(1) or rate_match.group(2))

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

    clean_item = cleaned
    clean_item = re.sub(r"\b(?:murugan|morgan|morugan|murgan|lakshmi|laxmi|annapoorna|annapurna)(?:\s+(?:traders?|trade|wholesale|agencies|distributors?))?\b", " ", clean_item, flags=re.IGNORECASE)
    clean_item = re.sub(r"\b(?:supplier|items?|invoice|bill|traders?|wholesale|agencies|distributors?)\b", " ", clean_item, flags=re.IGNORECASE)
    clean_item = re.sub(r"(?:total|moththam|kul)\s*(?:is|inr|rs|₹)?\s*\d+(?:\.\d+)?", " ", clean_item, flags=re.IGNORECASE)
    clean_item = re.sub(r"(?:price|rate|cost|\bat\b|@|\brs\.?\b|\binr\b|₹|ரூபா|रुपये)\s*[:=]?\s*\d+(?:\.\d+)?\s*(?:\brupees\b|\brs\b|\binr\b|₹|ரூபா|रुपये|per\s*(?:kg|pcs|l|g)?|\/)?", " ", clean_item, flags=re.IGNORECASE)
    clean_item = re.sub(r"\d+(?:\.\d+)?\s*(?:\brupees\b|\brs\b|\binr\b|₹|ரூபா|रुपये|per\s*(?:kg|pcs|l|g)?|\/)", " ", clean_item, flags=re.IGNORECASE)
    clean_item = re.sub(r"\b(?:rupees|rupee|rs|inr|₹|ரூபா|रुपये|price|rate|cost)\b", " ", clean_item, flags=re.IGNORECASE)
    clean_item = re.sub(r"\d+(?:\.\d+)?\s*(?:kg|kilo|g|gram|l|litre|liter|ml|pcs|piece|pieces|packet|packets|pack|boxes)\b", " ", clean_item, flags=re.IGNORECASE)
    clean_item = re.sub(r"\b(?:add|சேர்|daalo|received|from|total|bill|to\s+loose\s+stock|loose\s+stock)\b", " ", clean_item, flags=re.IGNORECASE)
    clean_item = re.sub(r"[@=:\-\*#]+", " ", clean_item)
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
