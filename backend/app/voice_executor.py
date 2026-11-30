import re
from datetime import datetime, timezone
from decimal import Decimal
from typing import List, Optional
from sqlalchemy.orm import Session

from app.models import (
    Alias,
    CategoryMargin,
    DraftOrder,
    IdempotencyKey,
    Invoice,
    InvoiceLine,
    PriceAlert,
    Product,
    StockMovement,
    Supplier,
    SupplierProduct,
    VoiceInput,
)
from app.schemas import ConfirmLineInput, VoiceConfirmRequest, VoiceConfirmResponse
from app.voice_matcher import convert_to_base_unit, get_current_stock_display, normalize_term


def execute_voice_confirmation(
    db: Session,
    payload: VoiceConfirmRequest,
    current_user_id: int,
) -> VoiceConfirmResponse:
    # 1. Idempotency Check: double tap must return identical cached result without duplicate stock updates
    existing_key = db.query(IdempotencyKey).filter(IdempotencyKey.key == payload.idempotency_key).first()
    if existing_key:
        return VoiceConfirmResponse(**existing_key.response_json)

    voice_input = db.query(VoiceInput).filter(VoiceInput.id == payload.voice_input_id).first()
    if voice_input:
        voice_input.taps_count = payload.taps_count
        voice_input.confirmed_at = datetime.now(timezone.utc)
        voice_input.status = "CONFIRMED"

    supplier = None
    if payload.vendor_name:
        supplier = db.query(Supplier).filter(Supplier.name.ilike(f"%{payload.vendor_name}%")).first()
        if not supplier:
            supplier = Supplier(name=payload.vendor_name)
            db.add(supplier)
            db.flush()

    invoice = None
    if payload.intent == "BILL_IN":
        invoice = Invoice(
            supplier_id=supplier.id if supplier else None,
            voice_input_id=payload.voice_input_id,
            bill_total_inr=payload.bill_total_inr or Decimal("0.00"),
            source_type=payload.source_type,
            image_path=payload.image_path,
            ocr_raw_text=payload.ocr_raw_text,
            status="CONFIRMED",
        )
        db.add(invoice)
        db.flush()

    updated_products = []
    created_alerts_count = 0

    for line in payload.lines:
        prod = None
        # Handle new item creation seamlessly
        if line.create_temp_item or not line.matched_product_id:
            clean_name = (line.item_name or line.raw_text or "Product").strip()
            if clean_name.lower().startswith("new item:"):
                clean_name = clean_name[9:].strip()
            clean_name = re.sub(r"^[^\w]+", "", clean_name).strip() or "New Product"

            is_loose_item = (line.unit in ["kg", "g", "kilo", "l", "ml", "litre"] or line.intent in ["LOOSE_STOCK_ADD", "LOOSE_STOCK_SOLD"])
            base_u = "g" if line.unit in ["kg", "g", "kilo"] else ("ml" if line.unit in ["l", "ml", "litre"] else "pcs")

            prod = Product(
                name=clean_name,
                brand="Store Brand",
                category="Groceries",
                is_loose=is_loose_item,
                base_unit=base_u,
                display_unit=line.unit or ("kg" if is_loose_item else "pcs"),
                packed_stock=Decimal("0.000"),
                loose_stock_base=Decimal("0.000"),
                reorder_level=Decimal("5.000"),
                target_stock=Decimal("20.000"),
                cost_price=line.unit_cost_inr or Decimal("0.00"),
                selling_price=(line.unit_cost_inr or Decimal("0.00")) * Decimal("1.2"),
                is_temp_unnamed=False,
            )
            db.add(prod)
            db.flush()

            # Create alias so product is permanently recognized
            norm_name = normalize_term(clean_name)
            alias = Alias(
                raw_text=clean_name,
                normalized_text=norm_name,
                language="ta" if any('\u0b80' <= c <= '\u0bff' for c in clean_name) else "en",
                product_id=prod.id,
                supplier_id=supplier.id if supplier else None,
                created_by_voice_input_id=payload.voice_input_id,
            )
            db.add(alias)

            if supplier:
                sp = SupplierProduct(
                    supplier_id=supplier.id,
                    product_id=prod.id,
                    last_cost=line.unit_cost_inr or Decimal("0.00"),
                    last_bill_date=datetime.now(timezone.utc),
                    pack_size=prod.pack_size or Decimal("1"),
                )
                db.add(sp)
        else:
            prod = db.query(Product).filter(Product.id == line.matched_product_id).first()

        if not prod:
            continue

        # Stock Movements & Inventory Update
        if line.intent == "STOCK_UPDATE":
            new_val = line.quantity or Decimal("0")
            if prod.is_loose:
                new_base = new_val * Decimal("1000") if prod.base_unit in ["g", "ml"] else new_val
                l_delta = new_base - prod.loose_stock_base
                prod.loose_stock_base = new_base
                p_delta = Decimal("0.000")
            else:
                p_delta = new_val - prod.packed_stock
                prod.packed_stock = new_val
                l_delta = Decimal("0.000")
            is_sold = False
        else:
            p_delta, l_delta = convert_to_base_unit(prod, line.quantity, line.unit)
            is_sold = (line.intent == "LOOSE_STOCK_SOLD")

            if is_sold:
                prod.packed_stock -= p_delta
                prod.loose_stock_base -= l_delta
                if prod.packed_stock < 0 or prod.loose_stock_base < 0:
                    prod.is_negative_flagged = True
            else:
                prod.packed_stock += p_delta
                prod.loose_stock_base += l_delta

        # Create stock movement record
        movement = StockMovement(
            product_id=prod.id,
            voice_input_id=payload.voice_input_id,
            invoice_id=invoice.id if invoice else None,
            movement_type=line.intent,
            qty_delta_packed=(-p_delta if is_sold else p_delta),
            qty_delta_loose_base=(-l_delta if is_sold else l_delta),
            unit_cost_inr=line.unit_cost_inr,
            note=f"Voice action: {line.intent}",
        )
        db.add(movement)

        # Record alias if answered/confirmed yellow line
        if line.save_as_alias and line.raw_text:
            existing_alias = db.query(Alias).filter(
                Alias.normalized_text == normalize_term(line.raw_text),
                Alias.product_id == prod.id,
            ).first()
            if not existing_alias:
                alias = Alias(
                    raw_text=line.raw_text,
                    normalized_text=normalize_term(line.raw_text),
                    language="ta" if any('\u0b80' <= c <= '\u0bff' for c in line.raw_text) else "en",
                    product_id=prod.id,
                    supplier_id=supplier.id if supplier else None,
                    created_by_voice_input_id=payload.voice_input_id,
                )
                db.add(alias)

        # Invoice Line
        if invoice:
            inv_line = InvoiceLine(
                invoice_id=invoice.id,
                product_id=prod.id,
                raw_text=line.raw_text,
                item_name=line.item_name,
                size_or_variant=line.size_or_variant,
                quantity=line.quantity,
                unit=line.unit,
                unit_cost_inr=line.unit_cost_inr or Decimal("0.00"),
                line_total_inr=line.line_total_inr or Decimal("0.00"),
                check_bill=line.check_bill,
                confidence=line.confidence,
            )
            db.add(inv_line)

        # Profit Protector: Check cost price increase on BILL_IN
        if line.intent == "BILL_IN" and line.unit_cost_inr and line.unit_cost_inr > 0:
            old_cost = prod.cost_price
            new_cost = line.unit_cost_inr

            # Update supplier product last cost
            if supplier:
                sp = db.query(SupplierProduct).filter(
                    SupplierProduct.supplier_id == supplier.id,
                    SupplierProduct.product_id == prod.id,
                ).first()
                if not sp:
                    sp = SupplierProduct(
                        supplier_id=supplier.id,
                        product_id=prod.id,
                        last_cost=new_cost,
                        prev_cost=old_cost,
                        last_bill_date=datetime.now(timezone.utc),
                        pack_size=prod.pack_size,
                    )
                    db.add(sp)
                else:
                    sp.prev_cost = sp.last_cost
                    sp.last_cost = new_cost
                    sp.last_bill_date = datetime.now(timezone.utc)

            # Check if cost price changed -> create PriceAlert to maintain target margin
            if old_cost > 0 and new_cost and new_cost != old_cost:
                cat_margin = db.query(CategoryMargin).filter(CategoryMargin.category == prod.category).first()
                target_pct = cat_margin.target_margin_pct if cat_margin else Decimal("18.00")
                suggested_price = (new_cost / (Decimal("1") - (target_pct / Decimal("100")))).quantize(Decimal("1.00"))
                margin_change = (((prod.selling_price - new_cost) / new_cost) * Decimal("100")).quantize(Decimal("0.01"))

                alert = PriceAlert(
                    product_id=prod.id,
                    invoice_id=invoice.id if invoice else None,
                    old_cost=old_cost,
                    new_cost=new_cost,
                    old_selling_price=prod.selling_price,
                    suggested_selling_price=suggested_price,
                    margin_change_pct=margin_change,
                    status="PENDING",
                )
                db.add(alert)
                created_alerts_count += 1

            # Update product base cost price
            prod.cost_price = new_cost

        curr_disp = get_current_stock_display(prod)
        needed = max(Decimal("0"), prod.target_stock - curr_disp)
        pack = prod.pack_size if prod.pack_size and prod.pack_size > 0 else Decimal("1")
        sugg_reorder = (Decimal((needed / pack).__ceil__()) * pack) if needed > 0 else Decimal("0")
        is_low = curr_disp <= prod.reorder_level

        updated_products.append({
            "product_id": prod.id,
            "product_name": prod.name,
            "new_packed_stock": float(prod.packed_stock),
            "new_loose_stock_display": float(curr_disp),
            "unit": prod.display_unit,
            "suggested_reorder": float(sugg_reorder),
            "is_low": is_low,
        })

    # Summary message under 8 words in spoken/preferred language
    if payload.intent == "LOOSE_STOCK_SOLD":
        first_prod = updated_products[0] if updated_products else None
        p_name = first_prod["product_name"] if first_prod else "Item"
        left = first_prod["new_packed_stock"] if (first_prod and first_prod["new_packed_stock"] > 0) else (first_prod["new_loose_stock_display"] if first_prod else 0)
        unit = first_prod["unit"] if first_prod else "pcs"
        message = f"Stock out {p_name}. {left:g} {unit} left."
    elif payload.intent == "LOOSE_STOCK_ADD":
        first_prod = updated_products[0] if updated_products else None
        left = first_prod["new_loose_stock_display"] if first_prod else 0
        unit = first_prod["unit"] if first_prod else "kg"
        message = f"Added. Total {left:g} {unit} stock."
    elif payload.intent == "STOCK_UPDATE":
        first_prod = updated_products[0] if updated_products else None
        p_name = first_prod["product_name"] if first_prod else "Item"
        left = first_prod["new_packed_stock"] if (first_prod and first_prod["new_packed_stock"] > 0) else (first_prod["new_loose_stock_display"] if first_prod else 0)
        unit = first_prod["unit"] if first_prod else "pcs"
        message = f"Updated {p_name} stock to {left:g} {unit}."
    else:
        message = f"Saved {payload.vendor_name or 'Wholesale'}. Stock updated."
        if created_alerts_count > 0:
            message += f" ⚠️ Price alert: {created_alerts_count} item cost changed! Check suggested selling price."
        v_name = payload.vendor_name or "Bill"
        message = f"Saved {v_name}. Stock updated."

    response = VoiceConfirmResponse(
        voice_input_id=payload.voice_input_id,
        status="CONFIRMED",
        message=message,
        undo_available_seconds=60,
        created_alerts_count=created_alerts_count,
        invoice_id=invoice.id if invoice else None,
        updated_products=updated_products,
    )

    # Store idempotency key
    idem = IdempotencyKey(
        key=payload.idempotency_key,
        endpoint="/voice/confirm",
        response_json=response.model_dump(),
    )
    db.add(idem)
    db.commit()

    return response


def execute_voice_undo(db: Session, voice_input_id: int, user_id: int) -> dict:
    movements = db.query(StockMovement).filter(
        StockMovement.voice_input_id == voice_input_id,
        StockMovement.is_reversed.is_(False),
    ).all()

    if not movements:
        return {"success": False, "message": "Nothing to undo or already reversed"}

    for m in movements:
        prod = db.query(Product).filter(Product.id == m.product_id).first()
        if prod:
            prod.packed_stock -= m.qty_delta_packed
            prod.loose_stock_base -= m.qty_delta_loose_base
        m.is_reversed = True

    # Revert aliases learned in this voice input
    db.query(Alias).filter(Alias.created_by_voice_input_id == voice_input_id).delete()

    voice_input = db.query(VoiceInput).filter(VoiceInput.id == voice_input_id).first()
    if voice_input:
        voice_input.status = "UNDONE"

    db.commit()
    return {"success": True, "message": "Reversed successfully"}
