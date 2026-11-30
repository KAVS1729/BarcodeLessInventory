from datetime import datetime
from decimal import Decimal
from typing import Any, List, Optional
from pydantic import BaseModel, Field


class LoginRequest(BaseModel):
    email: str
    password: str


class UserOut(BaseModel):
    id: int
    email: str
    name: str
    role: str
    preferred_language: Optional[str] = None

    class Config:
        from_attributes = True


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


class LanguageUpdateRequest(BaseModel):
    preferred_language: str = Field(..., pattern="^(en|ta|hi|tanglish|hinglish)$")


class VoiceTranslateRequest(BaseModel):
    original_text: str
    preferred_language: Optional[str] = None


class VoiceTranslateResponse(BaseModel):
    voice_input_id: int
    detected_language: str
    english_text: str
    number_words_converted: List[dict] = []
    uncertain_terms: List[str] = []
    status: str


class ParsedLineSchema(BaseModel):
    intent: str = Field(..., pattern="^(BILL_IN|LOOSE_STOCK_ADD|LOOSE_STOCK_SOLD|SUPPLIER_QUERY|ORDER_DRAFT|STOCK_UPDATE)$")
    raw_text: str
    item_name: str = ""
    size_or_variant: Optional[str] = None
    quantity: Optional[Decimal] = None
    unit: Optional[str] = None
    unit_cost_inr: Optional[Decimal] = None
    line_total_inr: Optional[Decimal] = None
    vendor_name: Optional[str] = None


class ParsedPayloadSchema(BaseModel):
    intent: str = Field(..., pattern="^(BILL_IN|LOOSE_STOCK_ADD|LOOSE_STOCK_SOLD|SUPPLIER_QUERY|ORDER_DRAFT|STOCK_UPDATE)$")
    vendor_name: Optional[str] = None
    bill_total_inr: Optional[Decimal] = None
    lines: List[ParsedLineSchema] = []


class VoiceParseRequest(BaseModel):
    voice_input_id: int
    english_text: str
    original_text: Optional[str] = None


class MatchCandidate(BaseModel):
    product_id: int
    product_name: str
    size_or_variant: Optional[str] = None
    is_loose: bool
    display_unit: str
    base_unit: str
    current_stock_display: Decimal
    score: float


class MatchedLineOut(BaseModel):
    line_index: int
    intent: str
    raw_text: str
    item_name: str
    size_or_variant: Optional[str] = None
    quantity: Decimal
    unit: str
    unit_cost_inr: Optional[Decimal] = None
    line_total_inr: Optional[Decimal] = None
    vendor_name: Optional[str] = None
    matched_product_id: Optional[int] = None
    matched_product_name: Optional[str] = None
    matched_is_loose: bool = False
    matched_display_unit: Optional[str] = None
    current_stock_display: Optional[Decimal] = None
    projected_stock_display: Optional[Decimal] = None
    confidence: str  # green | yellow | red
    score: float
    check_bill: bool = False
    unusual_warning: Optional[str] = None
    save_as_alias: bool = False
    candidates: List[MatchCandidate] = []


class VoiceParseResponse(BaseModel):
    voice_input_id: int
    intent: str
    tier: str  # A | B | C | QUERY | ORDER_DRAFT
    vendor_name: Optional[str] = None
    matched_supplier_id: Optional[int] = None
    bill_total_inr: Optional[Decimal] = None
    lines: List[MatchedLineOut] = []
    supplier_query_result: Optional[dict] = None
    summary_prompt: str


class ConfirmLineInput(BaseModel):
    intent: str
    raw_text: str
    item_name: str
    size_or_variant: Optional[str] = None
    quantity: Decimal
    unit: str
    unit_cost_inr: Optional[Decimal] = None
    line_total_inr: Optional[Decimal] = None
    matched_product_id: Optional[int] = None
    confidence: str = "green"
    check_bill: bool = False
    save_as_alias: bool = False
    create_temp_item: bool = False


class VoiceConfirmRequest(BaseModel):
    voice_input_id: int
    intent: str
    vendor_name: Optional[str] = None
    bill_total_inr: Optional[Decimal] = None
    lines: List[ConfirmLineInput]
    idempotency_key: str
    taps_count: int = 1
    source_type: str = "voice"
    ocr_raw_text: Optional[str] = None
    image_path: Optional[str] = None


class VoiceConfirmResponse(BaseModel):
    voice_input_id: int
    status: str
    message: str
    undo_available_seconds: int = 60
    created_alerts_count: int = 0
    invoice_id: Optional[int] = None
    draft_order_id: Optional[int] = None
    updated_products: List[dict] = []


class PriceAlertActionRequest(BaseModel):
    approve: bool


class AliasCreateRequest(BaseModel):
    raw_text: str
    language: str = "en"
    product_id: int
    supplier_id: Optional[int] = None


class RenameTempProductRequest(BaseModel):
    name: str
    category: Optional[str] = None
    selling_price: Optional[Decimal] = None


class DraftOrderCreateRequest(BaseModel):
    supplier_id: int
    items: List[dict]
    voice_input_id: Optional[int] = None


class ProductCreateRequest(BaseModel):
    name: str
    brand: Optional[str] = "Store Brand"
    category: Optional[str] = "Groceries"
    size_or_variant: Optional[str] = "Standard"
    is_loose: bool = False
    display_unit: str = "pcs"
    packed_stock: Decimal = Decimal("0")
    loose_stock: Decimal = Decimal("0")
    cost_price: Decimal = Decimal("0")
    selling_price: Decimal = Decimal("0")
    reorder_level: Decimal = Decimal("5")
    target_stock: Decimal = Decimal("20")
    supplier_id: Optional[int] = None


class StockAdjustRequest(BaseModel):
    new_stock: Decimal
    cost_price: Optional[Decimal] = None
    selling_price: Optional[Decimal] = None
    reorder_level: Optional[Decimal] = None
    note: Optional[str] = "Manual inventory adjustment"
