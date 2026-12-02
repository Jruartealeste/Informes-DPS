"""quita lo de Advertys: estimados, OT de sistema, pedidos de alta, sync y catálogos

Decidido con Javier 2026-12-02 (copia ot-odoo): Odoo reemplaza a Advertys, así
que ya no hay Estimados de Costo, OT de sistema, pedidos de alta ni espejos de
datos de Advertys. La OT interna se queda (guía de trabajo del equipo).

IRREVERSIBLE: borra esas tablas y columnas con sus datos. Antes de correrla en
una base con datos reales, resguardar lo que haga falta.

Revision ID: b3e7d1a9c4f2
Revises: a1d6f3c9b2e7
Create Date: 2026-12-02 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op


# revision identifiers, used by Alembic.
revision: str = 'b3e7d1a9c4f2'
down_revision: Union[str, None] = 'a1d6f3c9b2e7'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Columnas que apuntaban a lo que se borra (el DROP COLUMN se lleva sus FK e índices).
    op.execute("ALTER TABLE tareas DROP COLUMN IF EXISTS estimado_id")
    op.execute("ALTER TABLE tareas DROP COLUMN IF EXISTS es_desdoblada")
    op.execute("ALTER TABLE ot_interna DROP COLUMN IF EXISTS numero_ot_advertys")
    op.execute("ALTER TABLE ot_interna DROP COLUMN IF EXISTS solicitud_alta_id")
    for tabla in (
        "estimados",
        "solicitudes_alta_estimado",
        "solicitudes_alta_ot",
        "cliente_anunciantes",
        "ordenes_trabajo_espejo",
        "productos_advertys",
        "sync_log",
    ):
        op.execute(f"DROP TABLE IF EXISTS {tabla} CASCADE")
    for tipo in ("estadoestimado", "estadosolicitudaltaot", "estadosolicitudaltaestimado"):
        op.execute(f"DROP TYPE IF EXISTS {tipo}")


def downgrade() -> None:
    raise NotImplementedError("Migración irreversible: restaurar desde un backup.")
