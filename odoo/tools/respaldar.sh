#!/usr/bin/env bash
# Respaldo de Odoo: base (pg_dump -Fc) + filestore (adjuntos: PDF de facturas,
# certificados de ARCA, logos). Sin el filestore la base restaurada queda con
# adjuntos rotos, así que van siempre los dos juntos.
# Correr parado en odoo/: bash tools/respaldar.sh
# En producción lo corre cron todos los días (ver prod/PUESTA_EN_MARCHA.md).
#
# Variables (odoo/.env):
#   RESPALDO_DIR            carpeta local (default: ~/respaldos-odoo)
#   RESPALDO_DIAS           cuántos días se guardan en el servidor (default: 14)
#   RESPALDO_RCLONE_DESTINO remoto de rclone FUERA del servidor (p.ej. "b2cifrado:aleste-odoo");
#                           si falta, el respaldo queda solo en el servidor y se avisa.
set -euo pipefail
cd "$(dirname "$0")/.."
export MSYS_NO_PATHCONV=1
set -a; . ./.env; set +a

if [ "${ODOO_ENTORNO:-staging}" = prod ]; then
  DB=${ODOO_DB:-aleste}
  compose() { docker compose -f docker-compose.yml -f docker-compose.prod.yml "$@"; }
else
  DB=aleste_staging
  compose() { docker compose "$@"; }
fi
DIR=${RESPALDO_DIR:-$HOME/respaldos-odoo}
DIAS=${RESPALDO_DIAS:-14}
FECHA=$(date +%Y-%m-%d_%H%M)
mkdir -p "$DIR"
umask 077   # trae datos de clientes y proveedores

DUMP="$DIR/${DB}_${FECHA}.dump"
FS="$DIR/${DB}_${FECHA}_filestore.tgz"
compose exec -T db pg_dump -U odoo -Fc "$DB" > "$DUMP.tmp" && mv "$DUMP.tmp" "$DUMP"
compose exec -T odoo sh -c "test -d /var/lib/odoo/filestore/$DB && tar -C /var/lib/odoo/filestore -czf - $DB" > "$FS.tmp" \
  && mv "$FS.tmp" "$FS"
(cd "$DIR" && sha256sum "$(basename "$DUMP")" "$(basename "$FS")" > "${DB}_${FECHA}.sha256")
echo "Respaldo: $DUMP ($(du -h "$DUMP" | cut -f1)) + $FS ($(du -h "$FS" | cut -f1))"

if [ -n "${RESPALDO_RCLONE_DESTINO:-}" ]; then
  rclone copy "$DIR" "$RESPALDO_RCLONE_DESTINO" --include "${DB}_${FECHA}*"
  echo "Copiado a $RESPALDO_RCLONE_DESTINO"
else
  echo "AVISO: sin RESPALDO_RCLONE_DESTINO el respaldo queda solo en este servidor." >&2
fi

find "$DIR" -maxdepth 1 -name "${DB}_*" -mtime +"$DIAS" -delete
