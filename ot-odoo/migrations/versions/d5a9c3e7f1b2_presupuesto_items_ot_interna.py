"""presupuesto_items: OT interna de cada ítem (cuenta analítica en Odoo)

Revision ID: d5a9c3e7f1b2
Revises: c4f8a2d6e1b9
Create Date: 2026-12-09 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'd5a9c3e7f1b2'
down_revision: Union[str, None] = 'c4f8a2d6e1b9'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "presupuesto_items",
        sa.Column("ot_interna_id", sa.Integer(), sa.ForeignKey("ot_interna.id"), nullable=True),
    )
    # Los ítems que salieron de una tarea heredan su OT interna.
    op.execute(
        "UPDATE presupuesto_items SET ot_interna_id = "
        "(SELECT t.ot_interna_id FROM tareas t WHERE t.id = presupuesto_items.tarea_id) "
        "WHERE tarea_id IS NOT NULL"
    )


def downgrade() -> None:
    op.drop_column("presupuesto_items", "ot_interna_id")
