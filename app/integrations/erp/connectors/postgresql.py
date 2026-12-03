import logging
from sqlalchemy.engine import URL
from app.integrations.erp.base import BaseERPConnector

logger = logging.getLogger("erp_postgresql")

class PostgreSQLERPConnector(BaseERPConnector):
    """Read-only PostgreSQL connector for external ERPs."""

    def build_url(self) -> URL:
        return URL.create(
            "postgresql+psycopg",
            username=self.user or None,
            password=self.password or None,
            host=self.host,
            port=int(self.port) if self.port else None,
            database=self.database,
            query={"connect_timeout": str(int(self.timeout))},
        )
