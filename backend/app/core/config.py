import os
from dotenv import load_dotenv
from pydantic import BaseModel

load_dotenv()

_DEFAULT_ORIGINS = "http://localhost:5173,http://127.0.0.1:5173,https://synapz-jade.vercel.app"


def _accounts_base(url: str) -> str:
    """Base de Foundathyon Accounts sin barra final ni `/api/v1` (las rutas ya lo incluyen)."""
    base = url.strip().rstrip("/")
    return base.removesuffix("/api/v1").rstrip("/")


class Settings (BaseModel):
    GEMINI_API_KEY: str
    GEMINI_MODEL: str = "gemini-3.6-flash"
    # PostgreSQL de Foundathyon.
    DATABASE_URL: str = ""
    # Foundathyon Accounts: los access tokens son JWT RS256 que se verifican con el JWKS de la app.
    FOUNDATHYON_AUTH_URL: str = ""
    FOUNDATHYON_APP_ID: str = ""  # `aud` de los access tokens
    FOUNDATHYON_ISSUER: str = "foundathyon-accounts"  # `iss` de los access tokens
    # Supabase se usa únicamente para Storage.
    SUPABASE_URL: str = ""
    SUPABASE_SERVICE_ROLE_KEY: str = ""
    # Orígenes del frontend permitidos por CORS, separados por comas.
    CORS_ORIGINS: str = _DEFAULT_ORIGINS

    @property
    def accounts_base_url(self) -> str:
        return _accounts_base(self.FOUNDATHYON_AUTH_URL)

    @property
    def jwks_url(self) -> str:
        return f"{self.accounts_base_url}/api/v1/jwks/{self.FOUNDATHYON_APP_ID}"

    @property
    def cors_origins(self) -> list[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]


settings = Settings(
    GEMINI_API_KEY=os.getenv("GEMINI_API_KEY"),
    GEMINI_MODEL=os.getenv("GEMINI_MODEL", "gemini-3.6-flash"),
    DATABASE_URL=os.getenv("DATABASE_URL", ""),
    FOUNDATHYON_AUTH_URL=os.getenv("FOUNDATHYON_AUTH_URL", ""),
    FOUNDATHYON_APP_ID=os.getenv("FOUNDATHYON_APP_ID", ""),
    FOUNDATHYON_ISSUER=os.getenv("FOUNDATHYON_ISSUER", "foundathyon-accounts"),
    SUPABASE_URL=os.getenv("SUPABASE_URL", ""),
    SUPABASE_SERVICE_ROLE_KEY=os.getenv("SUPABASE_SERVICE_ROLE_KEY", ""),
    CORS_ORIGINS=os.getenv("CORS_ORIGINS", _DEFAULT_ORIGINS),
)
