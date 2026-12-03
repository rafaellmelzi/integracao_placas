import logging
from sqlalchemy.engine import URL
from app.integrations.erp.base import BaseERPConnector

logger = logging.getLogger("erp_mysql")

class MySQLERPConnector(BaseERPConnector):
    """Read-only MySQL connector for external ERPs (for example AUTCOM)."""

    def build_url(self) -> URL:
        return URL.create(
            "mysql+pymysql",
            username=self.user or None,
            password=self.password or None,
            host=self.host,
            port=int(self.port) if self.port else None,
            database=self.database,
            query={"connect_timeout": str(int(self.timeout))},
        )
