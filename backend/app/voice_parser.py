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
        # Match pattern: "50 kg rice and 20 kg sugar"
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

    # 3. Check LOOSE_STOCK_ADD: e.g. "Add 25 kg Ponni rice to loose stock"
    if "add" in lower and ("loose" in lower or "loose stock" in lower):
        match = re.search(r"add\s+(\d+(?:\.\d+)?)\s*(kg|g|l|ml|pcs)?\s+(.+?)(?:\s+to\s+loose|\s*$)", cleaned, re.IGNORECASE)
        if match:
            qty = Decimal(match.group(1))
            unit = (match.group(2) or "kg").lower()
            name = match.group(3).strip()
            # clean bracket if any e.g. "Ponni rice (பொன்னி அரிசி)" -> extract main name
            line = ParsedLineSchema(
                intent=INTENT_LOOSE_ADD,
                raw_text=raw,
                item_name=name,
                quantity=qty,
                unit=unit,
            )
            return ParsedPayloadSchema(intent=INTENT_LOOSE_ADD, lines=[line])

    # 4. Check LOOSE_STOCK_SOLD: e.g. "Sold 2 kg Toor dal (துவரம் பருப்பு)"
    if lower.startswith("sold") or "sold" in lower or "sale" in lower:
        match = re.search(r"(?:sold|sale)\s+(\d+(?:\.\d+)?)\s*(kg|g|l|ml|pcs)?\s+(.+)", cleaned, re.IGNORECASE)
        if match:
            qty = Decimal(match.group(1))
            unit = (match.group(2) or "kg").lower()
            name = match.group(3).strip()
            line = ParsedLineSchema(
                intent=INTENT_LOOSE_SOLD,
                raw_text=raw,
                item_name=name,
                quantity=qty,
                unit=unit,
            )
            return ParsedPayloadSchema(intent=INTENT_LOOSE_SOLD, lines=[line])

    # 5. Default: BILL_IN
    # e.g.: "Received from Murugan Traders: 50 kg Ponni rice (பொன்னி அரிசி) at 52 per kg, total 2600"
    vendor = None
    vendor_match = re.search(r"(?:from|received from)\s+([^:,]+?)(?::|\s+-\s+|,|\s+50|\s+\d)", cleaned, re.IGNORECASE)
    if vendor_match:
        vendor = vendor_match.group(1).strip()
    elif "murugan" in lower:
        vendor = "Murugan Traders"
    elif "lakshmi" in lower:
        vendor = "Lakshmi Wholesale"
    elif "annapoorna" in lower:
        vendor = "Annapoorna Agencies"

    # Total match
    bill_total = None
    tot_match = re.search(r"(?:total|moththam|kul)\s*(?:is|inr|rs|₹)?\s*(\d+(?:\.\d+)?)", cleaned, re.IGNORECASE)
    if tot_match:
        bill_total = Decimal(tot_match.group(1))

    # Item details match
    # Example: 50 kg Ponni rice ... at 52 ... total 2600
    line_match = re.search(
        r"(\d+(?:\.\d+)?)\s*(kg|g|l|ml|pcs)?\s+([^,:]+?)\s+(?:at|@|kilo|per kg|kilo ru)\s*(\d+(?:\.\d+)?)",
        cleaned,
        re.IGNORECASE
    )

    if line_match:
        qty = Decimal(line_match.group(1))
        unit = (line_match.group(2) or "kg").lower()
        item_name = line_match.group(3).strip()
        unit_cost = Decimal(line_match.group(4))
        line_tot = bill_total if bill_total else (qty * unit_cost)
        line = ParsedLineSchema(
            intent=INTENT_BILL_IN,
            raw_text=raw,
            item_name=item_name,
            quantity=qty,
            unit=unit,
            unit_cost_inr=unit_cost,
            line_total_inr=line_tot,
            vendor_name=vendor,
        )
        return ParsedPayloadSchema(
            intent=INTENT_BILL_IN,
            vendor_name=vendor,
            bill_total_inr=bill_total if bill_total else line_tot,
            lines=[line]
        )

    # Fallback single line BILL_IN
    line = ParsedLineSchema(
        intent=INTENT_BILL_IN,
        raw_text=raw,
        item_name=cleaned,
        quantity=Decimal("1"),
        unit="pcs",
        vendor_name=vendor,
    )
    return ParsedPayloadSchema(intent=INTENT_BILL_IN, vendor_name=vendor, bill_total_inr=bill_total, lines=[line])
