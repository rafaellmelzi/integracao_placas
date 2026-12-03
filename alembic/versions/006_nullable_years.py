"""nullable vehicle years

Revision ID: 006_nullable_years
Revises: 005_version_by_model
Create Date: 2026-12-03 00:00:00.000000

"""
from alembic import op
import sqlalchemy as sa

revision = "006_nullable_years"
down_revision = "005_version_by_model"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("vehicle") as batch:
        batch.alter_column("year_manufacture", existing_type=sa.Integer(), nullable=True)
        batch.alter_column("year_model", existing_type=sa.Integer(), nullable=True)


def downgrade() -> None:
    op.execute(sa.text("UPDATE vehicle SET year_manufacture = 0 WHERE year_manufacture IS NULL"))
    op.execute(sa.text("UPDATE vehicle SET year_model = 0 WHERE year_model IS NULL"))
    with op.batch_alter_table("vehicle") as batch:
        batch.alter_column("year_manufacture", existing_type=sa.Integer(), nullable=False)
        batch.alter_column("year_model", existing_type=sa.Integer(), nullable=False)
