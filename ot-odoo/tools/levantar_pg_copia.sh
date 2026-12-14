#!/usr/bin/env bash
# Postgres LOCAL con la copia de datos reales de la app (la base nueva del 4.3:
# producción al 2026-12-10, migrada y sin lo de Advertys). Decidido con Javier
# 2026-12-14: hasta que todo ande bien, la copia vive acá y no en Neon.
#
# Contenedor "ot-odoo-copia-pg" en 127.0.0.1:15435, volumen propio, Postgres 18
# (igual que Neon). Distinto de ot-odoo-pg (15434), que tiene datos ficticios.
# La clave se genera una vez y queda en ot-odoo/.env.copia-local (ignorado por git)
# junto con la DATABASE_URL que usa tools/servidor_copia.py.
#
# Uso: bash tools/levantar_pg_copia.sh            (idempotente)
#      bash tools/levantar_pg_copia.sh --desde-neon  (copia la base de Neon, solo
#                                                     si la local está vacía)
# Sin --reset a propósito: son datos reales. Para borrarla, a mano:
#   docker rm -f ot-odoo-copia-pg && docker volume rm ot-odoo-copia-pgdata
set -euo pipefail

cd "$(dirname "$0")/.."
NAME="ot-odoo-copia-pg"; VOL="ot-odoo-copia-pgdata"; PORT=15435; DBNAME="ot_copia"
IMAGE="postgres:18"; ENVF=".env.copia-local"

docker info >/dev/null 2>&1 || { echo "Docker no está corriendo"; exit 1; }

if [ ! -f "$ENVF" ]; then
  PW="$(python -c 'import secrets; print(secrets.token_urlsafe(24))')"
  printf 'DATABASE_URL=postgresql+psycopg://postgres:%s@127.0.0.1:%s/%s\n' "$PW" "$PORT" "$DBNAME" > "$ENVF"
  echo "Clave generada en $ENVF"
fi
PW="$(grep '^DATABASE_URL=' "$ENVF" | sed -E 's#.*://postgres:([^@]*)@.*#\1#')"

if ! docker ps -a --format '{{.Names}}' | grep -qx "$NAME"; then
  docker run -d --name "$NAME" -e POSTGRES_PASSWORD="$PW" -e POSTGRES_DB="$DBNAME" \
    -v "$VOL":/var/lib/postgresql -p 127.0.0.1:$PORT:5432 --restart unless-stopped "$IMAGE" >/dev/null
  echo "Contenedor creado"
elif ! docker ps --format '{{.Names}}' | grep -qx "$NAME"; then
  docker start "$NAME" >/dev/null; echo "Contenedor reiniciado"
fi
for _ in $(seq 1 60); do
  docker exec "$NAME" pg_isready -U postgres -d "$DBNAME" >/dev/null 2>&1 && break; sleep 1
done
docker exec "$NAME" pg_isready -U postgres -d "$DBNAME" >/dev/null || { echo "Postgres no arrancó"; exit 1; }
echo "Listo: 127.0.0.1:$PORT/$DBNAME"

if [ "${1:-}" = "--desde-neon" ]; then
  [ -f .env.neon-nueva ] || { echo "Falta .env.neon-nueva"; exit 1; }
  TABLAS="$(docker exec "$NAME" psql -U postgres -d "$DBNAME" -tAc "select count(*) from information_schema.tables where table_schema='public'")"
  [ "$TABLAS" = "0" ] || { echo "La base local ya tiene $TABLAS tablas: no se pisa"; exit 1; }
  export NEON_URL="$(grep '^DATABASE_URL=' .env.neon-nueva | cut -d= -f2- | sed 's#postgresql+psycopg://#postgresql://#')"
  # Dump dentro del mismo contenedor (pg_dump 18) y restore directo, sin archivo intermedio.
  docker exec -e NEON_URL "$NAME" sh -c \
    'pg_dump "$NEON_URL" -Fc --no-owner --no-acl | pg_restore -U postgres -d '"$DBNAME"' --no-owner --no-acl' \
    2>&1 | grep -v "pg_session_jwt" || true
  echo "Copiado desde Neon"
fi
