from contextlib import asynccontextmanager
from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.config import settings
from app.database import Base, SessionLocal, engine, get_db
from app.inventory_routes import inventory_router
from app.models import AuditLog, User
from app.ocr_routes import ocr_router
from app.schemas import (
    LanguageUpdateRequest,
    LoginRequest,
    TokenResponse,
    UserOut,
)
from app.security import create_access_token, get_current_user, verify_password
from app.seed import DEMO_SENTENCES, SAMPLE_INVOICES_DIR, seed_database
from app.voice_routes import router as voice_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    if settings.SEED_ON_STARTUP:
        db = SessionLocal()
        try:
            seed_database(db)
        finally:
            db.close()
    yield


app = FastAPI(title=settings.APP_NAME, version="1.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"] if settings.CORS_ORIGINS == "*" else settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

SAMPLE_INVOICES_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/sample-invoices", StaticFiles(directory=str(SAMPLE_INVOICES_DIR)), name="sample-invoices")

# Include Routers
app.include_router(voice_router)
app.include_router(inventory_router)
app.include_router(ocr_router)


@app.get("/health")
def health_check(db: Session = Depends(get_db)):
    db.execute(text("SELECT 1"))
    return {
        "status": "ok",
        "app": settings.APP_NAME,
        "demo_mode": settings.DEMO_MODE,
        "llm_provider": settings.LLM_PROVIDER,
        "ocr_provider": settings.OCR_PROVIDER,
    }


@app.post("/auth/login", response_model=TokenResponse)
def login(payload: LoginRequest, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == payload.email.strip().lower()).first()
    if not user or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )
    token = create_access_token(user.id, user.role)
    db.add(AuditLog(user_id=user.id, action="LOGIN", entity_type="user", entity_id=user.id, details={"role": user.role}))
    db.commit()
    return TokenResponse(access_token=token, user=UserOut.model_validate(user))


@app.get("/auth/me", response_model=UserOut)
def get_me(current_user: User = Depends(get_current_user)):
    return UserOut.model_validate(current_user)


@app.patch("/auth/language", response_model=UserOut)
def update_language(
    payload: LanguageUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    current_user.preferred_language = payload.preferred_language
    db.add(AuditLog(
        user_id=current_user.id,
        action="SET_LANGUAGE",
        entity_type="user",
        entity_id=current_user.id,
        details={"language": payload.preferred_language},
    ))
    db.commit()
    db.refresh(current_user)
    return UserOut.model_validate(current_user)


@app.get("/demo-sentences")
def get_demo_sentences():
    return {"demo_mode": settings.DEMO_MODE, "sentences": DEMO_SENTENCES}
