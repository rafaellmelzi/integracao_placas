"""Version rows are unique per vehicle model, not globally by name."""
from app.db.models import VehicleVersion


def get_or_create_version(db, model_id: int, name: str) -> VehicleVersion:
    label = name.strip()
    normalized = label.upper()
    version = db.query(VehicleVersion).filter_by(model_id=model_id, normalized_name=normalized).first()
    if version:
        return version
    version = VehicleVersion(model_id=model_id, name=label, normalized_name=normalized)
    db.add(version)
    db.flush()
    return version
