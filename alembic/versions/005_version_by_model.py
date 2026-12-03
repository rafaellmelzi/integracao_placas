"""version uniqueness per model

Revision ID: 005_version_by_model
Revises: 004_fipe_cache_tracking
Create Date: 2026-12-03 00:00:00.000000

"""
from alembic import op
import sqlalchemy as sa

revision = "005_version_by_model"
down_revision = "004_fipe_cache_tracking"
branch_labels = None
depends_on = None


def _split_shared_versions(bind) -> None:
    versions = bind.execute(sa.text("SELECT id, name, normalized_name FROM vehicle_version ORDER BY id")).fetchall()
    for version_id, name, normalized_name in versions:
        rows = bind.execute(
            sa.text(
                "SELECT DISTINCT model_id FROM vehicle "
                "WHERE version_id = :vid AND model_id IS NOT NULL ORDER BY model_id"
            ),
            {"vid": version_id},
        ).fetchall()
        model_ids = [row[0] for row in rows]
        if not model_ids:
            continue
        bind.execute(
            sa.text("UPDATE vehicle_version SET model_id = :mid WHERE id = :vid"),
            {"mid": model_ids[0], "vid": version_id},
        )
        for extra_model in model_ids[1:]:
            existing = bind.execute(
                sa.text(
                    "SELECT id FROM vehicle_version "
                    "WHERE model_id = :mid AND normalized_name = :name ORDER BY id"
                ),
                {"mid": extra_model, "name": normalized_name},
            ).fetchone()
            if existing:
                new_id = existing[0]
            else:
                bind.execute(
                    sa.text(
                        "INSERT INTO vehicle_version (name, normalized_name, model_id) "
                        "VALUES (:name, :normalized, :mid)"
                    ),
                    {"name": name, "normalized": normalized_name, "mid": extra_model},
                )
                new_id = bind.execute(
                    sa.text(
                        "SELECT id FROM vehicle_version "
                        "WHERE model_id = :mid AND normalized_name = :name ORDER BY id DESC"
                    ),
                    {"mid": extra_model, "name": normalized_name},
                ).scalar()
            bind.execute(
                sa.text(
                    "UPDATE vehicle SET version_id = :new_id "
                    "WHERE version_id = :vid AND model_id = :mid"
                ),
                {"new_id": new_id, "vid": version_id, "mid": extra_model},
            )

    seen = {}
    rows = bind.execute(sa.text(
        "SELECT id, model_id, normalized_name FROM vehicle_version ORDER BY id"
    )).fetchall()
    for version_id, model_id, normalized_name in rows:
        if model_id is None:
            continue
        key = (model_id, normalized_name)
        if key in seen:
            bind.execute(
                sa.text("UPDATE vehicle SET version_id = :keep WHERE version_id = :dup"),
                {"keep": seen[key], "dup": version_id},
            )
            bind.execute(sa.text("DELETE FROM vehicle_version WHERE id = :dup"), {"dup": version_id})
        else:
            seen[key] = version_id


def upgrade() -> None:
    with op.batch_alter_table("vehicle_version") as batch:
        batch.add_column(sa.Column("model_id", sa.Integer(), nullable=True))
    _split_shared_versions(op.get_bind())
    with op.batch_alter_table("vehicle_version") as batch:
        batch.create_foreign_key(
            "fk_version_model_id", "vehicle_model", ["model_id"], ["id"], ondelete="SET NULL"
        )
        batch.create_unique_constraint("uq_model_version_normalized", ["model_id", "normalized_name"])


def downgrade() -> None:
    with op.batch_alter_table("vehicle_version") as batch:
        batch.drop_constraint("uq_model_version_normalized", type_="unique")
        batch.drop_constraint("fk_version_model_id", type_="foreignkey")
        batch.drop_column("model_id")
