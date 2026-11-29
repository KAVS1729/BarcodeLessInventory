from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
from sqlalchemy.orm import Session

from app.models import (
    Alias,
    CategoryMargin,
    Product,
    Supplier,
    SupplierProduct,
    User,
)
from app.security import hash_password

SAMPLE_INVOICES_DIR = Path(__file__).resolve().parent.parent / "sample_invoices"

DEMO_SENTENCES = [
    {
        "id": "tamil_murugan_bill",
        "label": "Tamil Bill (Murugan)",
        "language": "ta",
        "text": "முருகன் டிரேடர்ஸ்ல இருந்து 50 கிலோ பொன்னி அரிசி, கிலோ 52 ரூபா, மொத்தம் 2600 வந்துச்சு",
    },
    {
        "id": "tamil_loose_sold",
        "label": "Tamil Loose Sold",
        "language": "ta",
        "text": "2 கிலோ துவரம் பருப்பு வித்தாச்சு",
    },
    {
        "id": "hindi_sugar_bill",
        "label": "Hindi Bill (50 kg Sugar)",
        "language": "hi",
        "text": "लक्ष्मी होलसेल से पचास किलो चीनी 42 रुपये किलो, कुल 2100 आया",
    },
    {
        "id": "tanglish_supplier_query",
        "label": "Tanglish Supplier Query",
        "language": "tanglish",
        "text": "Murugan Traders arrived, what do we need?",
    },
    {
        "id": "hinglish_loose_add",
        "label": "Hinglish Loose Add",
        "language": "hinglish",
        "text": "Add 25 kg Ponni rice to loose stock",
    },
]


def _generate_sample_invoice_images():
    SAMPLE_INVOICES_DIR.mkdir(parents=True, exist_ok=True)
    invoices = [
        (
            "invoice_murugan_1.png",
            [
                "MURUGAN TRADERS - WHOLESALE KIRANA",
                "GSTIN: 33AABCM1234F1Z5  Date: 29-11-2026",
                "------------------------------------------",
                "1. Ponni Rice 50 kg @ Rs 52.00 = Rs 2600",
                "2. Toor Dal 20 kg @ Rs 135.00 = Rs 2700",
                "3. Sunflower Oil 1L 10 pcs @ Rs 132 = Rs 1320",
                "------------------------------------------",
                "TOTAL: Rs 6620.00",
            ],
        ),
        (
            "invoice_lakshmi_2.png",
            [
                "LAKSHMI WHOLESALE DISTRIBUTORS",
                "Bill No: LW-408  Date: 29-11-2026",
                "------------------------------------------",
                "1. Crystal Sugar 50 kg @ Rs 42.00 = Rs 2100",
                "2. Tata Salt 1kg 30 pcs @ Rs 22.00 = Rs 660",
                "3. Parle-G Biscuit 40 pcs @ Rs 8.50 = Rs 340",
                "------------------------------------------",
                "TOTAL: Rs 3100.00",
            ],
        ),
    ]
    font = ImageFont.load_default()
    for filename, lines in invoices:
        out_path = SAMPLE_INVOICES_DIR / filename
        if out_path.exists():
            continue
        img = Image.new("RGB", (640, 320), color=(255, 255, 255))
        draw = ImageDraw.Draw(img)
        y = 20
        for idx, line in enumerate(lines):
            draw.text((24, y), line, fill=(15, 15, 15), font=font)
            y += 28 if idx < 2 else 26
        img.save(out_path)


def seed_database(db: Session) -> dict:
    _generate_sample_invoice_images()

    if db.query(User).count() > 0 and db.query(Product).count() >= 40:
        return {"seeded": False, "message": "Already seeded"}

    # 1. Users (Owner & Staff)
    if db.query(User).count() == 0:
        owner = User(
            email="owner@voicestock.in",
            name="Ramesh (Owner)",
            role="owner",
            password_hash=hash_password("owner123"),
            preferred_language=None,
        )
        staff = User(
            email="staff@voicestock.in",
            name="Karthik (Staff)",
            role="staff",
            password_hash=hash_password("staff123"),
            preferred_language=None,
        )
        db.add_all([owner, staff])
        db.flush()

    # 2. Category Margins
    margins = [
        ("Grains & Rice", Decimal("18.00")),
        ("Pulses & Dal", Decimal("20.00")),
        ("Oils & Ghee", Decimal("14.00")),
        ("Spices & Masala", Decimal("25.00")),
        ("Snacks & Biscuits", Decimal("22.00")),
        ("Beverages", Decimal("18.00")),
        ("Personal Care", Decimal("24.00")),
        ("Dairy & Staples", Decimal("15.00")),
    ]
    for cat, pct in margins:
        if not db.query(CategoryMargin).filter(CategoryMargin.category == cat).first():
            db.add(CategoryMargin(category=cat, target_margin_pct=pct))

    # 3. Suppliers (3 suppliers including Murugan Traders)
    suppliers_data = [
        ("Murugan Traders", "+91-98401-11223", "Rice, Dal, Oils wholesale - Chennai"),
        ("Lakshmi Wholesale", "+91-98402-33445", "Sugar, Salt, Biscuits, Beverages"),
        ("Annapoorna Agencies", "+91-98403-55667", "Spices, Soap, Dairy & FMCG"),
    ]
    suppliers_map = {}
    for s_name, phone, notes in suppliers_data:
        sup = db.query(Supplier).filter(Supplier.name == s_name).first()
        if not sup:
            sup = Supplier(name=s_name, phone=phone, notes=notes)
            db.add(sup)
            db.flush()
        suppliers_map[s_name] = sup

    # 4. 40 Products (10 loose, 30 packed), with some low stock items
    # tuple: (name, brand, variant, category, is_loose, base_unit, display_unit, pack_size, packed_stock, loose_base, reorder, target, cost, sell, supplier_name, [aliases (raw, lang)])
    catalog = [
        # --- 10 LOOSE ITEMS ---
        ("Ponni Rice", "Store Loose", "Boiled", "Grains & Rice", True, "g", "kg", "25", "2", "45000", "25", "100", "48.00", "58.00", "Murugan Traders",
         [("பொன்னி அரிசி", "ta"), ("ponni arisi", "tanglish"), ("पोन्नी चावल", "hi")]),
        ("Toor Dal", "Store Loose", "Polished", "Pulses & Dal", True, "g", "kg", "25", "1", "20000", "15", "50", "128.00", "152.00", "Murugan Traders",
         [("துவரம் பருப்பு", "ta"), ("thuvaram paruppu", "tanglish"), ("अरहर दाल", "hi"), ("toovar dal", "hinglish")]),
        ("Urad Dal", "Store Loose", "Whole", "Pulses & Dal", True, "g", "kg", "25", "0", "4000", "10", "30", "118.00", "142.00", "Murugan Traders",
         [("உளுத்தம் பருப்பு", "ta"), ("ulutham paruppu", "tanglish"), ("उड़द दाल", "hi")]),
        ("Moong Dal", "Store Loose", "Yellow", "Pulses & Dal", True, "g", "kg", "25", "1", "12000", "10", "30", "108.00", "130.00", "Murugan Traders",
         [("பாசிப்பருப்பு", "ta"), ("paasi paruppu", "tanglish"), ("मूंग दाल", "hi")]),
        ("Crystal Sugar", "Store Loose", "White", "Dairy & Staples", True, "g", "kg", "50", "0", "8000", "20", "75", "40.00", "46.00", "Lakshmi Wholesale",
         [("சர்க்கரை", "ta"), ("sarkkarai", "tanglish"), ("चीनी", "hi"), ("cheeni", "hinglish")]),
        ("Wheat Atta", "Store Loose", "Chakki", "Grains & Rice", True, "g", "kg", "25", "1", "18000", "15", "50", "38.00", "46.00", "Lakshmi Wholesale",
         [("கோதுமை மாவு", "ta"), ("godhumai maavu", "tanglish"), ("गेहूं आटा", "hi")]),
        ("Idli Rice", "Store Loose", "Short Grain", "Grains & Rice", True, "g", "kg", "25", "0", "6000", "20", "60", "44.00", "52.00", "Murugan Traders",
         [("இட்லி அரிசி", "ta"), ("idli arisi", "tanglish"), ("इडली चावल", "hi")]),
        ("Chana Dal", "Store Loose", "Split", "Pulses & Dal", True, "g", "kg", "25", "1", "14000", "8", "25", "82.00", "98.00", "Murugan Traders",
         [("கடலை பருப்பு", "ta"), ("kadalai paruppu", "tanglish"), ("चना दाल", "hi")]),
        ("Loose Groundnut Oil", "Store Loose", "Cold Pressed", "Oils & Ghee", True, "ml", "L", "15", "0", "3500", "10", "30", "165.00", "190.00", "Murugan Traders",
         [("கடலை எண்ணெய்", "ta"), ("kadalai ennai", "tanglish"), ("मूंगफली तेल", "hi")]),
        ("Tamarind", "Store Loose", "Seedless", "Spices & Masala", True, "g", "kg", "10", "0", "2500", "5", "15", "140.00", "175.00", "Annapoorna Agencies",
         [("புளி", "ta"), ("puli", "tanglish"), ("इमली", "hi")]),

        # --- 30 PACKED ITEMS ---
        ("Gold Winner Sunflower Oil", "Gold Winner", "1 L Pouch", "Oils & Ghee", False, "pcs", "pcs", "10", "6", "0", "10", "40", "126.00", "145.00", "Murugan Traders",
         [("சூரியகாந்தி எண்ணெய்", "ta"), ("sunflower oil 1L", "en"), ("सूरजमुखी तेल", "hi")]),
        ("Idhayam Gingelly Oil", "Idhayam", "500 ml", "Oils & Ghee", False, "pcs", "pcs", "12", "4", "0", "8", "24", "172.00", "198.00", "Murugan Traders",
         [("நல்லெண்ணெய்", "ta"), ("nallennai", "tanglish"), ("तिल का तेल", "hi")]),
        ("Tata Salt", "Tata", "1 kg Pack", "Dairy & Staples", False, "pcs", "pcs", "25", "18", "0", "15", "50", "21.00", "28.00", "Lakshmi Wholesale",
         [("டாடா உப்பு", "ta"), ("uppu", "tanglish"), ("टाटा नमक", "hi")]),
        ("Aashirvaad Atta", "Aashirvaad", "5 kg Pack", "Grains & Rice", False, "pcs", "pcs", "6", "3", "0", "5", "18", "235.00", "275.00", "Lakshmi Wholesale",
         [("ஆசீர்வாத் ஆட்டா 5 கிலோ", "ta"), ("आशीर्वाद आटा 5 किलो", "hi")]),
        ("India Gate Basmati Rice", "India Gate", "1 kg Pack", "Grains & Rice", False, "pcs", "pcs", "10", "8", "0", "6", "20", "105.00", "128.00", "Murugan Traders",
         [("பாஸ்மதி அரிசி", "ta"), ("बासमती चावल", "hi")]),
        ("Parle-G Gold Biscuit", "Parle", "100 g Pack", "Snacks & Biscuits", False, "pcs", "pcs", "24", "12", "0", "20", "72", "8.20", "10.00", "Lakshmi Wholesale",
         [("பார்லே ஜி பிஸ்கட்", "ta"), ("पारले जी बिस्कुट", "hi")]),
        ("Britannia Good Day", "Britannia", "75 g Pack", "Snacks & Biscuits", False, "pcs", "pcs", "24", "16", "0", "15", "48", "16.50", "20.00", "Lakshmi Wholesale",
         [("குட் டே பிஸ்கட்", "ta"), ("गुड डे बिस्कुट", "hi")]),
        ("Maggi 2-Minute Noodles", "Maggi", "70 g Pack", "Snacks & Biscuits", False, "pcs", "pcs", "24", "5", "0", "15", "60", "11.50", "14.00", "Lakshmi Wholesale",
         [("மேகி நூடுல்ஸ்", "ta"), ("मैगी", "hi")]),
        ("Bru Instant Coffee", "Bru", "50 g Pack", "Beverages", False, "pcs", "pcs", "12", "9", "0", "6", "24", "88.00", "105.00", "Annapoorna Agencies",
         [("ப்ரூ காபி", "ta"), ("ब्रू कॉफी", "hi")]),
        ("3 Roses Tea", "Brooke Bond", "250 g Pack", "Beverages", False, "pcs", "pcs", "10", "4", "0", "6", "20", "145.00", "175.00", "Annapoorna Agencies",
         [("த்ரீ ரோசஸ் டீ", "ta"), ("தேயிலை தூள்", "ta"), ("चाय पत्ती", "hi")]),
        ("Horlicks Classic Malt", "Horlicks", "500 g Jar", "Beverages", False, "pcs", "pcs", "6", "5", "0", "4", "12", "230.00", "268.00", "Annapoorna Agencies",
         [("ஹார்லिक्स", "ta"), ("हॉर्लिक्स", "hi")]),
        ("Boost Energy Drink", "Boost", "500 g Jar", "Beverages", False, "pcs", "pcs", "6", "3", "0", "4", "12", "225.00", "260.00", "Annapoorna Agencies",
         [("பூஸ்ட்", "ta"), ("बूस्ट", "hi")]),
        ("Aachi Chilli Powder", "Aachi", "200 g Pack", "Spices & Masala", False, "pcs", "pcs", "12", "10", "0", "8", "24", "62.00", "78.00", "Annapoorna Agencies",
         [("ஆச்சி மிளகாய் தூள்", "ta"), ("milagai thool", "tanglish"), ("लाल मिर्च पाउडर", "hi")]),
        ("Aachi Turmeric Powder", "Aachi", "200 g Pack", "Spices & Masala", False, "pcs", "pcs", "12", "14", "0", "8", "24", "42.00", "54.00", "Annapoorna Agencies",
         [("மஞ்சள் தூள்", "ta"), ("manjal thool", "tanglish"), ("हल्दी पाउडर", "hi")]),
        ("Aachi Sambar Powder", "Aachi", "200 g Pack", "Spices & Masala", False, "pcs", "pcs", "12", "2", "0", "8", "24", "68.00", "86.00", "Annapoorna Agencies",
         [("சாம்பார் பொடி", "ta"), ("sambar podi", "tanglish"), ("सांभर मसाला", "hi")]),
        ("Sakthi Garam Masala", "Sakthi", "100 g Pack", "Spices & Masala", False, "pcs", "pcs", "12", "8", "0", "6", "20", "48.00", "60.00", "Annapoorna Agencies",
         [("கரம் மசாலா", "ta"), ("गरम मसाला", "hi")]),
        ("Everest Cumin Seeds", "Everest", "100 g Pack", "Spices & Masala", False, "pcs", "pcs", "10", "7", "0", "5", "15", "54.00", "68.00", "Annapoorna Agencies",
         [("சீரகம்", "ta"), ("jeeragam", "tanglish"), ("जीरा", "hi")]),
        ("Mustard Seeds Pack", "Store Pack", "200 g Pack", "Spices & Masala", False, "pcs", "pcs", "10", "9", "0", "5", "15", "32.00", "42.00", "Annapoorna Agencies",
         [("கடுகு", "ta"), ("kadugu", "tanglish"), ("सरसों", "hi")]),
        ("Hamam Soap", "Hamam", "100 g Bar", "Personal Care", False, "pcs", "pcs", "24", "18", "0", "12", "48", "28.00", "35.00", "Annapoorna Agencies",
         [("ஹமாம் சோப்", "ta"), ("हमाम साबुन", "hi")]),
        ("Lifebuoy Total Soap", "Lifebuoy", "125 g Bar", "Personal Care", False, "pcs", "pcs", "24", "6", "0", "12", "48", "29.00", "36.00", "Annapoorna Agencies",
         [("லைஃப்பாய் சோப்", "ta"), ("लाइफबॉय साबुन", "hi")]),
        ("Colgate Strong Teeth", "Colgate", "100 g Tube", "Personal Care", False, "pcs", "pcs", "12", "11", "0", "8", "24", "48.00", "60.00", "Annapoorna Agencies",
         [("கோல்கேட் பேஸ்ட்", "ta"), ("कोलगेट पेस्ट", "hi")]),
        ("Clinic Plus Shampoo", "Clinic Plus", "175 ml Bottle", "Personal Care", False, "pcs", "pcs", "12", "7", "0", "6", "18", "82.00", "99.00", "Annapoorna Agencies",
         [("கிளினிக் பிளஸ் ஷாம்பு", "ta"), ("शैंपू", "hi")]),
        ("Parachute Coconut Oil", "Parachute", "200 ml Bottle", "Personal Care", False, "pcs", "pcs", "12", "3", "0", "8", "24", "78.00", "95.00", "Murugan Traders",
         [("பாராசூட் தேங்காய் எண்ணெய்", "ta"), ("thengai ennai", "tanglish"), ("नारियल तेल", "hi")]),
        ("Surf Excel Easy Wash", "Surf Excel", "1 kg Pack", "Personal Care", False, "pcs", "pcs", "10", "5", "0", "6", "20", "115.00", "140.00", "Lakshmi Wholesale",
         [("சர்ஃப் எக்ஸெல்", "ta"), ("सर्फ एक्सेल", "hi")]),
        ("Vim Dishwash Bar", "Vim", "200 g Bar", "Personal Care", False, "pcs", "pcs", "24", "14", "0", "10", "36", "16.00", "20.00", "Lakshmi Wholesale",
         [("விம் சோப்", "ta"), ("विम बार", "hi")]),
        ("Aavin Milk", "Aavin", "500 ml Pouch", "Dairy & Staples", False, "pcs", "pcs", "20", "12", "0", "15", "40", "22.00", "25.00", "Lakshmi Wholesale",
         [("ஆவின் பால்", "ta"), ("paal", "tanglish"), ("दूध", "hi")]),
        ("Amul Butter", "Amul", "100 g Pack", "Dairy & Staples", False, "pcs", "pcs", "10", "6", "0", "5", "15", "48.00", "56.00", "Lakshmi Wholesale",
         [("அமுல் வெண்ணெய்", "ta"), ("अमूल मक्खन", "hi")]),
        ("Britannia Milk Bread", "Britannia", "400 g Loaf", "Dairy & Staples", False, "pcs", "pcs", "10", "4", "0", "6", "15", "36.00", "45.00", "Lakshmi Wholesale",
         [("பிரெட்", "ta"), ("ब्रेड", "hi")]),
        ("Lays Classic Salted", "Lays", "50 g Pack", "Snacks & Biscuits", False, "pcs", "pcs", "20", "15", "0", "10", "40", "16.00", "20.00", "Lakshmi Wholesale",
         [("லேஸ் சிப்ஸ்", "ta"), ("चिप्स", "hi")]),
        ("Maaza Mango Drink", "Maaza", "600 ml Bottle", "Beverages", False, "pcs", "pcs", "12", "2", "0", "8", "24", "32.00", "40.00", "Lakshmi Wholesale",
         [("மாசா ஜூஸ்", "ta"), ("माज़ा", "hi")]),
    ]

    now = datetime.now(timezone.utc)
    for item in catalog:
        (
            name, brand, variant, category, is_loose, base_unit, display_unit,
            pack_size, packed_stock, loose_base, reorder, target,
            cost, sell, sup_name, alias_list
        ) = item
        prod = db.query(Product).filter(Product.name == name).first()
        if not prod:
            prod = Product(
                name=name,
                brand=brand,
                size_or_variant=variant,
                category=category,
                is_loose=is_loose,
                base_unit=base_unit,
                display_unit=display_unit,
                pack_size=Decimal(pack_size),
                packed_stock=Decimal(packed_stock),
                loose_stock_base=Decimal(loose_base),
                reorder_level=Decimal(reorder),
                target_stock=Decimal(target),
                cost_price=Decimal(cost),
                selling_price=Decimal(sell),
                target_margin_pct=Decimal("18.00"),
            )
            db.add(prod)
            db.flush()

            sup = suppliers_map[sup_name]
            db.add(SupplierProduct(
                supplier_id=sup.id,
                product_id=prod.id,
                last_cost=Decimal(cost),
                prev_cost=Decimal(cost),
                last_bill_date=now - timedelta(days=5),
                pack_size=Decimal(pack_size),
            ))

            # Add English product name + all regional aliases
            db.add(Alias(
                raw_text=name,
                normalized_text=name.lower().strip(),
                language="en",
                product_id=prod.id,
                supplier_id=None,
            ))
            for raw_alias, lang in alias_list:
                db.add(Alias(
                    raw_text=raw_alias,
                    normalized_text=raw_alias.lower().strip(),
                    language=lang,
                    product_id=prod.id,
                    supplier_id=None,
                ))

    db.commit()
    return {"seeded": True, "products": db.query(Product).count(), "suppliers": db.query(Supplier).count()}
