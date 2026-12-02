"""presupuestos y presupuesto_items + clientes.odoo_partner_id

Revision ID: a1d6f3c9b2e7
Revises: e5b9c3a7d1f2
Create Date: 2026-12-02 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'a1d6f3c9b2e7'
down_revision: Union[str, None] = 'e5b9c3a7d1f2'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("clientes", sa.Column("odoo_partner_id", sa.Integer(), nullable=True))
    op.create_table(
        "presupuestos",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("cliente_id", sa.Integer(), sa.ForeignKey("clientes.id"), nullable=False),
        sa.Column("titulo", sa.String(200), nullable=True),
        sa.Column("notas", sa.Text(), nullable=True),
        sa.Column("estado", sa.Enum("BORRADOR", "EN_ODOO", name="estadopresupuesto"), nullable=False),
        sa.Column("odoo_order_id", sa.Integer(), nullable=True),
        sa.Column("odoo_name", sa.String(40), nullable=True),
        sa.Column("enviado_en", sa.DateTime(timezone=True), nullable=True),
        sa.Column("creado_por_id", sa.Integer(), sa.ForeignKey("usuarios.id"), nullable=True),
        sa.Column("creado_en", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("actualizado_en", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_table(
        "presupuesto_items",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("presupuesto_id", sa.Integer(), sa.ForeignKey("presupuestos.id", ondelete="CASCADE"), nullable=False),
        sa.Column("tarea_id", sa.Integer(), sa.ForeignKey("tareas.id"), nullable=True),
        sa.Column("orden", sa.Integer(), server_default="0", nullable=False),
        sa.Column("descripcion", sa.Text(), nullable=False),
        sa.Column("cantidad", sa.Numeric(12, 2), server_default="1", nullable=False),
        sa.Column("precio_unitario", sa.Numeric(14, 2), server_default="0", nullable=False),
        sa.Column("links_trabajos", sa.Text(), nullable=True),
        sa.UniqueConstraint("tarea_id", name="uq_presupuesto_item_tarea"),
    )


def downgrade() -> None:
    op.drop_table("presupuesto_items")
    op.drop_table("presupuestos")
    op.execute("DROP TYPE IF EXISTS estadopresupuesto")
    op.drop_column("clientes", "odoo_partner_id")
