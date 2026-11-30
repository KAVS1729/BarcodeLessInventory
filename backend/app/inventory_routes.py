from decimal import Decimal
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import (
    Alias,
    DraftOrder,
    Invoice,
    InvoiceLine,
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
    ProductCreateRequest,
    RenameTempProductRequest,
    StockAdjustRequest,
)
from app.security import get_current_user, require_owner
from app.voice_matcher import get_current_stock_display, normalize_term

inventory_router = APIRouter(prefix="/inventory", tags=["Inventory & Features"])


# 1. Stock Listing (Loose vs Packed)
@inventory_router.get("/stock")
def get_stock(
    view_type: Optional[str] = Query(None),  # loose | packed | low
    category: Optional[str] = Query(None),
    search: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    query = db.query(Product)
    if view_type == "loose":
        query = query.filter(Product.is_loose.is_(True))
    elif view_type == "packed":
        query = query.filter(Product.is_loose.is_(False))
    elif view_type == "low":
        pass  # filtered in python due to loose unit conversion

    if category:
        query = query.filter(Product.category == category)
    if search:
        query = query.filter(Product.name.ilike(f"%{search}%"))

    products = query.order_by(Product.name).all()
    results = []
    for p in products:
        disp_stock = get_current_stock_display(p)
        is_low = disp_stock <= p.reorder_level
        if view_type == "low" and not is_low:
            continue
        results.append({
            "id": p.id,
            "name": p.name,
            "brand": p.brand,
            "size_or_variant": p.size_or_variant,
            "category": p.category,
            "is_loose": p.is_loose,
            "base_unit": p.base_unit,
            "display_unit": p.display_unit,
            "packed_stock": float(p.packed_stock),
            "loose_stock_base": float(p.loose_stock_base),
            "current_stock_display": float(disp_stock),
            "reorder_level": float(p.reorder_level),
            "target_stock": float(p.target_stock),
            "cost_price": float(p.cost_price),
            "selling_price": float(p.selling_price),
            "is_low": is_low,
            "is_temp_unnamed": p.is_temp_unnamed,
            "is_negative_flagged": p.is_negative_flagged,
        })
    return results


# 1B. Create New Product
@inventory_router.post("/products")
def create_product(
    payload: ProductCreateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    u = payload.display_unit.lower().strip()
    if payload.is_loose:
        base_unit = "g" if u in ["kg", "g", "kilo"] else ("ml" if u in ["l", "ml", "litre"] else "pcs")
        loose_base = payload.loose_stock * Decimal("1000") if base_unit in ["g", "ml"] else payload.loose_stock
        packed_val = Decimal("0.000")
    else:
        base_unit = "pcs"
        packed_val = payload.packed_stock
        loose_base = Decimal("0.000")

    prod = Product(
        name=payload.name.strip(),
        brand=payload.brand or "Store Brand",
        category=payload.category or "Groceries",
        size_or_variant=payload.size_or_variant or "Standard",
        is_loose=payload.is_loose,
        base_unit=base_unit,
        display_unit=payload.display_unit,
        packed_stock=packed_val,
        loose_stock_base=loose_base,
        reorder_level=payload.reorder_level,
        target_stock=payload.target_stock,
        cost_price=payload.cost_price,
        selling_price=payload.selling_price if payload.selling_price > 0 else (payload.cost_price * Decimal("1.2")),
        is_temp_unnamed=False,
    )
    db.add(prod)
    db.flush()

    # Create Alias so voice recognizes the new product immediately
    norm_name = normalize_term(payload.name)
    existing_alias = db.query(Alias).filter(Alias.normalized_text == norm_name, Alias.product_id == prod.id).first()
    if not existing_alias:
        alias = Alias(
            raw_text=payload.name,
            normalized_text=norm_name,
            language="ta" if any('\u0b80' <= c <= '\u0bff' for c in payload.name) else "en",
            product_id=prod.id,
            supplier_id=payload.supplier_id,
        )
        db.add(alias)

    if payload.supplier_id:
        sp = SupplierProduct(
            supplier_id=payload.supplier_id,
            product_id=prod.id,
            supplier_sku=f"SKU-{prod.id}",
            last_cost=payload.cost_price,
            pack_size=Decimal("1"),
            lead_time_days=2,
        )
        db.add(sp)

    if packed_val > 0 or loose_base > 0:
        movement = StockMovement(
            product_id=prod.id,
            movement_type="INITIAL_STOCK",
            qty_delta_packed=packed_val,
            qty_delta_loose_base=loose_base,
            unit_cost_inr=payload.cost_price,
            note="Initial stock creation",
        )
        db.add(movement)

    db.commit()
    db.refresh(prod)

    disp_stock = get_current_stock_display(prod)
    return {
        "id": prod.id,
        "name": prod.name,
        "brand": prod.brand,
        "size_or_variant": prod.size_or_variant,
        "category": prod.category,
        "is_loose": prod.is_loose,
        "base_unit": prod.base_unit,
        "display_unit": prod.display_unit,
        "packed_stock": float(prod.packed_stock),
        "loose_stock_base": float(prod.loose_stock_base),
        "current_stock_display": float(disp_stock),
        "reorder_level": float(prod.reorder_level),
        "target_stock": float(prod.target_stock),
        "cost_price": float(prod.cost_price),
        "selling_price": float(prod.selling_price),
        "is_low": disp_stock <= prod.reorder_level,
        "is_temp_unnamed": prod.is_temp_unnamed,
    }


# 1C. Adjust Product Stock Directly
@inventory_router.patch("/products/{product_id}/stock")
def adjust_product_stock(
    product_id: int,
    payload: StockAdjustRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    prod = db.query(Product).filter(Product.id == product_id).first()
    if not prod:
        raise HTTPException(status_code=404, detail="Product not found")

    old_disp = get_current_stock_display(prod)
    new_val = payload.new_stock

    if prod.is_loose:
        new_base = new_val * Decimal("1000") if prod.base_unit in ["g", "ml"] else new_val
        l_delta = new_base - prod.loose_stock_base
        prod.loose_stock_base = new_base
        p_delta = Decimal("0.000")
    else:
        p_delta = new_val - prod.packed_stock
        prod.packed_stock = new_val
        l_delta = Decimal("0.000")

    if payload.cost_price is not None:
        prod.cost_price = payload.cost_price
    if payload.selling_price is not None:
        prod.selling_price = payload.selling_price
    if payload.reorder_level is not None:
        prod.reorder_level = payload.reorder_level

    movement = StockMovement(
        product_id=prod.id,
        movement_type="STOCK_ADJUSTMENT",
        qty_delta_packed=p_delta,
        qty_delta_loose_base=l_delta,
        unit_cost_inr=prod.cost_price,
        note=payload.note or f"Stock adjusted from {old_disp} to {new_val}",
    )
    db.add(movement)
    db.commit()
    db.refresh(prod)

    disp_stock = get_current_stock_display(prod)
    return {
        "id": prod.id,
        "name": prod.name,
        "current_stock_display": float(disp_stock),
        "packed_stock": float(prod.packed_stock),
        "loose_stock_base": float(prod.loose_stock_base),
        "cost_price": float(prod.cost_price),
        "selling_price": float(prod.selling_price),
        "reorder_level": float(prod.reorder_level),
        "is_low": disp_stock <= prod.reorder_level,
        "message": f"Stock for {prod.name} successfully updated to {disp_stock} {prod.display_unit}."
    }


# 1D. Delete Product
@inventory_router.delete("/products/{product_id}")
def delete_product(
    product_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_owner),
):
    prod = db.query(Product).filter(Product.id == product_id).first()
    if not prod:
        raise HTTPException(status_code=404, detail="Product not found")

    db.query(Alias).filter(Alias.product_id == product_id).delete()
    db.query(SupplierProduct).filter(SupplierProduct.product_id == product_id).delete()
    db.query(InvoiceLine).filter(InvoiceLine.product_id == product_id).delete()
    db.query(StockMovement).filter(StockMovement.product_id == product_id).delete()
    db.query(PriceAlert).filter(PriceAlert.product_id == product_id).delete()
    db.delete(prod)
    db.commit()
    return {"success": True, "message": f"Product {prod.name} removed successfully"}


# 2. Profit Protector Alerts & Action
@inventory_router.get("/price-alerts")
def get_price_alerts(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    alerts = db.query(PriceAlert).filter(PriceAlert.status == "PENDING").order_by(PriceAlert.created_at.desc()).all()
    results = []
    for a in alerts:
        p = a.product or db.query(Product).filter(Product.id == a.product_id).first()
        diff = float(a.new_cost - a.old_cost)
        if diff > 0:
            prompt_str = f"{p.name if p else 'Item'} cost up Rs {diff:g}. New price Rs {float(a.suggested_selling_price):g} to keep margin?"
        else:
            prompt_str = f"{p.name if p else 'Item'} cost changed by Rs {diff:g}. Adjust price to Rs {float(a.suggested_selling_price):g}?"

        results.append({
            "id": a.id,
            "product_id": a.product_id,
            "product_name": p.name if p else "Product",
            "old_cost": float(a.old_cost),
            "new_cost": float(a.new_cost),
            "diff_cost": diff,
            "old_selling_price": float(a.old_selling_price),
            "suggested_selling_price": float(a.suggested_selling_price),
            "margin_change_pct": float(a.margin_change_pct),
            "prompt": prompt_str,
            "created_at": a.created_at.isoformat(),
        })
    return results


@inventory_router.post("/price-alerts/{alert_id}/action")
def act_on_price_alert(
    alert_id: int,
    payload: PriceAlertActionRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_owner),
):
    alert = db.query(PriceAlert).filter(PriceAlert.id == alert_id).first()
    if not alert:
        raise HTTPException(status_code=404, detail="Price alert not found")

    prod = db.query(Product).filter(Product.id == alert.product_id).first()
    if payload.approve:
        alert.status = "APPROVED"
        if prod:
            prod.selling_price = alert.suggested_selling_price
    else:
        alert.status = "REJECTED"

    alert.resolved_by = current_user.id
    db.commit()
    return {"status": alert.status, "product_id": alert.product_id}


# 3. Needs Attention List (never a popup, never blocking)
@inventory_router.get("/needs-attention")
def get_needs_attention(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    items = []
    # Pending voice inputs
    pending_voice = db.query(VoiceInput).filter(VoiceInput.status == "TRANSLATED").all()
    for pv in pending_voice:
        items.append({
            "type": "PENDING_VOICE",
            "id": pv.id,
            "title": f"Unconfirmed voice: {pv.original_text[:30]}...",
            "details": pv.english_text,
            "action_label": "Review Card",
            "badge": "Pending Voice",
        })

    # Unnamed temp items
    temp_prods = db.query(Product).filter(Product.is_temp_unnamed.is_(True)).all()
    for tp in temp_prods:
        items.append({
            "type": "UNNAMED_ITEM",
            "id": tp.id,
            "title": tp.name,
            "details": f"Added as temporary item. Stock: {float(tp.packed_stock + tp.loose_stock_base)}",
            "action_label": "Name it now",
            "badge": "Name it later",
        })

    # Negative stock items
    neg_prods = db.query(Product).filter(Product.is_negative_flagged.is_(True)).all()
    for np in neg_prods:
        items.append({
            "type": "NEGATIVE_STOCK",
            "id": np.id,
            "title": f"{np.name} has negative stock",
            "details": f"Display: {float(get_current_stock_display(np))} {np.display_unit}",
            "action_label": "Adjust Stock",
            "badge": "Negative Stock",
        })

    # Pending Price alerts
    alerts_count = db.query(PriceAlert).filter(PriceAlert.status == "PENDING").count()
    if alerts_count > 0:
        items.append({
            "type": "PRICE_ALERTS",
            "id": 0,
            "title": f"{alerts_count} Price increase alerts waiting",
            "details": "Wholesale costs increased. Review suggested selling prices.",
            "action_label": "Review Alerts",
            "badge": f"{alerts_count} alerts",
        })

    return items


# 4. Rename Unnamed Temporary Product
@inventory_router.post("/products/{product_id}/rename")
def rename_temp_product(
    product_id: int,
    payload: RenameTempProductRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    p = db.query(Product).filter(Product.id == product_id).first()
    if not p:
        raise HTTPException(status_code=404, detail="Product not found")
    p.name = payload.name.strip()
    p.is_temp_unnamed = False
    if payload.category:
        p.category = payload.category
    if payload.selling_price:
        p.selling_price = payload.selling_price
    db.commit()
    return {"id": p.id, "name": p.name}


# 5. Supplier Sheet & Order Draft
@inventory_router.get("/suppliers")
def get_suppliers(db: Session = Depends(get_db)):
    return db.query(Supplier).all()


@inventory_router.get("/suppliers/{supplier_id}/sheet")
@inventory_router.get("/suppliers/{supplier_id}/order-sheet")
def get_supplier_sheet(supplier_id: int, db: Session = Depends(get_db)):
    sup = db.query(Supplier).filter(Supplier.id == supplier_id).first()
    if not sup:
        raise HTTPException(status_code=404, detail="Supplier not found")

    sp_list = db.query(SupplierProduct).filter(SupplierProduct.supplier_id == supplier_id).all()
    items = []
    for sp in sp_list:
        p = sp.product
        curr_stock = get_current_stock_display(p)
        needed = max(Decimal("0"), p.target_stock - curr_stock)
        pack = sp.pack_size if sp.pack_size and sp.pack_size > 0 else Decimal("1")
        suggested = (Decimal((needed / pack).__ceil__()) * pack) if needed > 0 else Decimal("0")
        is_low = curr_stock <= p.reorder_level
        cost_diff = (sp.prev_cost is not None and sp.last_cost != sp.prev_cost)
        items.append({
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
            "cost_changed": cost_diff,
            "suggested_reorder": float(suggested),
            "is_low": is_low,
        })
    items.sort(key=lambda x: (not x["is_low"], x["current_stock"]))
    return {"supplier_id": sup.id, "supplier_name": sup.name, "phone": sup.phone, "items": items}


@inventory_router.post("/draft-orders")
def create_draft_order(
    payload: DraftOrderCreateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    sup = db.query(Supplier).filter(Supplier.id == payload.supplier_id).first()
    if not sup:
        raise HTTPException(status_code=404, detail="Supplier not found")

    lines = []
    total = Decimal("0.00")
    share_lines = [f"Order for {sup.name}:"]
    for it in payload.items:
        p_id = it.get("product_id")
        qty = Decimal(str(it.get("quantity", 0)))
        unit = it.get("unit", "pcs")
        p = db.query(Product).filter(Product.id == p_id).first() if p_id else None
        name = p.name if p else it.get("name", "Item")
        cost = p.cost_price if p else Decimal("0.00")
        subtotal = qty * cost
        total += subtotal
        lines.append({"product_id": p_id, "name": name, "quantity": float(qty), "unit": unit, "cost": float(cost)})
        share_lines.append(f"- {name}: {qty} {unit}")

    share_text = "\n".join(share_lines)
    draft = DraftOrder(
        supplier_id=sup.id,
        voice_input_id=payload.voice_input_id,
        items_json=lines,
        total_estimated_inr=total,
        share_text=share_text,
    )
    db.add(draft)
    db.commit()
    db.refresh(draft)

    return {
        "id": draft.id,
        "supplier_name": sup.name,
        "total_estimated_inr": float(total),
        "items": lines,
        "share_text": share_text,
    }


# 6. Alias Manager
@inventory_router.get("/aliases")
def get_aliases(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    aliases = db.query(Alias).order_by(Alias.created_at.desc()).limit(100).all()
    results = []
    for a in aliases:
        results.append({
            "id": a.id,
            "raw_text": a.raw_text,
            "language": a.language,
            "product_id": a.product_id,
            "product_name": a.product.name if a.product else "Unknown",
            "supplier_id": a.supplier_id,
            "created_at": a.created_at.isoformat(),
        })
    return results


@inventory_router.post("/aliases")
def create_alias(payload: AliasCreateRequest, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    from app.voice_matcher import normalize_term
    alias = Alias(
        raw_text=payload.raw_text,
        normalized_text=normalize_term(payload.raw_text),
        language=payload.language,
        product_id=payload.product_id,
        supplier_id=payload.supplier_id,
    )
    db.add(alias)
    db.commit()
    return {"status": "ok", "id": alias.id}


# 7. Owner Dashboard Stats
@inventory_router.get("/dashboard-stats")
def get_dashboard_stats(db: Session = Depends(get_db), current_user: User = Depends(require_owner)):
    confirmed_inputs = db.query(VoiceInput).filter(VoiceInput.status == "CONFIRMED").all()
    total_taps = sum(v.taps_count for v in confirmed_inputs)
    total_count = len(confirmed_inputs)
    avg_taps = round(total_taps / total_count, 2) if total_count > 0 else 1.0

    low_stock_count = 0
    prods = db.query(Product).all()
    for p in prods:
        if get_current_stock_display(p) <= p.reorder_level:
            low_stock_count += 1

    alerts_count = db.query(PriceAlert).filter(PriceAlert.status == "PENDING").count()
    unnamed_count = db.query(Product).filter(Product.is_temp_unnamed.is_(True)).count()

    return {
        "avg_taps_per_entry": avg_taps,
        "total_voice_entries": total_count,
        "low_stock_count": low_stock_count,
        "price_alerts_count": alerts_count,
        "unnamed_items_count": unnamed_count,
    }
