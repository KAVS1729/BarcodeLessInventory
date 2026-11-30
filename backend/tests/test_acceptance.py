import os
import sys
from decimal import Decimal
from pathlib import Path

backend_dir = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(backend_dir))

from app.database import Base, SessionLocal, engine
from app.models import (
    Alias,
    IdempotencyKey,
    PriceAlert,
    Product,
    StockMovement,
    Supplier,
    SupplierProduct,
    User,
    VoiceInput,
)
from app.schemas import (
    ConfirmLineInput,
    VoiceConfirmRequest,
    VoiceParseRequest,
    VoiceTranslateRequest,
)
from app.seed import seed_database
from app.voice_executor import execute_voice_confirmation, execute_voice_undo
from app.voice_matcher import match_product_for_line
from app.voice_parser import parse_english_kirana_text
from app.voice_translator import mock_or_rule_translate


def setup_module():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    seed_database(db)
    db.close()


def test_acceptance_1_tamil_loose_sold_and_undo():
    """1. Sold 2 kg Toor dal shows one-line card with OK; stock changes only after OK; Undo restores it."""
    db = SessionLocal()
    try:
        # Check Toor Dal starting stock (seeded at 20000g = 20kg)
        toor = db.query(Product).filter(Product.name == "Toor Dal").first()
        initial_stock = toor.loose_stock_base  # 20000g

        # Translate
        raw_phrase = "2 கிலோ துவரம் பருப்பு வித்தாச்சு"
        trans = mock_or_rule_translate(raw_phrase, "ta")
        assert "Sold" in trans["english_text"]

        # Parse & Match
        parsed = parse_english_kirana_text(trans["english_text"], original_raw=raw_phrase)
        assert parsed.intent == "LOOSE_STOCK_SOLD"
        matched = match_product_for_line(db, parsed.lines[0])
        assert matched.confidence == "green"
        assert matched.matched_product_name == "Toor Dal"

        # Stock before confirm is unchanged
        db.refresh(toor)
        assert toor.loose_stock_base == initial_stock

        # Confirm (OK)
        req = VoiceConfirmRequest(
            voice_input_id=1,
            intent="LOOSE_STOCK_SOLD",
            lines=[
                ConfirmLineInput(
                    intent="LOOSE_STOCK_SOLD",
                    raw_text=raw_phrase,
                    item_name="Toor Dal",
                    quantity=Decimal("2"),
                    unit="kg",
                    matched_product_id=toor.id,
                )
            ],
            idempotency_key="test_idem_1",
        )
        res = execute_voice_confirmation(db, req, current_user_id=1)
        assert "18 kg left" in res.message or "Done" in res.message
        db.refresh(toor)
        assert toor.loose_stock_base == Decimal("18000.000")  # 20 - 2 = 18kg

        # Undo restores it
        undo_res = execute_voice_undo(db, voice_input_id=1, user_id=1)
        assert undo_res["success"] is True
        db.refresh(toor)
        assert toor.loose_stock_base == initial_stock
    finally:
        db.close()


def test_acceptance_2_and_3_tamil_murugan_bill_math_and_profit_protector():
    """
    2. Tamil Murugan sentence shows English text and SAVE card; after Save, stock updates and Profit Protector alert appears.
    3. Wrong total produces no question, only a 'check bill' tag, and unit cost = total / quantity.
    """
    db = SessionLocal()
    try:
        raw_phrase = "முருகன் டிரேடர்ஸ்ல இருந்து 50 கிலோ பொன்னி அரிசி, கிலோ 52 ரூபா, மொத்தம் 2600 வந்துச்சு"
        trans = mock_or_rule_translate(raw_phrase, "ta")
        assert "Murugan Traders" in trans["english_text"]
        assert "Ponni rice" in trans["english_text"]

        parsed = parse_english_kirana_text(trans["english_text"], original_raw=raw_phrase)
        assert parsed.intent == "BILL_IN"
        assert parsed.vendor_name == "Murugan Traders"

        # Intentional total mismatch: 50 * 50 = 2500, but line_total is 2600
        line = parsed.lines[0]
        line.unit_cost_inr = Decimal("50.00")
        line.line_total_inr = Decimal("2600.00")
        matched = match_product_for_line(db, line)
        assert matched.check_bill is True
        # unit cost recomputed as line_total / quantity = 2600 / 50 = 52.00
        assert matched.unit_cost_inr == Decimal("52.00")

        # Save and verify Profit Protector alert (Ponni Rice cost was 48, now 52)
        ponni = db.query(Product).filter(Product.name == "Ponni Rice").first()
        req = VoiceConfirmRequest(
            voice_input_id=2,
            intent="BILL_IN",
            vendor_name="Murugan Traders",
            bill_total_inr=Decimal("2600.00"),
            lines=[
                ConfirmLineInput(
                    intent="BILL_IN",
                    raw_text=raw_phrase,
                    item_name="Ponni Rice",
                    quantity=Decimal("50"),
                    unit="kg",
                    unit_cost_inr=Decimal("52.00"),
                    line_total_inr=Decimal("2600.00"),
                    matched_product_id=ponni.id,
                )
            ],
            idempotency_key="test_idem_2",
        )
        res = execute_voice_confirmation(db, req, current_user_id=1)
        assert res.created_alerts_count > 0

        alert = db.query(PriceAlert).filter(PriceAlert.product_id == ponni.id, PriceAlert.status == "PENDING").first()
        assert alert is not None
        assert alert.old_cost == Decimal("48.00")
        assert alert.new_cost == Decimal("52.00")
    finally:
        db.close()


def test_acceptance_7_idempotency_double_tap():
    """7. Double tap on OK or Save changes stock only once."""
    db = SessionLocal()
    try:
        salt = db.query(Product).filter(Product.name == "Tata Salt").first()
        init_packed = salt.packed_stock

        req = VoiceConfirmRequest(
            voice_input_id=3,
            intent="BILL_IN",
            lines=[
                ConfirmLineInput(
                    intent="BILL_IN",
                    raw_text="Tata Salt 10 pcs",
                    item_name="Tata Salt",
                    quantity=Decimal("10"),
                    unit="pcs",
                    matched_product_id=salt.id,
                )
            ],
            idempotency_key="double_tap_key_123",
        )

        res1 = execute_voice_confirmation(db, req, current_user_id=1)
        db.refresh(salt)
        assert salt.packed_stock == init_packed + Decimal("10.000")

        # Second tap with exact same idempotency_key
        res2 = execute_voice_confirmation(db, req, current_user_id=1)
        db.refresh(salt)
        # Must still be init + 10, not init + 20!
        assert salt.packed_stock == init_packed + Decimal("10.000")
        assert res1.message == res2.message
    finally:
        db.close()
