"""presupuestos: lo que vuelve de Odoo (estado del pedido, facturas, línea por ítem)

Revision ID: e7c2a9f4d1b6
Revises: d5a9c3e7f1b2
Create Date: 2026-12-14 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'e7c2a9f4d1b6'
down_revision: Union[str, None] = 'd5a9c3e7f1b2'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("presupuestos", sa.Column("odoo_estado", sa.String(20), nullable=True))
    op.add_column("presupuestos", sa.Column("odoo_facturas", sa.Text(), nullable=True))
    op.add_column("presupuestos", sa.Column("odoo_sincronizado_en", sa.DateTime(timezone=True), nullable=True))
    op.add_column("presupuesto_items", sa.Column("odoo_line_id", sa.Integer(), nullable=True))
    op.add_column(
        "presupuesto_items",
        sa.Column("odoo_facturado", sa.Boolean(), nullable=False, server_default=sa.false()),
    )


def downgrade() -> None:
    op.drop_column("presupuesto_items", "odoo_facturado")
    op.drop_column("presupuesto_items", "odoo_line_id")
    op.drop_column("presupuestos", "odoo_sincronizado_en")
    op.drop_column("presupuestos", "odoo_facturas")
    op.drop_column("presupuestos", "odoo_estado")
