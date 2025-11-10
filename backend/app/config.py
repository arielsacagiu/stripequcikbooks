import os

class Settings:
    ENV: str = os.getenv("ENV", "dev")

    # Core
    SECRET_KEY: str = os.getenv("SECRET_KEY", "dev_secret")
    ACCESS_TOKEN_EXPIRE_MINUTES: int = int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", "1440"))

    # DB
    DATABASE_URL: str = os.getenv(
        "DATABASE_URL",
        "postgresql+psycopg2://postgres:postgres@db:5432/stripe_qbo_db",
    )

    # Stripe
    STRIPE_API_KEY: str = os.getenv("STRIPE_API_KEY", "")
    STRIPE_WEBHOOK_SECRET: str = os.getenv("STRIPE_WEBHOOK_SECRET", "")
    STRIPE_CLIENT_ID: str = os.getenv("STRIPE_CLIENT_ID", "")

    # QuickBooks
    QBO_CLIENT_ID: str = os.getenv("QBO_CLIENT_ID", "")
    QBO_CLIENT_SECRET: str = os.getenv("QBO_CLIENT_SECRET", "")
    QBO_REDIRECT_URI: str = os.getenv("QBO_REDIRECT_URI", "http://localhost:8000/qbo/callback")
    QBO_ENV: str = os.getenv("QBO_ENV", "sandbox")

    # QBO accounts (per-org overrides via DB; these are defaults)
    QBO_CLEARING_ACCT_ID: str = os.getenv("QBO_CLEARING_ACCT_ID", "0")
    QBO_BANK_ACCT_ID: str = os.getenv("QBO_BANK_ACCT_ID", "0")
    QBO_FEE_ACCT_ID: str = os.getenv("QBO_FEE_ACCT_ID", "0")

    # Email / SMTP
    SMTP_SERVER: str = os.getenv("SMTP_SERVER", "")
    SMTP_PORT: int = int(os.getenv("SMTP_PORT", "587"))
    SMTP_USERNAME: str = os.getenv("SMTP_USERNAME", "")
    SMTP_PASSWORD: str = os.getenv("SMTP_PASSWORD", "")
    SMTP_FROM: str = os.getenv("SMTP_FROM", "no-reply@example.com")
    SMTP_USE_TLS: bool = os.getenv("SMTP_USE_TLS", "true").lower() == "true"

    # CORS / URLs
    FRONTEND_URL: str = os.getenv("FRONTEND_URL", "http://localhost:5173")
    BACKEND_URL: str = os.getenv("BACKEND_URL", "http://localhost:8000")

settings = Settings()
