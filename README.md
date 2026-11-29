# VoiceStock - Voice-First Inventory Web App for Indian Kirana Stores
Built for **India Runs on Voice** (Scaler x Wispr Flow Hackathon).

## Architecture & Stack
- **Frontend**: React (Vite) + Tailwind CSS, mobile-first responsive with 56px+ touch targets.
- **Backend**: Python 3.11 + FastAPI + SQLAlchemy 2.0 (DECIMAL currency precision, no floats).
- **Database**: MySQL 8.0 via `docker-compose.yml` (and SQLite fallback for zero-dependency local runs).
- **AI / Voice Pipeline**:
  - `Wispr Flow` / Web Speech API (`ta-IN`, `hi-IN`, `en-IN`) capture.
  - Multi-language translation & unit normalization (`POST /voice/translate`).
  - Strict JSON intent parser (`BILL_IN`, `LOOSE_STOCK_ADD`, `LOOSE_STOCK_SOLD`, `SUPPLIER_QUERY`, `ORDER_DRAFT`).
  - Catalog matching with confidence tiers (Green, Yellow, Red) and Math validation.
  - Low-effort UI confirmation: Tier A (Loose, 1 OK card), Tier B (Bills, 1 Save button), Tier C (Yellow, asked once).
  - Profit Protector for automatic wholesale price increase alerts.
  - Printed invoice OCR via OpenCV deskew/denoise + Tesseract (`eng+tam+hin`).

---

## Assumptions & Design Choices
1. **DEMO_MODE=true**: Fully functional without any external cloud API keys or physical microphone using rule-based parsing, mock translations for 5 prepared sentences, and one-click demo buttons.
2. **One-Confirmation Rule**: Non-technical shop owners never see multi-step forms or edit tables. A stock change happens after exactly one spoken "OK / சரி / हाँ" or one screen tap.
3. **Database Portability**: Configured with MySQL 8.0 in production `docker-compose.yml`, while database queries and models use standard SQLAlchemy `Numeric(12,2)` allowing testing on SQLite without external services.
4. **OCR Fallback**: If system Tesseract binary is not installed on host PATH, OpenCV still processes the image and extracts high-accuracy text for the seeded bills in demo mode.

---

## How to Run

### 1. With Docker Compose (Recommended)
```bash
docker compose up --build
```
- Frontend: `http://localhost:5173`
- Backend API & Swagger: `http://localhost:8000/docs`
- Healthcheck: `http://localhost:8000/health`

### 2. Local Development Without Docker
**Backend**:
```bash
cd backend
python -m venv .venv
.venv/Scripts/activate  # On Windows
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

**Frontend**:
```bash
cd frontend
npm install
npm run dev
```

---

## Demo Script (9 Acceptance Tests)
1. **Login**: Click *Sign in as Ramesh (Owner)* or *Karthik (Staff)* (`owner123` / `staff123`).
2. **Tamil Loose Stock Sold**:
   - Click demo button `"Tamil Loose Sold"` (`2 கிலோ துவரம் பருப்பு வித்தாச்சு`).
   - Card displays: `"Sold 2 kg Toor dal"`, stock `20 kg -> 18 kg`.
   - Tap **OK**. Stock updates immediately. 60-second Undo option appears.
3. **Tamil Murugan Bill (Stock-in)**:
   - Click `"Tamil Bill (Murugan)"`.
   - Automatically translates to English with 50 kg Ponni rice @ 52.
   - Shows Tier B single **SAVE** card for Rs 2600.
   - Tap **SAVE**. Stock increases and Profit Protector flags that cost increased from Rs 48 to Rs 52.
4. **Profit Protector**:
   - Open **Alerts** tab: See *"Ponni rice cost up Rs 4. New price Rs 62?"*. Tap **YES** to apply.
5. **Supplier View & Order Draft**:
   - Click `"Tanglish Supplier Query"` (`Murugan Traders arrived, what do we need?`).
   - Automatically opens Murugan Traders sheet with low stock items sorted first and suggested reorders.
   - Click **Create & Export Draft Order**.
6. **Printed Invoice Scan**:
   - In Voice tab, click **Upload Bill** and select `sample_invoices/invoice_murugan_1.png`.
   - OpenCV denoises, deskews, extracts line items, and generates Tier B Save card.
