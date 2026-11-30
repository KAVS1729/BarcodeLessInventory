import json
import os
import re
from typing import Dict, List, Tuple
import httpx
from app.config import settings

GROQ_API_URL = "https://api.groq.com/openai/v1/chat/completions"

GROQ_KIRANA_SYSTEM_PROMPT = """You are an Indian Kirana Store Voice AI translator and parser.
Your task is to take transcribed regional speech (Tamil, Hindi, Tanglish, Hinglish, or English) from store staff or shop owner and convert it dynamically into standardized English Kirana inventory text with detected language.

Output format MUST be strictly a JSON object with:
{
  "detected_language": "ta" | "hi" | "tanglish" | "hinglish" | "en",
  "english_text": "<Standard English Kirana format>",
  "number_words_converted": [{"original": "...", "converted": "..."}],
  "uncertain_terms": []
}

Standard sentence formats for english_text:
- If sold: "Sold <qty> <unit> <Item Name>" (e.g. "Sold 2 kg Toor dal (துவரம் பருப்பு)")
- If bill in: "Received from <Supplier>: <qty> <unit> <Item Name> at <unit_cost> per <unit>, total <total>" (e.g. "Received from Murugan Traders: 50 kg Ponni rice (பொன்னி அரிசி) at 52 per kg, total 2600")
- If loose add: "Add <qty> <unit> <Item Name> to loose stock" (e.g. "Add 25 kg Ponni rice (பொன்னி அரிசி) to loose stock")
- If supplier arrived: "<Supplier> arrived, what do we need?" (e.g. "Murugan Traders arrived, what do we need?")
- If order draft: "Order <qty> <unit> <Item Name>" (e.g. "Order 50 kg rice and 20 kg sugar")

Always translate vernacular number words into digits (e.g. rendu->2, do->2, पचास->50, bees->20).
Return ONLY the JSON object without any other commentary.
"""


def call_groq_llm_translate(text: str, pref_lang: str = None) -> dict:
    api_key = settings.GROQ_API_KEY or settings.LLM_API_KEY or os.getenv("GROQ_API_KEY")
    if not api_key:
        return None

    model = settings.LLM_MODEL or "llama-3.1-8b-instant"
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": GROQ_KIRANA_SYSTEM_PROMPT},
            {"role": "user", "content": f"Preferred language: {pref_lang or 'auto'}\nInput voice text: {text}"}
        ],
        "response_format": {"type": "json_object"},
        "temperature": 0.1,
        "max_tokens": 250,
    }
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    try:
        with httpx.Client(timeout=8.0) as client:
            resp = client.post(GROQ_API_URL, json=payload, headers=headers)
            if resp.status_code == 200:
                data = resp.json()
                content = data["choices"][0]["message"]["content"]
                parsed = json.loads(content)
                if "english_text" in parsed and "detected_language" in parsed:
                    return {
                        "detected_language": parsed.get("detected_language", "en"),
                        "english_text": parsed.get("english_text", text),
                        "number_words_converted": parsed.get("number_words_converted", []),
                        "uncertain_terms": parsed.get("uncertain_terms", []),
                    }
    except Exception:
        pass
    return None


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
    "கிலோ": "kg", "kilo": "kg", "kgs": "kg", "किलோ": "kg", "किलो": "kg",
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

SUPPLIER_ALIASES = {
    "முருகன் டிரேடர்ஸ்": "Murugan Traders",
    "முருகன்": "Murugan Traders",
    "murugan traders": "Murugan Traders",
    "murugan": "Murugan Traders",
    "लक्ष्मी होलसेल": "Lakshmi Wholesale",
    "लक्ष्मी": "Lakshmi Wholesale",
    "lakshmi wholesale": "Lakshmi Wholesale",
    "lakshmi": "Lakshmi Wholesale",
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


def dynamic_translate_kirana_speech(text: str, pref_lang: str = None) -> dict:
    cleaned = text.strip()
    if not cleaned:
        return {
            "detected_language": "en",
            "english_text": "",
            "number_words_converted": [],
            "uncertain_terms": [],
        }

    # 1. Try Groq Cloud LLM for live dynamic inference
    if settings.LLM_PROVIDER == "groq" or settings.GROQ_API_KEY:
        groq_res = call_groq_llm_translate(cleaned, pref_lang)
        if groq_res:
            return groq_res

    # 2. Dynamic rule-based parser on the actual input text
    lang = detect_language(cleaned)
    converted_numbers = []
    working_text = cleaned

    for word, digit in NUMBER_WORDS.items():
        if word in working_text:
            working_text = re.sub(r"\b" + re.escape(word) + r"\b", digit, working_text)
            converted_numbers.append({"original": word, "converted": digit})

    for unit_raw, unit_norm in UNIT_MAPPINGS.items():
        working_text = re.sub(r"\b" + re.escape(unit_raw) + r"\b", unit_norm, working_text, flags=re.IGNORECASE)

    for term, norm in PRODUCT_TERMS.items():
        if term in working_text:
            working_text = working_text.replace(term, norm)

    # Dynamic Intent Extraction
    lower = working_text.lower()
    uncertain_terms = []

    # A. Check Supplier Arrival Query
    if any(w in lower for w in ["arrived", "what do we need", "enna venum", "kya chahiye"]):
        vendor_match = re.search(r"^(.*?)\s+(?:arrived|vandhachu|aaya)", working_text, re.IGNORECASE)
        vendor = vendor_match.group(1).strip() if vendor_match else "Murugan Traders"
        vendor_norm = SUPPLIER_ALIASES.get(vendor.lower(), vendor)
        return {
            "detected_language": lang,
            "english_text": f"{vendor_norm} arrived, what do we need?",
            "number_words_converted": converted_numbers,
            "uncertain_terms": [],
        }

    # B. Check Bill Received
    is_bill = any(w in lower for w in ["வந்துச்சு", "வந்தாச்சு", "aaya", "bill", "received", "இருந்து", "से", "மொத்தம்", "कुल", "total"])
    if is_bill and any(sep in working_text for sep in ["இருந்து", "से", "from", "at", "@", "மொத்தம்", "कुल"]):
        vendor_match = re.search(r"^(.*?)(?:ல இருந்து|ல் இருந்து|\s+இருந்து|\s+से|\s+from)", working_text, re.IGNORECASE)
        vendor = "Murugan Traders"
        if vendor_match:
            v_raw = vendor_match.group(1).strip()
            vendor = SUPPLIER_ALIASES.get(v_raw, SUPPLIER_ALIASES.get(v_raw.lower(), v_raw))

        # Extract quantity and unit
        qty_match = re.search(r"(\d+(?:\.\d+)?)\s*(kg|g|l|ml|pcs)?\s+([^,]+?)(?:,|\s+at|\s+@|\s+கிலோ|\s+ரூபா|\s+रुपये|\s+per)", working_text, re.IGNORECASE)
        rate_match = re.search(r"(?:கிலோ|kilo|kg|@|rs\.?|ரூபா|रुपये)?\s*(\d+(?:\.\d+)?)\s*(?:ரூபா|रुपये|rs|per)", working_text, re.IGNORECASE)
        total_match = re.search(r"(?:மொத்தம்|कुल|total|வந்துச்சு|வந்தாச்சு|ஆயா|aaya)\s*(\d+)", working_text, re.IGNORECASE)

        if qty_match and rate_match and total_match:
            qty_val = qty_match.group(1)
            unit_val = qty_match.group(2) or "kg"
            prod_val = qty_match.group(3).strip()
            rate_val = rate_match.group(1)
            tot_val = total_match.group(1)
            return {
                "detected_language": lang,
                "english_text": f"Received from {vendor}: {qty_val} {unit_val} {prod_val} at {rate_val} per {unit_val}, total {tot_val}",
                "number_words_converted": converted_numbers,
                "uncertain_terms": [],
            }

    # C. Check Sold / Stock Out / Remove
    is_stock_out = ("wholesale" not in lower) and not any(s in lower for s in ["traders", "invoice", "bill"]) and (
        bool(re.search(r"\b(sold|bika|becha|vithachu|sale\s*aachu|remove|stock\s*out|stockout|reduce|deduct|minus|kam\s*karo|hatao|nikalo|take\s*out)\b|(?<!whole)\bsale\b", lower))
        or any(w in lower for w in ["வித்தாச்சு", "நீக்கு", "குறை"])
    )
    if is_stock_out:
        clean_sold = re.sub(r"(?:வித்தாச்சு|நீக்கு|குறை|sold|bika|becha|sale\s*aachu|remove|stock\s*out|stockout|reduce|deduct|minus|kam\s*karo|hatao|nikalo|take\s*out)", "", working_text, flags=re.IGNORECASE).strip()
        return {
            "detected_language": lang,
            "english_text": f"Remove {clean_sold} from stock".strip() if any(w in lower for w in ["remove", "stock out", "reduce", "deduct", "நீக்கு", "குறை"]) else f"Sold {clean_sold}".strip(),
            "number_words_converted": converted_numbers,
            "uncertain_terms": [],
        }

    # D. Check Add to loose
    is_add = any(w in lower for w in ["add", "சேர்", "சேர்த்தாச்சு", "daalo", "loose stock"])
    if is_add:
        clean_add = re.sub(r"(?:add|சேர்|சேர்த்தாச்சு|daalo|to\s*loose\s*stock|loose\s*stock)", "", working_text, flags=re.IGNORECASE).strip()
        return {
            "detected_language": lang,
            "english_text": f"Add {clean_add} to loose stock".strip(),
            "number_words_converted": converted_numbers,
            "uncertain_terms": [],
        }

    # Default fallback
    return {
        "detected_language": lang,
        "english_text": working_text,
        "number_words_converted": converted_numbers,
        "uncertain_terms": uncertain_terms,
    }


# Backwards compatibility alias
mock_or_rule_translate = dynamic_translate_kirana_speech
