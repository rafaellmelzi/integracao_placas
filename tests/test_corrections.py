import io
from datetime import datetime, timezone
from unittest.mock import MagicMock

import pytest
from sqlalchemy import create_engine, event, text
from sqlalchemy.exc import IntegrityError

from app.core.config import Settings, plate_provider_configured, settings
from app.core.security import redact
from app.db.models import Part, PartApplication, Vehicle, VehicleMake, VehicleModel, ConfidenceLevel
from app.importers.catalog_importer import CatalogImporter
from app.integrations.erp.base import readonly_statement, validate_readonly_query
from app.integrations.erp.connectors.mysql import MySQLERPConnector
from app.integrations.erp.connectors.postgresql import PostgreSQLERPConnector
from app.main import app, resolve_cors
from app.services.fipe_service import FipeService, _current_fipe_reference_label
from app.services.plate_lookup_service import PlateLookupService
from app.services.vehicle_versions import get_or_create_version


def test_cors_never_combines_wildcard_with_credentials():
    local_origins, local_credentials = resolve_cors("local", [])
    assert "*" not in local_origins and local_credentials is True
    wildcard_origins, wildcard_credentials = resolve_cors("local", ["*"])
    assert "*" not in wildcard_origins and wildcard_credentials is True
    cloud_origins, cloud_credentials = resolve_cors("cloud", ["*", "https://app.example"])
    assert cloud_origins == ["https://app.example"] and cloud_credentials is False
    for middleware in app.user_middleware:
        if middleware.cls.__name__ == "CORSMiddleware":
            assert "*" not in middleware.kwargs["allow_origins"]
            assert not (middleware.kwargs["allow_origins"] == ["*"] and middleware.kwargs["allow_credentials"])


def test_cloud_hides_docs_and_limits_health_exemption(client, monkeypatch):
    monkeypatch.setattr(settings, "DEPLOYMENT_MODE", "cloud")
    monkeypatch.setattr(settings, "API_ACCESS_TOKEN", "x" * 32)
    assert client.get("/docs").status_code == 404
    assert client.get("/redoc").status_code == 404
    assert client.get("/api/v1/openapi.json").status_code == 404
    assert client.get("/health").status_code == 200
    assert client.get("/health/live").status_code == 200
    assert client.get("/health/ready").status_code == 200
    assert client.get("/api/v1/health").status_code == 401
    allowed = client.get("/api/v1/health", headers={"X-API-Key": "x" * 32})
    assert allowed.status_code == 200


def test_health_fipeplaca_uses_dedicated_key(client, monkeypatch):
    monkeypatch.setattr(settings, "VEHICLE_PROVIDER", "FIPEPLACA")
    monkeypatch.setattr(settings, "VEHICLE_API_KEY", "")
    monkeypatch.setattr(settings, "FIPEPLACA_API_KEY", "")
    assert client.get("/health").json()["plate_provider_available"] is False
    monkeypatch.setattr(settings, "FIPEPLACA_API_KEY", "fipe-key")
    assert plate_provider_configured() is True
    assert client.get("/health").json()["plate_provider_available"] is True
    monkeypatch.setattr(settings, "FIPEPLACA_API_KEY", "")
    monkeypatch.setattr(settings, "VEHICLE_API_KEY", "shared-key")
    assert client.get("/health").json()["plate_provider_available"] is True


def test_catalog_upload_validation(client, monkeypatch):
    from fastapi import HTTPException
    from app.api.endpoints import _validated_upload_name
    for missing_name in (None, "", "   ", "."):
        with pytest.raises(HTTPException) as exc:
            _validated_upload_name(missing_name)
        assert exc.value.status_code == 400
    missing = client.post("/api/v1/catalog/import", files={"file": ("", b"a,b\n1,2\n", "text/csv")})
    assert missing.status_code in (400, 422)
    rejected = client.post("/api/v1/catalog/import", files={"file": ("notes.txt", b"hello", "text/plain")})
    assert rejected.status_code == 400
    monkeypatch.setattr(settings, "CATALOG_MAX_UPLOAD_BYTES", 32)
    oversized = client.post(
        "/api/v1/catalog/import",
        files={"file": ("big.csv", b"x" * 64, "text/csv")},
    )
    assert oversized.status_code == 413


def test_catalog_rejects_unsafe_xml_and_blank_defaults(client, db_session):
    unsafe = """<?xml version="1.0"?>
    <!DOCTYPE foo [<!ENTITY xxe SYSTEM "file:///etc/passwd">]>
    <items><item><codigo>&xxe;</codigo><fabricante>Bosch</fabricante><marca_veiculo>Fiat</marca_veiculo><modelo_veiculo>Uno</modelo_veiculo></item></items>
    """
    response = client.post("/api/v1/catalog/import", files={"file": ("bad.xml", unsafe, "application/xml")})
    assert response.status_code == 400
    assert "etc/passwd" not in response.text

    csv_content = "fabricante,codigo,categoria,descricao,marca_veiculo,modelo_veiculo\nBosch,SEM-ANO,Filtro,Filtro,Fiat,Uno\n"
    imported = client.post("/api/v1/catalog/import", files={"file": ("sem_ano.csv", csv_content, "text/csv")})
    assert imported.status_code == 200
    assert imported.json()["success"] == 1
    application = db_session.query(PartApplication).join(Part).filter(Part.manufacturer_part_number == "SEM-ANO").one()
    assert application.year_from is None
    assert application.year_to is None
    assert application.position is None
    assert application.axis is None
    assert application.vehicle.year_manufacture is None
    assert application.vehicle.year_model is None


def test_xlsx_import_uses_values(client):
    import openpyxl
    workbook = openpyxl.Workbook()
    sheet = workbook.active
    sheet.append(["fabricante", "codigo", "categoria", "descricao", "marca_veiculo", "modelo_veiculo", "ano_inicio", "ano_fim", "posicao"])
    sheet.append(["Bosch", "XLSX1", "Filtro de Oleo", "Filtro", "Fiat", "Uno", 2018, 2020, "Traseiro"])
    buffer = io.BytesIO()
    workbook.save(buffer)
    response = client.post(
        "/api/v1/catalog/import",
        files={"file": ("catalogo.xlsx", buffer.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert response.status_code == 200
    assert response.json()["success"] == 1


def test_plate_response_includes_identification_and_does_not_invent_years(client, db_session):
    response = client.get("/api/v1/vehicles/plate/ABC1D23")
    data = response.json()
    assert data["identification"]["candidate_count"] == len(data["fipe_candidates"])
    service = PlateLookupService(db_session)
    dated, _, _ = service._get_or_create_vehicle({
        "make": "Fiat", "model": "Uno", "version": "Attractive",
        "year_manufacture": 2020, "year_model": 2021,
    })
    undated, _, _ = service._get_or_create_vehicle({
        "make": "Fiat", "model": "Uno", "version": "Attractive",
    })
    assert dated.year_manufacture == 2020
    assert undated.id != dated.id
    assert undated.year_manufacture is None
    assert undated.year_model is None


def test_version_uniqueness_is_per_model(db_session):
    make = VehicleMake(name="Fiat", normalized_name="FIAT")
    db_session.add(make)
    db_session.flush()
    uno = VehicleModel(make_id=make.id, name="Uno", normalized_name="UNO")
    palio = VehicleModel(make_id=make.id, name="Palio", normalized_name="PALIO")
    db_session.add_all([uno, palio])
    db_session.flush()
    first = get_or_create_version(db_session, uno.id, "Way")
    other_model = get_or_create_version(db_session, palio.id, "Way")
    again = get_or_create_version(db_session, uno.id, "way")
    assert first.id == again.id
    assert other_model.id != first.id
    db_session.add(VehicleModel(make_id=make.id, name="Mobi", normalized_name="MOBI"))
    db_session.flush()
    with pytest.raises(IntegrityError):
        db_session.add(type(first)(model_id=uno.id, name="Way 2", normalized_name="WAY"))
        db_session.flush()
    db_session.rollback()


def test_sync_background_opens_its_own_session(client, monkeypatch):
    opened = []

    class PrivateSession:
        def close(self):
            opened.append("closed")

    def factory():
        session = PrivateSession()
        opened.append(session)
        return session

    monkeypatch.setattr("app.db.database.SessionLocal", factory)
    monkeypatch.setattr(
        "app.scripts.sync_vehicle_database.VehicleDatabaseSyncer.run",
        lambda self: opened.append(self.db),
    )
    response = client.post("/api/v1/vehicles/sync?limit_makes=1")
    assert response.status_code == 202
    assert any(not isinstance(item, str) for item in opened)
    assert "closed" in opened


def test_invalid_mapping_type_is_rejected(client):
    response = client.post("/api/v1/erp/mapping", json={
        "erp_product_id": "AUTCOM-BAD",
        "mapping_type": "NOT_A_TYPE",
        "verified": True,
    })
    assert response.status_code == 422


def test_unknown_part_query_does_not_return_every_application(client):
    response = client.get("/api/v1/parts/search?plate=ABC1D23&query=correia%20do%20alternador")
    data = response.json()
    assert data["results_count"] == 0
    assert data["status"] == "NO_COMPATIBLE_PARTS_FOUND"


def test_parts_search_query_count_stays_flat(client, db_session):
    vehicle = db_session.query(Vehicle).join(VehicleModel).filter(VehicleModel.name == "T-Cross", Vehicle.year_model == 2023).first()
    part = db_session.query(Part).first()
    for _ in range(20):
        db_session.add(PartApplication(
            part_id=part.id, vehicle_id=vehicle.id, position="Dianteiro",
            source="LOAD", confidence=ConfidenceLevel.CONFIRMED,
        ))
    db_session.commit()
    count = {"n": 0}

    def receive(*_args, **_kwargs):
        count["n"] += 1

    event.listen(db_session.bind, "before_cursor_execute", receive)
    try:
        response = client.get("/api/v1/parts/search?make=Volkswagen&model=T-Cross&year=2023&engine=1.0%20TSI&query=disco%20de%20freio")
    finally:
        event.remove(db_session.bind, "before_cursor_execute", receive)
    assert response.status_code == 200
    assert response.json()["results_count"] >= 1
    assert count["n"] < 20


def test_fipe_reference_fallback_follows_the_clock():
    moment = datetime(2026, 12, 3, tzinfo=timezone.utc)
    assert _current_fipe_reference_label(moment) == "dezembro/2026"
    provider = MagicMock()
    provider.get_reference_period.return_value = None
    service = FipeService(MagicMock(), provider=provider)
    label = service._get_current_fipe_reference()
    assert label == _current_fipe_reference_label()
    assert label != "outubro/2026" or datetime.now(timezone.utc).month == 10


def test_sql_validation_blocks_file_reads_and_expands_in_clause():
    for sql in (
        "SELECT LOAD_FILE('/etc/passwd')",
        "SELECT * FROM t INTO OUTFILE '/tmp/x'",
        "SELECT * FROM t INTO DUMPFILE '/tmp/x'",
        "SELECT pg_read_file('/etc/passwd')",
        "SELECT * FROM t; SELECT * FROM u",
    ):
        with pytest.raises(ValueError, match="Security Violation"):
            validate_readonly_query(sql)
    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE item (internal_code TEXT)"))
        connection.execute(text("INSERT INTO item VALUES ('A'), ('B'), ('C')"))
        statement = readonly_statement(
            "SELECT internal_code FROM item WHERE internal_code IN :codes",
            {"codes": ["A", "C"]},
        )
        found = {row[0] for row in connection.execute(statement, {"codes": ["A", "C"]})}
    assert found == {"A", "C"}


def test_erp_urls_escape_passwords_and_engines_are_disposed(monkeypatch):
    mysql = MySQLERPConnector(host="db.internal", port=3306, database="autcom", user="reader", password="p@ss:w/rd#1")
    postgres = PostgreSQLERPConnector(host="db.internal", port=5432, database="autcom", user="reader", password="p@ss:w/rd#1")
    for url in (mysql.build_url(), postgres.build_url()):
        assert url.password == "p@ss:w/rd#1"
        assert url.host == "db.internal"
        assert "p@ss:w/rd#1" not in str(url)

    engine = MagicMock()
    connection = MagicMock()
    engine.connect.return_value.__enter__.return_value = connection
    engine.connect.return_value.__exit__.return_value = False
    monkeypatch.setattr("app.integrations.erp.base.create_engine", lambda *args, **kwargs: engine)
    assert mysql.test_connection() is True
    assert postgres.test_connection() is True
    assert engine.dispose.call_count == 2


def test_redaction_includes_settings_secrets(monkeypatch):
    monkeypatch.delenv("VEHICLE_API_KEY", raising=False)
    monkeypatch.setattr(settings, "VEHICLE_API_KEY", "SETTINGS_ONLY_SECRET")
    assert "SETTINGS_ONLY_SECRET" not in redact("token SETTINGS_ONLY_SECRET")
    assert "[REDACTED]" in redact("token SETTINGS_ONLY_SECRET")


def test_settings_load_dotenv_without_overriding_process_env(tmp_path, monkeypatch):
    env_file = tmp_path / ".env"
    env_file.write_text("VEHICLE_PROVIDER=APIPLACA\nFIPEPLACA_API_KEY=from-file\n", encoding="utf-8")
    monkeypatch.delenv("VEHICLE_PROVIDER", raising=False)
    monkeypatch.delenv("FIPEPLACA_API_KEY", raising=False)
    loaded = Settings(_env_file=env_file)
    assert loaded.VEHICLE_PROVIDER == "APIPLACA"
    assert loaded.FIPEPLACA_API_KEY == "from-file"
    monkeypatch.setenv("VEHICLE_PROVIDER", "MOCK")
    assert Settings(_env_file=env_file).VEHICLE_PROVIDER == "MOCK"


def test_importer_direct_xlsx_read_only(db_session):
    import openpyxl
    workbook = openpyxl.Workbook()
    workbook.active.append(["fabricante", "codigo", "descricao", "marca_veiculo", "modelo_veiculo"])
    workbook.active.append(["Bosch", "DIR1", "Filtro", "Fiat", "Mobi"])
    buffer = io.BytesIO()
    workbook.save(buffer)
    result = CatalogImporter(db_session).import_from_xlsx(buffer.getvalue(), source_name="direto.xlsx")
    assert result["success"] == 1
