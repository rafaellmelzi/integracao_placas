from typing import Literal
from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_DEFAULT_PRODUCT_QUERY = (
    "SELECT CADITE.ITE_CODITE AS internal_code, CADITE.ITE_CODFAB AS factory_code, "
    "CADITE.ITE_DESITE AS description, CADMAR.MAR_DESMAR AS brand, CADITE.ITE_APLICA AS application "
    "FROM CADITE LEFT JOIN CADMAR ON CADITE.ITE_CODMAR = CADMAR.MAR_CODMAR "
    "WHERE UPPER(CADITE.ITE_APLICA) LIKE :vehicle_model"
)
_DEFAULT_AVAILABILITY_QUERY = (
    "SELECT ITEGER.ITE_CODITE AS internal_code, ITEGER.ITE_CODEMP AS company, "
    "ITEGER.ITE_SALDOS AS stock, ITEGER.ITE_PREVE1 AS price "
    "FROM ITEGER WHERE ITEGER.ITE_CODITE IN :codes"
)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
        hide_input_in_errors=True,
    )
    DEPLOYMENT_MODE: Literal["local", "cloud"] = "local"
    API_ACCESS_TOKEN: str = ""
    CORS_ORIGINS: list[str] = []
    DATABASE_SCHEMA: str = Field(default="public", pattern=r"^[a-z_][a-z0-9_]*$")
    MIGRATION_DATABASE_URL: str = ""
    DB_SSL_MODE: str = ""
    DB_POOL_SIZE: int = Field(default=2, ge=1, le=10)
    DB_MAX_OVERFLOW: int = Field(default=0, ge=0, le=10)
    DB_POOL_TIMEOUT: int = Field(default=5, ge=1)
    DB_CONNECT_TIMEOUT: int = Field(default=5, ge=1)
    DB_STATEMENT_TIMEOUT_MS: int = Field(default=10000, ge=1000)
    PROJECT_NAME: str = "AutoParts Plate & Applicability API"
    VERSION: str = "1.0.0"
    API_V1_STR: str = "/api/v1"
    CATALOG_MAX_UPLOAD_BYTES: int = Field(default=10 * 1024 * 1024, ge=1024)

    # APP Environment: 'development' or 'production'
    APP_ENV: str = "development"
    DATABASE_URL: str = "sqlite:///./autoparts.db"

    # Plate Provider Configuration
    # Options: MOCK, FIPEPLACA, APIPLACA, PLACAFIPE, SERPRO
    VEHICLE_PROVIDER: str = "MOCK"
    VEHICLE_API_URL: str = ""
    VEHICLE_API_KEY: str = ""
    FIPEPLACA_API_KEY: str = ""
    PLATE_CACHE_TTL_DAYS: int = 90

    # Parts Provider / Catalog Configuration
    PARTS_PROVIDER: str = "LOCAL_DB"
    PARTS_API_URL: str = ""
    PARTS_API_KEY: str = ""

    # FIPE Vehicle Synchronization & Provider Options
    # Options: TABELAFIPE, PARALLELUM
    FIPE_PROVIDER: str = "TABELAFIPE"
    FIPE_SYNC_ENABLED: bool = True
    FIPE_CACHE_ENABLED: bool = True
    FIPE_SYNC_DELAY: float = 1.0
    FIPE_AUTO_UPDATE: bool = True

    # External ERP Integration Options (e.g., AUTCOM)
    ERP_ENABLED: bool = False
    ERP_DB_TYPE: str = "mysql"  # mysql, postgresql
    ERP_DB_HOST: str = ""
    ERP_DB_PORT: int = 3306
    ERP_DB_NAME: str = ""
    ERP_DB_USER: str = ""
    ERP_DB_PASSWORD: str = ""
    ERP_QUERY_TIMEOUT_SECONDS: int = 10
    ERP_MAX_ROWS: int = 5000
    ERP_PRODUCT_QUERY: str = _DEFAULT_PRODUCT_QUERY
    ERP_AVAILABILITY_QUERY: str = _DEFAULT_AVAILABILITY_QUERY

    @model_validator(mode="after")
    def cloud_requirements(self):
        if self.DEPLOYMENT_MODE == "cloud":
            if self.APP_ENV != "production":
                raise ValueError("Cloud deployment requires APP_ENV=production")
            if not self.DATABASE_URL.startswith(("postgres://", "postgresql://", "postgresql+psycopg://")):
                raise ValueError("Cloud deployment requires PostgreSQL")
            if self.DB_SSL_MODE not in {"require", "verify-ca", "verify-full"}:
                raise ValueError("Cloud deployment requires PostgreSQL TLS")
            if self.VEHICLE_PROVIDER.upper() == "MOCK":
                raise ValueError("Cloud deployment cannot use mock vehicle data")
            if self.PARTS_PROVIDER.upper() != "LOCAL_DB":
                raise ValueError("Cloud deployment requires the real local catalog provider")
            if len(self.API_ACCESS_TOKEN) < 32:
                raise ValueError("Cloud deployment requires an API access token of at least 32 characters")
            if self.FIPE_SYNC_ENABLED or self.FIPE_AUTO_UPDATE:
                raise ValueError("Disable bulk FIPE sync and automatic catalog expansion in cloud mode")
        return self


def plate_provider_configured(current: "Settings | None" = None) -> bool:
    """True when the selected plate provider can answer a lookup."""
    current = current or settings
    provider = current.VEHICLE_PROVIDER.upper().strip()
    if provider == "MOCK":
        return True
    if provider == "FIPEPLACA":
        return bool(current.FIPEPLACA_API_KEY or current.VEHICLE_API_KEY)
    return bool(current.VEHICLE_API_KEY)


settings = Settings()
