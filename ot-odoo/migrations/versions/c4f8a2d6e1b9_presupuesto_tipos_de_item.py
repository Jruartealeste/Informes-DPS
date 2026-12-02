"""presupuesto_items: tipo (propia/fee/terceros), artículo, proveedor y costo

Revision ID: c4f8a2d6e1b9
Revises: b3e7d1a9c4f2
Create Date: 2026-12-02 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'c4f8a2d6e1b9'
down_revision: Union[str, None] = 'b3e7d1a9c4f2'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    tipo = sa.Enum("PROPIA", "FEE", "TERCEROS", name="tipoitem")
    tipo.create(op.get_bind(), checkfirst=True)
    op.add_column("presupuesto_items", sa.Column("tipo", tipo, nullable=False, server_default="PROPIA"))
    op.add_column("presupuesto_items", sa.Column("articulo_odoo_id", sa.Integer(), nullable=True))
    op.add_column("presupuesto_items", sa.Column("articulo_nombre", sa.String(200), nullable=True))
    op.add_column("presupuesto_items", sa.Column("proveedor_odoo_id", sa.Integer(), nullable=True))
    op.add_column("presupuesto_items", sa.Column("proveedor_nombre", sa.String(200), nullable=True))
    op.add_column("presupuesto_items", sa.Column("costo_unitario", sa.Numeric(14, 2), nullable=True))


def downgrade() -> None:
    for col in ("costo_unitario", "proveedor_nombre", "proveedor_odoo_id", "articulo_nombre", "articulo_odoo_id", "tipo"):
        op.drop_column("presupuesto_items", col)
    op.execute("DROP TYPE IF EXISTS tipoitem")
