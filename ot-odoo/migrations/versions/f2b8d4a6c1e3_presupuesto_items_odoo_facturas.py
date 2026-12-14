"""presupuesto_items.odoo_facturas: número de factura de cada línea (se muestra en la tarea)

Revision ID: f2b8d4a6c1e3
Revises: e7c2a9f4d1b6
Create Date: 2026-12-14 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'f2b8d4a6c1e3'
down_revision: Union[str, None] = 'e7c2a9f4d1b6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("presupuesto_items", sa.Column("odoo_facturas", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("presupuesto_items", "odoo_facturas")
