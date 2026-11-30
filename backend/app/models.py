from datetime import datetime, timezone
from decimal import Decimal
from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    JSON,
    Numeric,
    String,
    Text,
)
from sqlalchemy.orm import relationship
from app.database import Base


def utcnow():
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    email = Column(String(120), unique=True, nullable=False, index=True)
    name = Column(String(120), nullable=False)
    role = Column(String(20), nullable=False, default="staff")  # owner | staff
    password_hash = Column(String(255), nullable=False)
    preferred_language = Column(String(20), nullable=True)  # en | ta | hi | tanglish | hinglish
    created_at = Column(DateTime, default=utcnow, nullable=False)


class Supplier(Base):
    __tablename__ = "suppliers"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(160), unique=True, nullable=False, index=True)
    phone = Column(String(40), nullable=True)
    notes = Column(String(255), nullable=True)
    created_at = Column(DateTime, default=utcnow, nullable=False)

    supplier_products = relationship("SupplierProduct", back_populates="supplier")


class CategoryMargin(Base):
    __tablename__ = "category_margins"

    id = Column(Integer, primary_key=True, index=True)
    category = Column(String(80), unique=True, nullable=False, index=True)
    target_margin_pct = Column(Numeric(5, 2), nullable=False, default=Decimal("18.00"))


class Product(Base):
    __tablename__ = "products"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(180), nullable=False, index=True)
    brand = Column(String(100), nullable=True)
    size_or_variant = Column(String(80), nullable=True)
    category = Column(String(80), nullable=False, default="Groceries")
    is_loose = Column(Boolean, nullable=False, default=False)
    base_unit = Column(String(16), nullable=False, default="pcs")  # g | ml | pcs
    display_unit = Column(String(16), nullable=False, default="pcs")  # kg | L | pcs
    pack_size = Column(Numeric(12, 3), nullable=False, default=Decimal("1.000"))
    packed_stock = Column(Numeric(12, 3), nullable=False, default=Decimal("0.000"))
    loose_stock_base = Column(Numeric(14, 3), nullable=False, default=Decimal("0.000"))
    reorder_level = Column(Numeric(12, 3), nullable=False, default=Decimal("5.000"))
    target_stock = Column(Numeric(12, 3), nullable=False, default=Decimal("25.000"))
    cost_price = Column(Numeric(12, 2), nullable=False, default=Decimal("0.00"))
    selling_price = Column(Numeric(12, 2), nullable=False, default=Decimal("0.00"))
    target_margin_pct = Column(Numeric(5, 2), nullable=False, default=Decimal("18.00"))
    is_temp_unnamed = Column(Boolean, nullable=False, default=False)
    is_negative_flagged = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime, default=utcnow, nullable=False)

    aliases = relationship("Alias", back_populates="product")
    supplier_products = relationship("SupplierProduct", back_populates="product")


class SupplierProduct(Base):
    __tablename__ = "supplier_products"

    id = Column(Integer, primary_key=True, index=True)
    supplier_id = Column(Integer, ForeignKey("suppliers.id"), nullable=False, index=True)
    product_id = Column(Integer, ForeignKey("products.id"), nullable=False, index=True)
    last_cost = Column(Numeric(12, 2), nullable=False, default=Decimal("0.00"))
    prev_cost = Column(Numeric(12, 2), nullable=True)
    last_bill_date = Column(DateTime, nullable=True)
    pack_size = Column(Numeric(12, 3), nullable=False, default=Decimal("1.000"))

    supplier = relationship("Supplier", back_populates="supplier_products")
    product = relationship("Product", back_populates="supplier_products")


class Alias(Base):
    __tablename__ = "aliases"

    id = Column(Integer, primary_key=True, index=True)
    raw_text = Column(String(255), nullable=False, index=True)
    normalized_text = Column(String(255), nullable=False, index=True)
    language = Column(String(24), nullable=False, default="en")
    product_id = Column(Integer, ForeignKey("products.id"), nullable=False, index=True)
    supplier_id = Column(Integer, ForeignKey("suppliers.id"), nullable=True, index=True)
    created_by_voice_input_id = Column(Integer, ForeignKey("voice_inputs.id"), nullable=True)
    created_at = Column(DateTime, default=utcnow, nullable=False)

    product = relationship("Product", back_populates="aliases")


class VoiceInput(Base):
    __tablename__ = "voice_inputs"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    original_text = Column(Text, nullable=False)
    detected_language = Column(String(24), nullable=False, default="en")
    english_text = Column(Text, nullable=True)
    number_words_converted = Column(JSON, nullable=True)
    uncertain_terms = Column(JSON, nullable=True)
    parsed_payload = Column(JSON, nullable=True)
    status = Column(String(30), nullable=False, default="TRANSLATED", index=True)
    taps_count = Column(Integer, nullable=False, default=1)
    confirmed_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=utcnow, nullable=False)


class Invoice(Base):
    __tablename__ = "invoices"

    id = Column(Integer, primary_key=True, index=True)
    supplier_id = Column(Integer, ForeignKey("suppliers.id"), nullable=True, index=True)
    voice_input_id = Column(Integer, ForeignKey("voice_inputs.id"), nullable=True)
    bill_total_inr = Column(Numeric(12, 2), nullable=False, default=Decimal("0.00"))
    source_type = Column(String(20), nullable=False, default="voice")  # voice | ocr
    image_path = Column(String(255), nullable=True)
    ocr_raw_text = Column(Text, nullable=True)
    status = Column(String(24), nullable=False, default="CONFIRMED")
    created_at = Column(DateTime, default=utcnow, nullable=False)

    lines = relationship("InvoiceLine", back_populates="invoice")


class InvoiceLine(Base):
    __tablename__ = "invoice_lines"

    id = Column(Integer, primary_key=True, index=True)
    invoice_id = Column(Integer, ForeignKey("invoices.id"), nullable=False, index=True)
    product_id = Column(Integer, ForeignKey("products.id"), nullable=True, index=True)
    raw_text = Column(String(255), nullable=False)
    item_name = Column(String(180), nullable=False)
    size_or_variant = Column(String(80), nullable=True)
    quantity = Column(Numeric(12, 3), nullable=False, default=Decimal("0.000"))
    unit = Column(String(20), nullable=False, default="pcs")
    unit_cost_inr = Column(Numeric(12, 2), nullable=False, default=Decimal("0.00"))
    line_total_inr = Column(Numeric(12, 2), nullable=False, default=Decimal("0.00"))
    check_bill = Column(Boolean, nullable=False, default=False)
    confidence = Column(String(16), nullable=False, default="green")

    invoice = relationship("Invoice", back_populates="lines")


class StockMovement(Base):
    __tablename__ = "stock_movements"

    id = Column(Integer, primary_key=True, index=True)
    product_id = Column(Integer, ForeignKey("products.id"), nullable=False, index=True)
    voice_input_id = Column(Integer, ForeignKey("voice_inputs.id"), nullable=True, index=True)
    invoice_id = Column(Integer, ForeignKey("invoices.id"), nullable=True, index=True)
    movement_type = Column(String(32), nullable=False)
    qty_delta_packed = Column(Numeric(12, 3), nullable=False, default=Decimal("0.000"))
    qty_delta_loose_base = Column(Numeric(14, 3), nullable=False, default=Decimal("0.000"))
    unit_cost_inr = Column(Numeric(12, 2), nullable=True)
    note = Column(String(255), nullable=True)
    is_reversed = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime, default=utcnow, nullable=False)


class PriceAlert(Base):
    __tablename__ = "price_alerts"

    id = Column(Integer, primary_key=True, index=True)
    product_id = Column(Integer, ForeignKey("products.id"), nullable=False, index=True)
    invoice_id = Column(Integer, ForeignKey("invoices.id"), nullable=True)
    old_cost = Column(Numeric(12, 2), nullable=False)
    new_cost = Column(Numeric(12, 2), nullable=False)
    old_selling_price = Column(Numeric(12, 2), nullable=False)
    suggested_selling_price = Column(Numeric(12, 2), nullable=False)
    margin_change_pct = Column(Numeric(6, 2), nullable=False, default=Decimal("0.00"))
    status = Column(String(20), nullable=False, default="PENDING", index=True)
    resolved_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    resolved_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=utcnow, nullable=False)

    product = relationship("Product")


class DraftOrder(Base):
    __tablename__ = "draft_orders"

    id = Column(Integer, primary_key=True, index=True)
    supplier_id = Column(Integer, ForeignKey("suppliers.id"), nullable=False, index=True)
    voice_input_id = Column(Integer, ForeignKey("voice_inputs.id"), nullable=True)
    status = Column(String(20), nullable=False, default="DRAFT")
    items_json = Column(JSON, nullable=False)
    total_estimated_inr = Column(Numeric(12, 2), nullable=False, default=Decimal("0.00"))
    share_text = Column(Text, nullable=True)
    created_at = Column(DateTime, default=utcnow, nullable=False)


class AuditLog(Base):
    __tablename__ = "audit_log"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    action = Column(String(64), nullable=False, index=True)
    entity_type = Column(String(64), nullable=False)
    entity_id = Column(Integer, nullable=True)
    details = Column(JSON, nullable=True)
    created_at = Column(DateTime, default=utcnow, nullable=False)


class IdempotencyKey(Base):
    __tablename__ = "idempotency_keys"

    id = Column(Integer, primary_key=True, index=True)
    key = Column(String(128), unique=True, nullable=False, index=True)
    endpoint = Column(String(128), nullable=False)
    response_json = Column(JSON, nullable=False)
    created_at = Column(DateTime, default=utcnow, nullable=False)
