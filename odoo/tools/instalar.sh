#!/usr/bin/env bash
# Crea la base aleste_staging (si no existe) e instala los módulos.
# Idempotente: si la base ya existe, solo instala/actualiza lo que falte.
# Correr parado en odoo/: bash tools/instalar.sh
set -euo pipefail
cd "$(dirname "$0")/.."
export MSYS_NO_PATHCONV=1   # Git Bash en Windows: no traducir /etc/odoo

DB=aleste_staging
MODULOS=purchase,sale,sale_margin,l10n_ar,l10n_ar_withholding,l10n_ar_purchase,l10n_ar_ux,l10n_ar_fiscal_ws,account_payment_pro,account_payment_pro_receiptbook,l10n_ar_payment_bundle,aleste_presupuesto,aleste_login,aleste_retenciones

# 1. Secretos locales (odoo/.env, no versionado). Se generan una sola vez.
if [ ! -f .env ]; then
  gen() { python -c "import secrets; print(secrets.token_urlsafe(18))"; }
  printf 'ODOO_ADMIN_PASSWD=%s\nODOO_ADMIN_USER=admin\nODOO_ADMIN_PASSWORD=%s\n' "$(gen)" "$(gen)" > .env
  echo "Generado odoo/.env (contraseña maestra + usuario admin de la base)"
fi
# Secreto del ingreso unificado con la app OT (mismo valor en SSO_ODOO_SECRET de la app).
if ! grep -q '^ALESTE_SSO_SECRET=' .env; then
  printf 'ALESTE_SSO_SECRET=%s
' "$(python -c "import secrets; print(secrets.token_hex(32))")" >> .env
  echo "Agregado ALESTE_SSO_SECRET a odoo/.env: copiarlo a SSO_ODOO_SECRET de la app OT"
fi
set -a; . ./.env; set +a

# 2. config/odoo.conf a partir de la plantilla.
sed "s|__ADMIN_PASSWD__|$ODOO_ADMIN_PASSWD|" config/odoo.conf.example > config/odoo.conf

# 3. vendor/ al día con versiones.lock.
bash tools/clonar_vendor.sh

# 4. Base + módulos, con el servidor parado.
docker compose up -d db
docker compose stop odoo >/dev/null 2>&1 || true
until docker compose exec -T db pg_isready -U odoo -q; do sleep 1; done
existe=$(docker compose exec -T db psql -U odoo -d postgres -tAc "select 1 from pg_database where datname='$DB'" || true)
if [ "$existe" != "1" ]; then
  echo "Creando base $DB (es_AR, Argentina)..."
  docker compose run --rm --no-deps --entrypoint odoo odoo db -c /etc/odoo/odoo.conf init "$DB" \
    --language es_AR --country AR --username "$ODOO_ADMIN_USER" --password "$ODOO_ADMIN_PASSWORD"
fi
echo "Instalando módulos: $MODULOS"
docker compose run --rm --no-deps --entrypoint odoo odoo server -c /etc/odoo/odoo.conf -d "$DB" -i "$MODULOS" -u aleste_presupuesto,aleste_login,aleste_retenciones --stop-after-init

docker compose up -d odoo
echo "Listo: http://localhost:8069  (usuario y contraseña en odoo/.env)"
