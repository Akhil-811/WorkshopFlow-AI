import os
from dotenv import load_dotenv

load_dotenv()

class Settings:
    app_name = os.getenv("APP_NAME", "WorkshopFlow AI")
    secret_key = os.getenv("SECRET_KEY", "")
    database_url = os.getenv("DATABASE_URL", "sqlite:///./workshopflow.db")
    cookie_secure = os.getenv("COOKIE_SECURE", "false").lower() == "true"
    session_max_age = int(os.getenv("SESSION_MAX_AGE", "28800"))
    webhook_url = os.getenv("WEBHOOK_URL", "")
    webhook_secret = os.getenv("WEBHOOK_SECRET", "")

settings = Settings()
