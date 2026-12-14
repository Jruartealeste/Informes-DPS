#!/usr/bin/env bash
# Restaura un respaldo de tools/respaldar.sh en una base NUEVA (nunca pisa una
# que exista) y comprueba que estén todos los archivos del filestore.
# Correr parado en odoo/:
#   bash tools/restaurar.sh <archivo.dump> <archivo_filestore.tgz> <base_destino>
# - Prueba de restauración (hacerla cada tanto): base_destino = otro nombre, p.ej.
#   aleste_prueba_restore; después borrarla (no la sirve: dbfilter solo deja la oficial).
# - Desastre en un servidor nuevo (con el .env de producción guardado): SOLO_PREPARAR=1
#   bash tools/instalar.sh -> compose up -d db (SOLO db: Odoo, con db_name fijo, crearía
#   una base vacía con ese nombre al arrancar) -> restaurar con base_destino = ODOO_DB
#   -> bash tools/instalar.sh (ve la base, solo actualiza módulos y levanta Caddy).
set -euo pipefail
cd "$(dirname "$0")/.."
export MSYS_NO_PATHCONV=1
[ $# -eq 3 ] || { echo "uso: bash tools/restaurar.sh <dump> <filestore.tgz> <base_destino>" >&2; exit 2; }
DUMP=$1; FS=$2; DEST=$3
[[ "$DEST" =~ ^[a-z0-9_]+$ ]] || { echo "base_destino inválida: $DEST" >&2; exit 2; }
set -a; . ./.env; set +a
if [ "${ODOO_ENTORNO:-staging}" = prod ]; then
  compose() { docker compose -f docker-compose.yml -f docker-compose.prod.yml "$@"; }
else
  compose() { docker compose "$@"; }
fi

# Comandos sobre el volumen de Odoo sin depender de que el servidor esté levantado.
en_odoo() { compose run --rm --no-deps -T --entrypoint sh odoo "$@"; }

if [ "$(compose exec -T db psql -U odoo -d postgres -tAc "select 1 from pg_database where datname='$DEST'")" = 1 ]; then
  echo "La base $DEST ya existe: no se pisa. Elegí otro nombre o borrala a mano." >&2; exit 1
fi
ORIGEN=$(tar -tzf "$FS" | cut -d/ -f1 | sort -u)   # nombre de la base respaldada (sin head: con pipefail corta tar)
[[ "$ORIGEN" =~ ^[a-z0-9_]+$ ]] || { echo "El filestore no trae una sola carpeta de base: $ORIGEN" >&2; exit 1; }

compose exec -T db createdb -U odoo -O odoo "$DEST"
compose exec -T db pg_restore -U odoo --no-owner -d "$DEST" < "$DUMP"
en_odoo -c "mkdir -p /var/lib/odoo/filestore && rm -rf /tmp/restaurar && mkdir -p /tmp/restaurar && tar -xzf - -C /tmp/restaurar \
  && mv /tmp/restaurar/$ORIGEN /var/lib/odoo/filestore/$DEST && rm -rf /tmp/restaurar" < "$FS"

q() { compose exec -T db psql -U odoo -d "$DEST" -tAc "$1"; }
echo "Restaurada $DEST: $(q "select count(*) from res_partner") contactos, $(q "select count(*) from account_move") asientos, $(q "select count(*) from sale_order") presupuestos."
faltan=$(q "select distinct store_fname from ir_attachment where store_fname is not null" \
  | en_odoo -c "while read -r f; do [ -f /var/lib/odoo/filestore/$DEST/\$f ] || echo \$f; done" | wc -l)
total=$(q "select count(distinct store_fname) from ir_attachment where store_fname is not null")
echo "Adjuntos: $total en la base, $faltan sin archivo."
[ "$faltan" -eq 0 ] || { echo "FALTAN ARCHIVOS DEL FILESTORE" >&2; exit 1; }
