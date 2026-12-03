import re
import logging
from abc import ABC, abstractmethod
from contextlib import contextmanager
from typing import List, Dict, Any
from sqlalchemy import bindparam, create_engine, text
from sqlalchemy.engine import URL
from app.integrations.erp.models import ERPProduct, ERPAvailability

logger = logging.getLogger("erp_connector")

FORBIDDEN_SQL_KEYWORDS = [
    r"\bINSERT\b", r"\bUPDATE\b", r"\bDELETE\b", r"\bDROP\b",
    r"\bALTER\b", r"\bTRUNCATE\b", r"\bCREATE\b", r"\bGRANT\b",
    r"\bREVOKE\b", r"\bEXEC\b", r"\bEXECUTE\b", r"\bCOPY\b",
    r"\bOUTFILE\b", r"\bDUMPFILE\b", r"\bLOAD_FILE\b", r"\bLOAD\s+DATA\b",
    r"\bPG_READ_FILE\b", r"\bPG_READ_BINARY_FILE\b", r"\bPG_LS_DIR\b",
    r"\bLO_IMPORT\b", r"\bLO_EXPORT\b", r"\bXP_CMDSHELL\b", r"\bUTL_FILE\b",
    r"\bINTO\s+OUTFILE\b", r"\bINTO\s+DUMPFILE\b",
]


def validate_readonly_query(sql_query: str) -> None:
    """Reject anything that is not a single read-only SELECT/WITH statement."""
    if not sql_query or not sql_query.strip():
        raise ValueError("ERP SQL query is empty.")

    clean_sql = re.sub(r"--.*$", "", sql_query, flags=re.MULTILINE)
    clean_sql = re.sub(r"#.*$", "", clean_sql, flags=re.MULTILINE)
    clean_sql = re.sub(r"/\*.*?\*/", "", clean_sql, flags=re.DOTALL).strip().upper()
    body = clean_sql.rstrip(";").strip()

    if not body.startswith("SELECT") and not body.startswith("WITH"):
        raise ValueError("Security Violation: ERP queries must be SELECT or WITH statements.")
    if ";" in body:
        raise ValueError("Security Violation: multiple SQL statements are not allowed.")

    for pattern in FORBIDDEN_SQL_KEYWORDS:
        if re.search(pattern, body):
            raise ValueError(
                f"Security Violation: Query contains forbidden keyword '{pattern}'. "
                "Write/DDL commands and file reads are strictly prohibited."
            )


def readonly_statement(sql_query: str, params: Dict[str, Any] | None = None):
    """Bind :codes with SQLAlchemy 2 expanding parameters when the query uses IN :codes."""
    validate_readonly_query(sql_query)
    statement = text(sql_query)
    if params and "codes" in params and re.search(r"(?<!:):codes\b", sql_query):
        statement = statement.bindparams(bindparam("codes", expanding=True))
    return statement


class BaseERPConnector(ABC):
    """
    Abstract base for read-only external ERP database connectors.
    Supports MySQL and PostgreSQL.
    """
    def __init__(
        self,
        host: str,
        port: int,
        database: str,
        user: str,
        password: str,
        timeout: int = 10,
        max_rows: int = 5000
    ):
        self.host = host
        self.port = port
        self.database = database
        self.user = user
        self.password = password
        self.timeout = timeout
        self.max_rows = max_rows

    def _sanitize_log(self, text: str) -> str:
        if self.password:
            return text.replace(self.password, "***PWD_HIDDEN***")
        return text

    @abstractmethod
    def build_url(self) -> URL:
        """Connection URL with the password escaped by SQLAlchemy."""

    @contextmanager
    def open_engine(self):
        engine = create_engine(self.build_url(), pool_pre_ping=True)
        try:
            yield engine
        finally:
            engine.dispose()

    def test_connection(self) -> bool:
        try:
            with self.open_engine() as engine:
                with engine.connect() as conn:
                    conn.execute(text("SELECT 1"))
            return True
        except Exception as exc:
            logger.error(self._sanitize_log(f"ERP connection failed: {exc}"))
            return False

    def fetch_products(self, sql_query: str, params: Dict[str, Any]) -> List[ERPProduct]:
        statement = readonly_statement(sql_query, params)
        products = []
        try:
            with self.open_engine() as engine:
                with engine.connect() as conn:
                    result = conn.execute(statement, params)
                    rows = result.fetchmany(self.max_rows)
                    for row in rows:
                        mapping = row._mapping
                        if "internal_code" not in mapping:
                            raise ValueError("Product query must return 'internal_code' alias.")
                        products.append(ERPProduct(
                            internal_code=str(mapping["internal_code"]).strip(),
                            factory_code=str(mapping.get("factory_code", "")).strip() if mapping.get("factory_code") else None,
                            description=str(mapping.get("description", "")).strip(),
                            brand=str(mapping.get("brand", "")).strip() if mapping.get("brand") else None,
                            application=str(mapping.get("application", "")).strip() if mapping.get("application") else None
                        ))
        except Exception as exc:
            logger.error(self._sanitize_log(f"Error executing ERP fetch_products: {exc}"))
            raise
        return products

    def fetch_availability(self, sql_query: str, internal_codes: List[str]) -> List[ERPAvailability]:
        if not internal_codes:
            return []
        params = {"codes": list(internal_codes)}
        statement = readonly_statement(sql_query, params)
        availabilities = []
        try:
            with self.open_engine() as engine:
                with engine.connect() as conn:
                    result = conn.execute(statement, params)
                    rows = result.fetchmany(self.max_rows)
                    for row in rows:
                        mapping = row._mapping
                        if "internal_code" not in mapping or "company" not in mapping:
                            raise ValueError("Availability query must return 'internal_code' and 'company' aliases.")
                        availabilities.append(ERPAvailability(
                            internal_code=str(mapping["internal_code"]).strip(),
                            company=str(mapping["company"]).strip(),
                            stock=float(mapping.get("stock", 0.0) or 0.0),
                            price=float(mapping.get("price", 0.0) or 0.0)
                        ))
        except Exception as exc:
            logger.error(self._sanitize_log(f"Error executing ERP fetch_availability: {exc}"))
            raise
        return availabilities
