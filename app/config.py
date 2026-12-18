from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    app_env: str = os.getenv("APP_ENV", "development")
    database_url: str = os.getenv("DATABASE_URL", "sqlite:///./paylink.db")
    rabbitmq_url: str = os.getenv("RABBITMQ_URL", "amqp://guest:guest@localhost:5672/%2F")
    electroco_base_url: str = os.getenv("ELECTROCO_BASE_URL", "http://localhost:8101")
    aquaco_base_url: str = os.getenv("AQUACO_BASE_URL", "http://localhost:8101")
    topupnet_base_url: str = os.getenv("TOPUPNET_BASE_URL", "http://localhost:8101")
    topupnet_callback_url: str = os.getenv("TOPUPNET_CALLBACK_URL", "http://localhost:8000/api/v1/billers/topupnet/callback")
    electroco_api_key: str = os.getenv("ELECTROCO_API_KEY", "local-electroco-key")
    admin_api_key: str = os.getenv("ADMIN_API_KEY", "local-admin-key-change-me")
    currency: str = os.getenv("CURRENCY", "EGP")
    agent_daily_limit_egp: str = os.getenv("AGENT_DAILY_LIMIT_EGP", "30000")
    biller_timeout_seconds: float = float(os.getenv("BILLER_TIMEOUT_SECONDS", "10"))
    notification_retry_limit: int = int(os.getenv("NOTIFICATION_RETRY_LIMIT", "3"))
    # Shared secret the biller must send in X-Callback-Secret when calling the TopUpNet callback.
    topupnet_callback_secret: str = os.getenv("TOPUPNET_CALLBACK_SECRET", "local-topupnet-callback-secret")
    # Comma-separated browser origins allowed to call the API (the front-end dev/prod URLs).
    cors_origins: str = os.getenv(
        "CORS_ORIGINS",
        "http://localhost:3000,http://localhost:5173,http://localhost:4200,http://127.0.0.1:3000,http://127.0.0.1:5173",
    )


settings = Settings()
