#!/usr/bin/env bash
# Crea la base (si no existe) e instala los módulos.
# Idempotente: si la base ya existe, solo instala/actualiza lo que falte.
# Correr parado en odoo/: bash tools/instalar.sh
# Staging (default): base aleste_staging, docker-compose.yml solo.
# Producción (plan 4.4): ODOO_ENTORNO=prod en odoo/.env del servidor; usa
# config/odoo.prod.conf.example y docker-compose.prod.yml encima, base ODOO_DB
# (default "aleste"), y fija web.base.url a https://ODOO_DOMINIO. Ver prod/PUESTA_EN_MARCHA.md.
set -euo pipefail
cd "$(dirname "$0")/.."
export MSYS_NO_PATHCONV=1   # Git Bash en Windows: no traducir /etc/odoo

MODULOS=purchase,sale,sale_margin,l10n_ar,l10n_ar_withholding,l10n_ar_purchase,l10n_ar_ux,l10n_ar_fiscal_ws,account_payment_pro,account_payment_pro_receiptbook,l10n_ar_payment_bundle,aleste_presupuesto,aleste_login,aleste_retenciones

# 1. Secretos locales (odoo/.env, no versionado): se genera cada uno que falte, una
# sola vez (en producción el .env se arranca a mano con ODOO_ENTORNO, ODOO_DOMINIO y
# ALESTE_APP_URL, y esto completa el resto).
touch .env
secreto() {  # secreto VARIABLE BYTES [aviso]
  grep -q "^$1=" .env && return 0
  printf '%s=%s\n' "$1" "$(openssl rand -hex "$2")" >> .env
  echo "Agregado $1 a odoo/.env${3:+: $3}"
}
grep -q '^ODOO_ADMIN_USER=' .env || echo 'ODOO_ADMIN_USER=admin' >> .env
secreto ODOO_ADMIN_PASSWD 18 "contraseña maestra"
secreto ODOO_ADMIN_PASSWORD 18 "clave del usuario admin de la base"
# Ingreso unificado con la app OT (mismo valor en SSO_ODOO_SECRET de la app).
secreto ALESTE_SSO_SECRET 32 "copiarlo a SSO_ODOO_SECRET de la app OT"
set -a; . ./.env; set +a

ENTORNO=${ODOO_ENTORNO:-staging}
if [ "$ENTORNO" = prod ]; then
  : "${ODOO_DOMINIO:?falta ODOO_DOMINIO en odoo/.env (p.ej. odoo.aleste.ar)}"
  : "${ALESTE_APP_URL:?falta ALESTE_APP_URL en odoo/.env (URL pública de la app OT)}"
  secreto ODOO_DB_PASSWORD 24 "clave de Postgres"
  set -a; . ./.env; set +a
  DB=${ODOO_DB:-aleste}
  PLANTILLA=config/odoo.prod.conf.example
  compose() { docker compose -f docker-compose.yml -f docker-compose.prod.yml "$@"; }
else
  DB=aleste_staging
  PLANTILLA=config/odoo.conf.example
  compose() { docker compose "$@"; }
fi
echo "Entorno: $ENTORNO, base: $DB"

# 2. config/odoo.conf a partir de la plantilla (no versionado).
sed -e "s|__ADMIN_PASSWD__|$ODOO_ADMIN_PASSWD|" -e "s|__DB_PASSWORD__|${ODOO_DB_PASSWORD:-}|" -e "s|__DB__|$DB|g" \
  "$PLANTILLA" > config/odoo.conf

# 3. vendor/ al día con versiones.lock.
bash tools/clonar_vendor.sh

# SOLO_PREPARAR=1: deja .env, config y vendor listos y no crea la base. Es el primer
# paso para restaurar un respaldo en un servidor nuevo (ver prod/PUESTA_EN_MARCHA.md).
if [ "${SOLO_PREPARAR:-}" = 1 ]; then
  echo "Preparado (sin base). Siguiente: compose up -d db (solo db) y tools/restaurar.sh"
  exit 0
fi

# 4. Base + módulos, con el servidor parado.
compose up -d db
compose stop odoo >/dev/null 2>&1 || true
until compose exec -T db pg_isready -U odoo -q; do sleep 1; done
existe=$(compose exec -T db psql -U odoo -d postgres -tAc "select 1 from pg_database where datname='$DB'" || true)
if [ "$existe" != "1" ]; then
  echo "Creando base $DB (es_AR, Argentina)..."
  compose run --rm --no-deps --entrypoint odoo odoo db -c /etc/odoo/odoo.conf init "$DB" \
    --language es_AR --country AR --username "$ODOO_ADMIN_USER" --password "$ODOO_ADMIN_PASSWORD"
fi
echo "Instalando módulos: $MODULOS"
compose run --rm --no-deps --entrypoint odoo odoo server -c /etc/odoo/odoo.conf -d "$DB" -i "$MODULOS" -u aleste_presupuesto,aleste_login,aleste_retenciones --stop-after-init

if [ "$ENTORNO" = prod ]; then
  # Links de mails, PDF y portal con la dirección pública; "freeze" evita que el
  # primer admin que entre por otra dirección la pise.
  compose run --rm --no-deps -T --entrypoint odoo odoo shell -c /etc/odoo/odoo.conf -d "$DB" --no-http <<PYEOF
icp = env['ir.config_parameter'].sudo()
icp.set_param('web.base.url', 'https://$ODOO_DOMINIO')
icp.set_param('web.base.url.freeze', 'True')
env.cr.commit()
PYEOF
  compose up -d odoo caddy
  echo "Listo: https://$ODOO_DOMINIO  (admin con clave: /web/login?manual=1; datos en odoo/.env)"
else
  compose up -d odoo
  echo "Listo: http://localhost:8069  (usuario y contraseña en odoo/.env)"
fi
