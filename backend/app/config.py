from pydantic_settings import BaseSettings
from typing import List


class Settings(BaseSettings):
    APP_NAME: str = "VoiceStock"
    DEMO_MODE: bool = True
    DATABASE_URL: str = "sqlite:///./voicestock.db"
    JWT_SECRET: str = "voicestock-dev-secret-change-in-prod"
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRE_MINUTES: int = 1440

    LLM_PROVIDER: str = "demo"
    LLM_API_KEY: str = ""
    LLM_MODEL: str = "gpt-4o-mini"

    EMBEDDING_MODEL: str = "paraphrase-multilingual-MiniLM-L12-v2"
    USE_HEAVY_EMBEDDINGS: bool = False

    OCR_PROVIDER: str = "tesseract"
    TESSERACT_LANG: str = "eng+tam+hin"

    CORS_ORIGINS: str = "http://localhost:5173,http://localhost:3000,http://127.0.0.1:5173"
    SEED_ON_STARTUP: bool = True

    class Config:
        env_file = ".env"
        extra = "ignore"

    @property
    def cors_origin_list(self) -> List[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]


settings = Settings()
