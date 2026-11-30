import re
from decimal import Decimal
from typing import List, Optional, Tuple
from sqlalchemy.orm import Session

from app.models import Alias, Product, Supplier
from app.schemas import MatchCandidate, MatchedLineOut, ParsedLineSchema

CONFIDENCE_GREEN = "green"
CONFIDENCE_YELLOW = "yellow"
CONFIDENCE_RED = "red"


def normalize_term(text: str) -> str:
    cleaned = re.sub(r"\([^)]*\)", "", text)  # remove bracketed words
    cleaned = re.sub(r"[^\w\s]", " ", cleaned)
    return " ".join(cleaned.lower().split())


def compute_similarity(s1: str, s2: str) -> float:
    t1 = set(s1.split())
    t2 = set(s2.split())
    if not t1 or not t2:
        return 0.0
    intersection = t1.intersection(t2)
    union = t1.union(t2)
    jaccard = len(intersection) / len(union)
    if s1 in s2 or s2 in s1:
        return max(jaccard, 0.85)
    return jaccard


def convert_to_base_unit(product: Product, quantity: Decimal, unit: str) -> Tuple[Decimal, Decimal]:
    u = unit.lower().strip()
    qty = Decimal(str(quantity))
    # product.base_unit: "g" or "ml" or "pcs"
    # returns: (qty_delta_packed, qty_delta_loose_base)
    if product.is_loose:
        if product.base_unit == "g":
            if u in ["kg", "kilo", "kilogram"]:
                base_delta = qty * Decimal("1000")
            else:
                base_delta = qty
            return Decimal("0.000"), base_delta
        elif product.base_unit == "ml":
            if u in ["l", "litre", "liter"]:
                base_delta = qty * Decimal("1000")
            else:
                base_delta = qty
            return Decimal("0.000"), base_delta
        else:
            return Decimal("0.000"), qty
    else:
        # Packed items
        return qty, Decimal("0.000")


def get_current_stock_display(product: Product) -> Decimal:
    if product.is_loose:
        if product.base_unit in ["g", "ml"]:
            return product.loose_stock_base / Decimal("1000")
        return product.loose_stock_base
    return product.packed_stock


def match_product_for_line(
    db: Session,
    line: ParsedLineSchema,
    supplier_id: Optional[int] = None,
    line_index: int = 0,
) -> MatchedLineOut:
    raw_original = line.raw_text.strip()
    norm_raw = normalize_term(raw_original)
    norm_item = normalize_term(line.item_name) if line.item_name else norm_raw

    # 1. Alias lookup: store/supplier alias confirmed = Green
    alias_match = None
    if supplier_id:
        alias_match = db.query(Alias).filter(
            Alias.supplier_id == supplier_id,
            Alias.normalized_text.in_([norm_raw, norm_item]),
        ).first()

    if not alias_match:
        alias_match = db.query(Alias).filter(
            Alias.normalized_text.in_([norm_raw, norm_item])
        ).first()

    if alias_match and alias_match.product:
        prod = alias_match.product
        curr_stock = get_current_stock_display(prod)
        delta_p, delta_l = convert_to_base_unit(prod, line.quantity or Decimal("1"), line.unit or "pcs")
        if line.intent == "STOCK_UPDATE":
            projected = line.quantity or Decimal("0")
        elif line.intent == "LOOSE_STOCK_SOLD":
            projected = curr_stock - (delta_l / Decimal("1000") if prod.is_loose and prod.base_unit in ["g", "ml"] else delta_p)
        else:
            projected = curr_stock + (delta_l / Decimal("1000") if prod.is_loose and prod.base_unit in ["g", "ml"] else delta_p)

        unit_cost = line.unit_cost_inr
        line_tot = line.line_total_inr
        check_bill = False

        if line.quantity and line.quantity > 0 and unit_cost and line_tot:
            expected_tot = line.quantity * unit_cost
            if abs(expected_tot - line_tot) > Decimal("0.05"):
                check_bill = True
                unit_cost = (line_tot / line.quantity).quantize(Decimal("0.01"))

        # Unusual value warning
        unusual_warning = None
        if line.quantity and line.quantity >= Decimal("200"):
            unusual_warning = f"{line.quantity} {line.unit or 'kg'}? OK / Fix"
        elif line.intent == "LOOSE_STOCK_SOLD" and line.quantity and line.quantity > curr_stock:
            unusual_warning = f"Sale ({line.quantity}) > Stock ({curr_stock}). OK / Fix"

        return MatchedLineOut(
            line_index=line_index,
            intent=line.intent,
            raw_text=line.raw_text,
            item_name=line.item_name or prod.name,
            size_or_variant=line.size_or_variant or prod.size_or_variant,
            quantity=line.quantity or Decimal("1"),
            unit=line.unit or prod.display_unit,
            unit_cost_inr=unit_cost,
            line_total_inr=line_tot,
            vendor_name=line.vendor_name,
            matched_product_id=prod.id,
            matched_product_name=prod.name,
            matched_is_loose=prod.is_loose,
            matched_display_unit=prod.display_unit,
            current_stock_display=curr_stock,
            projected_stock_display=projected,
            confidence=CONFIDENCE_GREEN,
            score=1.0,
            check_bill=check_bill,
            unusual_warning=unusual_warning,
            save_as_alias=False,
            candidates=[
                MatchCandidate(
                    product_id=prod.id,
                    product_name=prod.name,
                    size_or_variant=prod.size_or_variant,
                    is_loose=prod.is_loose,
                    display_unit=prod.display_unit,
                    base_unit=prod.base_unit,
                    current_stock_display=curr_stock,
                    score=1.0,
                )
            ],
        )

    # 2. Similarity search across catalog
    products = db.query(Product).all()
    scored: List[Tuple[Product, float]] = []
    search_query = norm_item if norm_item else norm_raw

    for p in products:
        p_norm = normalize_term(p.name)
        sim = compute_similarity(search_query, p_norm)
        if sim > 0.1:
            scored.append((p, sim))

    scored.sort(key=lambda x: x[1], reverse=True)
    candidates = [
        MatchCandidate(
            product_id=p.id,
            product_name=p.name,
            size_or_variant=p.size_or_variant,
            is_loose=p.is_loose,
            display_unit=p.display_unit,
            base_unit=p.base_unit,
            current_stock_display=get_current_stock_display(p),
            score=round(s, 2),
        )
        for p, s in scored[:3]
    ]

    best_match = scored[0] if scored else None
    if best_match and best_match[1] >= 0.85:
        prod, score = best_match
        confidence = CONFIDENCE_GREEN
    elif best_match and best_match[1] >= 0.50:
        prod, score = best_match
        confidence = CONFIDENCE_YELLOW
    else:
        prod = None
        score = 0.0
        confidence = CONFIDENCE_RED

    curr_stock = get_current_stock_display(prod) if prod else Decimal("0")
    projected = curr_stock
    if prod:
        delta_p, delta_l = convert_to_base_unit(prod, line.quantity or Decimal("1"), line.unit or prod.display_unit)
        delta_disp = delta_l / Decimal("1000") if prod.is_loose and prod.base_unit in ["g", "ml"] else delta_p
        if line.intent == "STOCK_UPDATE":
            projected = line.quantity or Decimal("0")
        elif line.intent == "LOOSE_STOCK_SOLD":
            projected = curr_stock - delta_disp
        else:
            projected = curr_stock + delta_disp

    unit_cost = line.unit_cost_inr
    line_tot = line.line_total_inr
    check_bill = False
    if line.quantity and line.quantity > 0 and unit_cost and line_tot:
        expected = line.quantity * unit_cost
        if abs(expected - line_tot) > Decimal("0.05"):
            check_bill = True
            unit_cost = (line_tot / line.quantity).quantize(Decimal("0.01"))

    unusual_warning = None
    if line.quantity and line.quantity >= Decimal("200"):
        unusual_warning = f"{line.quantity} {line.unit or 'kg'}? OK / Fix"

    return MatchedLineOut(
        line_index=line_index,
        intent=line.intent,
        raw_text=line.raw_text,
        item_name=line.item_name or (prod.name if prod else line.raw_text),
        size_or_variant=line.size_or_variant,
        quantity=line.quantity or Decimal("1"),
        unit=line.unit or (prod.display_unit if prod else "pcs"),
        unit_cost_inr=unit_cost,
        line_total_inr=line_tot,
        vendor_name=line.vendor_name,
        matched_product_id=prod.id if prod else None,
        matched_product_name=prod.name if prod else None,
        matched_is_loose=prod.is_loose if prod else False,
        matched_display_unit=prod.display_unit if prod else "pcs",
        current_stock_display=curr_stock,
        projected_stock_display=projected,
        confidence=confidence,
        score=round(score, 2),
        check_bill=check_bill,
        unusual_warning=unusual_warning,
        save_as_alias=(confidence == CONFIDENCE_YELLOW),
        candidates=candidates,
    )
