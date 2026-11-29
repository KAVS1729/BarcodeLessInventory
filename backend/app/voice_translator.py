import re
from typing import Dict, List, Tuple

# Number words mapping across Tamil, Hindi, Tanglish, Hinglish, and English
NUMBER_WORDS: Dict[str, str] = {
    # Tamil words & transliterated
    "ஒன்னு": "1", "ஒன்று": "1", "onnu": "1", "ondru": "1",
    "ரெண்டு": "2", "இரண்டு": "2", "rendu": "2", "irandu": "2",
    "மூணு": "3", "மூன்று": "3", "moonu": "3", "moondru": "3",
    "நாலு": "4", "நான்கு": "4", "naalu": "4", "naangu": "4",
    "அஞ்சு": "5", "ஐந்து": "5", "anju": "5", "aindhu": "5",
    "ஆறு": "6", "aaru": "6",
    "ஏழு": "7", "ezhu": "7",
    "எட்டு": "8", "ettu": "8",
    "ஒன்பது": "9", "onbadhu": "9",
    "பத்து": "10", "pathu": "10",
    "இருபது": "20", "irubadhu": "20", "irupadhu": "20",
    "இருபத்தைந்து": "25", "irubaththi anju": "25",
    "முப்பது": "30", "muppadhu": "30",
    "நாற்பது": "40", "naarpadhu": "40",
    "ஐம்பது": "50", "aimbadhu": "50", "aimbathu": "50",
    "நூறு": "100", "nooru": "100",
    "ரெண்டாயிரத்து அறுநூறு": "2600",
    
    # Hindi / Hinglish words
    "एक": "1", "ek": "1",
    "दो": "2", "do": "2",
    "तीन": "3", "teen": "3",
    "चार": "4", "chaar": "4",
    "पांच": "5", "paanch": "5",
    "छह": "6", "chhah": "6",
    "सात": "7", "saat": "7",
    "आठ": "8", "aath": "8",
    "नौ": "9", "nau": "9",
    "दस": "10", "das": "10",
    "बीस": "20", "bees": "20",
    "पच्चीस": "25", "pachees": "25", "pachis": "25",
    "तीस": "30", "tees": "30",
    "चालीस": "40", "chalis": "40",
    "पचास": "50", "pachaas": "50", "pachas": "50",
    "सौ": "100", "sau": "100",
    "इक्कीस सौ": "2100", "ikkis sau": "2100",
}

# Unit normalizations
UNIT_MAPPINGS: Dict[str, str] = {
    "கிலோ": "kg", "kilo": "kg", "kgs": "kg", "किलो": "kg",
    "கிராம்": "g", "gram": "g", "grams": "g", "gm": "g", "gms": "g", "ग्राम": "g",
    "லிட்டர்": "L", "litre": "L", "litres": "L", "ltr": "L", "लीटर": "L",
    "மில்லி": "ml", "milli": "ml", "मिली": "ml",
    "பாக்கெட்": "pcs", "packet": "pcs", "packets": "pcs", "பேக்": "pcs", "pack": "pcs",
    "டப்பா": "pcs", "box": "pcs", "piece": "pcs", "pieces": "pcs", "pcs": "pcs",
}

# Product dictionary mapping regional terms to English with bracketed native phrase
PRODUCT_TERMS = {
    "பொன்னி அரிசி": "Ponni rice (பொன்னி அரிசி)",
    "ponni arisi": "Ponni rice (ponni arisi)",
    "पोन्नी चावल": "Ponni rice (पोन्नी चावल)",
    "துவரம் பருப்பு": "Toor dal (துவரம் பருப்பு)",
    "thuvaram paruppu": "Toor dal (thuvaram paruppu)",
    "अरहर दाल": "Toor dal (अरहर दाल)",
    "उड़द दाल": "Urad dal (उड़द दाल)",
    "உளுத்தம் பருப்பு": "Urad dal (உளுத்தம் பருப்பு)",
    "பாசிப்பருப்பு": "Moong dal (பாசிப்பருப்பு)",
    "மூங் दाल": "Moong dal (मूंग दाल)",
    "சர்க்கரை": "Crystal sugar (சர்க்கரை)",
    "चीनी": "Crystal sugar (चीनी)",
    "cheeni": "Crystal sugar (cheeni)",
    "கோதுமை மாவு": "Wheat Atta (கோதுமை மாவு)",
    "கடலை பருப்பு": "Chana dal (கடலை பருப்பு)",
    "சூரியகாந்தி எண்ணெய்": "Sunflower oil (சூரியகாந்தி எண்ணெய்)",
    "நல்லெண்ணெய்": "Gingelly oil (நல்லெண்ணெய்)",
    "டாடா உப்பு": "Tata Salt (டாடா உப்பு)",
    "நமக்": "Salt (नमक)",
    "நூடுல்ஸ்": "Noodles (நூடுல்ஸ்)",
    "மேகி": "Maggi (மேகி)",
    "டீ": "Tea (டீ)",
    "தேயிலை": "Tea (தேயிலை)",
    "காபி": "Coffee (காபி)",
    "சோப்": "Soap (சோப்)",
    "பால்": "Milk (பால்)",
}

# 5 Prepared Sentences Mock Translator lookup
PREPARED_MOCK_TRANSLATIONS = {
    # 1. Tamil Murugan Bill
    "முருகன் டிரேடர்ஸ்ல இருந்து 50 கிலோ பொன்னி அரிசி, கிலோ 52 ரூபா, மொத்தம் 2600 வந்துச்சு": {
        "detected_language": "ta",
        "english_text": "Received from Murugan Traders: 50 kg Ponni rice (பொன்னி அரிசி) at 52 per kg, total 2600",
        "number_words_converted": [{"original": "50", "converted": "50"}, {"original": "52", "converted": "52"}, {"original": "2600", "converted": "2600"}],
        "uncertain_terms": [],
    },
    # 2. Tamil Loose Sold
    "2 கிலோ துவரம் பருப்பு வித்தாச்சு": {
        "detected_language": "ta",
        "english_text": "Sold 2 kg Toor dal (துவரம் பருப்பு)",
        "number_words_converted": [{"original": "2", "converted": "2"}],
        "uncertain_terms": [],
    },
    # 3. Hindi Sugar Bill
    "लक्ष्मी होलसेल से पचास किलो चीनी 42 रुपये किलो, कुल 2100 आया": {
        "detected_language": "hi",
        "english_text": "Received from Lakshmi Wholesale: 50 kg Crystal sugar (चीनी) at 42 per kg, total 2100",
        "number_words_converted": [{"original": "पचास", "converted": "50"}, {"original": "42", "converted": "42"}, {"original": "2100", "converted": "2100"}],
        "uncertain_terms": [],
    },
    # 4. Tanglish Supplier Query
    "Murugan Traders arrived, what do we need?": {
        "detected_language": "tanglish",
        "english_text": "Murugan Traders arrived, what do we need?",
        "number_words_converted": [],
        "uncertain_terms": [],
    },
    # 5. Hinglish Loose Add
    "Add 25 kg Ponni rice to loose stock": {
        "detected_language": "hinglish",
        "english_text": "Add 25 kg Ponni rice (பொன்னி அரிசி) to loose stock",
        "number_words_converted": [{"original": "25", "converted": "25"}],
        "uncertain_terms": [],
    },
}


def detect_language(text: str) -> str:
    # Tamil Unicode block 0B80 - 0BFF
    if re.search(r"[\u0B80-\u0BFF]", text):
        return "ta"
    # Devanagari Unicode block 0900 - 097F
    if re.search(r"[\u0900-\u097F]", text):
        return "hi"
    lower = text.lower()
    if any(k in lower for k in ["arisi", "paruppu", "vithachu", "vandhuchu", "irundhu", "kadai"]):
        return "tanglish"
    if any(k in lower for k in ["bhejo", "aaya", "chahiye", "dukaan", "daal", "cheeni", "bhai"]):
        return "hinglish"
    return "en"


def mock_or_rule_translate(text: str, pref_lang: str = None) -> dict:
    cleaned = text.strip()
    if cleaned in PREPARED_MOCK_TRANSLATIONS:
        return dict(PREPARED_MOCK_TRANSLATIONS[cleaned])

    # Rule-based fallback translation for Indian kirana expressions
    lang = detect_language(cleaned)
    converted_numbers = []
    working_text = cleaned

    for word, digit in NUMBER_WORDS.items():
        if word in working_text:
            working_text = re.sub(r"\b" + re.escape(word) + r"\b", digit, working_text)
            converted_numbers.append({"original": word, "converted": digit})

    for unit_raw, unit_norm in UNIT_MAPPINGS.items():
        working_text = re.sub(r"\b" + re.escape(unit_raw) + r"\b", unit_norm, working_text, flags=re.IGNORECASE)

    # Convert products with native brackets
    for term, norm in PRODUCT_TERMS.items():
        if term in working_text:
            working_text = working_text.replace(term, norm)

    # Intent markers
    uncertain_terms = []
    lower = working_text.lower()
    is_sold = any(w in lower for w in ["வித்தாச்சு", "sold", "bika", "becha", "sale", "sale aachu"])
    is_add = any(w in lower for w in ["add", "சேர்", "சேர்த்தாச்சு", "daalo", "loose stock"])
    is_bill = any(w in lower for w in ["வந்தாச்சு", "வந்துச்சு", "aaya", "bill", "received", "total", "ரூபா", "விலை"])
    is_query = any(w in lower for w in ["arrived", "what do we need", "enna venum", "kya chahiye", "need"])

    english_text = working_text
    if is_sold and not working_text.lower().startswith("sold"):
        english_text = f"Sold {working_text}"
    elif is_add and not working_text.lower().startswith("add"):
        english_text = f"Add {working_text} to loose stock"

    return {
        "detected_language": lang,
        "english_text": english_text,
        "number_words_converted": converted_numbers,
        "uncertain_terms": uncertain_terms,
    }
