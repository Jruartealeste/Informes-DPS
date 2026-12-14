# Odoo de producción en un VPS propio (plan 4.4)

Decidido con Javier el 2026-12-14: servidor Linux propio con el mismo Docker de staging
(misma imagen y mismo `versiones.lock`), Caddy delante para HTTPS y un subdominio de
`aleste.ar`. Descartados: Odoo Online y Odoo.sh (exigen Enterprise o no aceptan los módulos
de ADHOC y `aleste_*`), el hosting de ADHOC y la PC de Javier con un túnel.

**Base nueva y limpia, no una copia de staging**: staging tiene pedidos de prueba con
`aleste_ref` (`OT-APP-1`, `NEON-…`, `COPIA-…`) que el primer presupuesto real reusaría (ver
el riesgo del 4.3 en `docs/plan-odoo-ot.md`), facturas de prueba y proveedores con CUIT
ficticio. El certificado de ARCA tampoco se copia: el CSR de `branding/` es de
homologación; producción necesita el suyo (1.4).

## Lo que hace Javier (Claude no compra ni crea cuentas)

1. **Contratar el VPS**: Ubuntu 24.04 LTS, **2 vCPU / 4 GB de RAM / 60 GB de disco** como
   mínimo, región **São Paulo** (la más cerca de Neon `sa-east-1` y de Vercel `gru1`). Sirve
   cualquier proveedor que tenga esa región (por ejemplo AWS Lightsail, Vultr, Google
   Cloud, Oracle Cloud); comparar precio y si incluyen snapshots. Al crearlo, cargar **solo
   una clave SSH** (sin acceso por contraseña).
2. **DNS**: en quien maneje el DNS de `aleste.ar`, un registro **A** `odoo` (o el nombre que
   elijas) apuntando a la IP del servidor. Caddy no saca el certificado hasta que resuelva.
3. **Destino del respaldo fuera del servidor**: un bucket (Backblaze B2, Cloudflare R2, S3
   o Google Drive) para `rclone`, idealmente con un remoto `crypt` encima (el respaldo trae
   datos de clientes y proveedores). Sin esto el respaldo vive en el mismo disco que la base.

## Puesta en marcha (Claude por SSH, con Javier)

```bash
# 1. Servidor: usuario sin root, firewall, Docker
adduser --disabled-password aleste && usermod -aG sudo,docker aleste   # (docker después del paso de Docker)
ufw default deny incoming && ufw allow OpenSSH && ufw allow 80/tcp && ufw allow 443 && ufw enable
# /etc/ssh/sshd_config: PasswordAuthentication no, PermitRootLogin prohibit-password
apt install -y unattended-upgrades rclone
# Docker Engine + plugin compose desde el repo oficial de Docker (docs.docker.com/engine/install/ubuntu)

# 2. Código: solo odoo/, sin vendor/ ni .env (desde la PC, en la raíz del repo).
#    git archive manda lo commiteado: lo que no esté en un commit no llega al servidor.
git archive HEAD odoo | ssh aleste@<ip> 'mkdir -p ~/aleste && tar -x -C ~/aleste'

# 3. .env del servidor (en ~/aleste/odoo; el resto de las claves lo genera instalar.sh)
cat > .env <<'EOF'
ODOO_ENTORNO=prod
ODOO_DB=aleste
ODOO_DOMINIO=odoo.aleste.ar
ALESTE_APP_URL=https://<url-de-la-app-ot-en-vercel>
RESPALDO_DIR=/home/aleste/respaldos-odoo
RESPALDO_RCLONE_DESTINO=<remoto>:<carpeta>
EOF
chmod 600 .env

# 4. Instalar: clona vendor/, crea la base, instala módulos, fija web.base.url y levanta Caddy
bash tools/instalar.sh
```

Después de instalar:

- **Guardar el `.env` del servidor ENTERO en el gestor de claves de Javier.** Trae la
  contraseña maestra, la del admin, la de Postgres y `ALESTE_SSO_SECRET` (= `SSO_ODOO_SECRET`
  de la app en Vercel). Sin él, un respaldo no alcanza para recuperar el servidor; si se
  pierde el secreto del SSO, generar uno nuevo y cambiarlo en los dos lados.
- Entrar como admin en `https://<dominio>/web/login?manual=1`.
- Compañía: CUIT, responsabilidad, domicilio y logo (como en staging, 1.3); idioma es_AR.
- Ajustes > Técnico > Acciones de URL: el menú "App OT" con la URL real de la app.
- `cargar_cuentas_agencia.py` (4.4b), `cargar_retenciones_ganancias.py` (4.5b) y el
  usuario `integracion-app-ot` con su key (4.4c). **Hoy no están listos para producción**:
  tienen `http://127.0.0.1:8069` fijo en el código, leen la key de staging de `odoo/.env` de
  la PC y `crear_usuario_integracion.py` además `aleste_staging` y docker compose local.
  Adaptarlos es parte de 4.4b/4.4c. **Ojo con el túnel SSH**: a través de un túnel,
  producción ES localhost, así que el guardarraíl "solo localhost" de todos los scripts
  (incluidos `probar_*` y `cargar_datos_staging.py`, que crean datos y CUIT ficticios) deja
  pasar. Si se usa un túnel: staging apagado en la PC (`docker compose down` en `odoo/`),
  `ssh -o ExitOnForwardFailure=yes -L 8069:127.0.0.1:8069 aleste@<ip>` (sin esa opción, si
  el puerto está ocupado ssh sigue igual y los scripts le pegan a staging creyendo que es
  producción), y nunca esos dos scripts.
- App OT (Vercel, 4.2): `ODOO_URL=https://<dominio>`, `ODOO_HOSTS_PERMITIDOS=<dominio>`,
  `ODOO_API_KEY` = la del usuario técnico, `SSO_ODOO_SECRET` = `ALESTE_SSO_SECRET` del
  `.env` del servidor. Sin `ODOO_HOSTS_PERMITIDOS` la app se niega a hablar con Odoo.

## Respaldo

- `mkdir -p ~/respaldos-odoo` y `crontab -e` del usuario `aleste`:
  `30 3 * * * cd ~/aleste/odoo && bash tools/respaldar.sh >> ~/respaldos-odoo/respaldo.log 2>&1`
- Un cron que falla no avisa: mirar cada tanto la fecha del último respaldo en el remoto
  (`rclone lsl <remoto>:<carpeta> | sort -k2,3 | tail -2`) y el final de `respaldo.log`.
- Base (`pg_dump -Fc`) + filestore (PDF de facturas, certificados de ARCA) en cada corrida,
  14 días en el servidor y copia al remoto de rclone. Sin filestore, la base restaurada
  queda con adjuntos rotos.
- **Probar la restauración** al instalar y después cada tanto (una vez por mes, por ejemplo):
  `bash tools/restaurar.sh <dump> <filestore.tgz> aleste_prueba_restore`. El script restaura
  en una base nueva y comprueba que no falte ningún archivo. Después borrar esa base.
- **Recuperar en un servidor nuevo** (probado 2026-12-14 en una simulación local, sobre
  volúmenes vacíos, con entrada del admin por HTTPS): preparar el servidor como arriba, poner
  el `.env` guardado, y
  ```bash
  SOLO_PREPARAR=1 bash tools/instalar.sh     # config, vendor; no crea base
  docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d db   # SOLO db
  bash tools/restaurar.sh <dump> <filestore.tgz> aleste
  bash tools/instalar.sh                     # ve la base: solo -u, base.url y Caddy
  ```
  No levantar `odoo` antes de restaurar: con `db_name` fijo crea una base vacía con ese
  nombre al arrancar y la restauración se niega a pisarla.
- Snapshots del proveedor: suman, pero no reemplazan esto (viven en la misma cuenta).

## Seguridad

- Lo único abierto a internet: 22 (SSH con clave), 80 y 443 (Caddy). Odoo (8069/8072) y
  Postgres no publican puertos fuera del servidor.
- `list_db = False` + `dbfilter` + Caddy devuelve 404 en `/web/database/*`: el
  administrador de bases no existe desde afuera. La contraseña maestra igual es propia de
  producción (la genera `instalar.sh`), no la de staging.
- Con clave solo entra el admin (`aleste_login`); el resto entra por la app OT.

## Actualizar (correcciones de ADHOC, módulos `aleste_*`)

Primero en staging (ver "Política de versiones" en `odoo/CLAUDE.md`). En el servidor:
respaldo → `git archive` de nuevo → `bash tools/instalar.sh` (hace `-u` de los
`aleste_*`; para un módulo de ADHOC, `-u` a mano) → `compose restart odoo`.
