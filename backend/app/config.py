"""Application configuration loaded from environment variables."""

from __future__ import annotations

from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


ROOT_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(ROOT_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_NAME: str = "FuelWise AI"
    APP_ENV: str = "development"
    DEBUG: bool = True

    JWT_SECRET_KEY: str = "dev-only-change-this-secret-key-in-production"
    JWT_ALGORITHM: str = "HS256"
    JWT_ACCESS_TOKEN_EXPIRE_MINUTES: int = 1440

    DATABASE_URL: str = f"sqlite:///{(ROOT_DIR / 'backend' / 'fuelwise_ai.db').as_posix()}"

    FIREBASE_CREDENTIALS_PATH: str = ""
    GOOGLE_MAPS_API_KEY: str = ""
    FUEL_PRICE_API_KEY: str = ""
    FUEL_PRICE_API_URL: str = ""

    ML_MODELS_DIR: str = str((ROOT_DIR / "ml" / "artifacts").as_posix())
    ML_DATA_DIR: str = str((ROOT_DIR / "ml" / "data").as_posix())

    @property
    def google_maps_live_enabled(self) -> bool:
        return bool(self.GOOGLE_MAPS_API_KEY and self.GOOGLE_MAPS_API_KEY.strip())


settings = Settings()
