import os
from dotenv import load_dotenv
from pydantic import BaseModel

load_dotenv()

class Settings (BaseModel):
    GEMINI_API_KEY: str
    GEMINI_MODEL: str = "gemini-3.6-flash"
    # PostgreSQL de Foundathyon.
    DATABASE_URL: str = ""
    # Foundathyon Auth (Accounts): endpoint base y llave publicable (pk_live_...) que identifica a la aplicación.
    FOUNDATHYON_AUTH_URL: str = "https://api.foundathyon.com/service/accounts/api/v1"
    FOUNDATHYON_PUBLISHABLE_KEY: str = ""
    # Supabase se usa únicamente para Storage.
    SUPABASE_URL: str = ""
    SUPABASE_SERVICE_ROLE_KEY: str = ""


settings = Settings(
    GEMINI_API_KEY=os.getenv("GEMINI_API_KEY"),
    GEMINI_MODEL=os.getenv("GEMINI_MODEL", "gemini-3.6-flash"),
    DATABASE_URL=os.getenv("DATABASE_URL", ""),
    FOUNDATHYON_AUTH_URL=os.getenv(
        "FOUNDATHYON_AUTH_URL", "https://api.foundathyon.com/service/accounts/api/v1"
    ).rstrip("/"),
    FOUNDATHYON_PUBLISHABLE_KEY=os.getenv("FOUNDATHYON_PUBLISHABLE_KEY", ""),
    SUPABASE_URL=os.getenv("SUPABASE_URL", ""),
    SUPABASE_SERVICE_ROLE_KEY=os.getenv("SUPABASE_SERVICE_ROLE_KEY", ""),
)
