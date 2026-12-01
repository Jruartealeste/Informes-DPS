# odoo/ — ERP contable (Odoo 19 Community + localización ADHOC)

Tercer subproyecto hermano de `informes/` y `ot/`. Objetivo a largo plazo
(decidido con Javier 2026-12-01): **reemplazar a Advertys** como sistema
contable/fiscal de ALESTE ADS S.A., conectado a la app `ot/`.

## Estado actual

Solo **staging local** (Docker en la máquina de Javier). Nada en
producción, ningún dato real cargado. Advertys sigue siendo el sistema
oficial y nada de acá lo toca.

## Reparto de responsabilidades

- **Odoo** = lo contable y fiscal: proveedores, órdenes de compra,
  facturas de compra y venta, órdenes de pago, retenciones, factura
  electrónica ARCA, libros.
- **App `ot/`** = lo específico de agencia, que Odoo no tiene: OT,
  estimados de costo, tareas, órdenes de publicidad, lógica de Medios
  bruto/neto.
- **Contabilidad operativa** = cada OT es una **cuenta analítica** en
  Odoo; facturas y compras se imputan a su OT, y la rentabilidad por
  OT/cliente sale de Odoo.
- Orden de migración, de menor a mayor riesgo: compras y pagos →
  facturación de producción → Medios (lo más específico de Advertys, va
  último). Corte de libros en el inicio de un período (idealmente
  ejercicio), con un tiempo de carga en paralelo antes. Fecha de cierre de
  ejercicio de Aleste: **a confirmar con Javier**.

## Política de versiones (decidida 2026-12-01)

- **Versión mayor fija: 19.0.** No se migra a 20/21 salvo decisión
  explícita (cada salto mayor es una migración de datos; Community no tiene
  herramienta oficial, existe OpenUpgrade de OCA). Odoo mantiene las
  últimas 3 versiones → la 19 tiene soporte hasta ~2028 (salida de la 22).
- **Todo fijado a commit exacto** en `versiones.lock` (repos de ADHOC) y
  tag fechado de la imagen Docker de Odoo en `docker-compose.yml`. Nada se
  actualiza solo.
- **Nunca editar el código de Odoo ni de ADHOC.** Lo propio va en módulos
  propios en `addons/` (prefijo `aleste_`). Si algún día hay que parchear
  algo de terceros, el parche vive como archivo `.patch` versionado acá,
  no como edición directa en `vendor/` (que no se versiona y se pisa al
  re-clonar).
- **Las correcciones dentro de la rama 19.0 se traen a mano**, cada uno o
  dos meses o cuando ARCA cambie algo: actualizar el sha en
  `versiones.lock` → `tools/clonar_vendor.sh` → `-u` de los módulos en
  staging → probar el circuito → recién ahí producción. Congelar del todo
  no es opción: los cambios fiscales de ARCA (WS de factura electrónica,
  padrones, alícuotas, retenciones) llegan por estas correcciones.

## Por qué 19.0 y no 20.0 (relevado 2026-12-01)

Las dos ramas existen en todos los repos de ADHOC, pero en 20.0 los
módulos están recién portados (`20.0.1.0.0` contra p.ej.
`19.0.3.5.0` en `account_payment_pro`) y `l10n_ar_fiscal_ws` (factura
electrónica) figura `installable: False`.

## Community vs Enterprise — ojo

`l10n_ar_edi` (factura electrónica de Odoo S.A.) es **Enterprise**, no
está en Community. En Community, Odoo core trae solo `l10n_ar`,
`l10n_ar_withholding`, `l10n_ar_pos`, `l10n_ar_stock`,
`l10n_ar_website_sale`. La factura electrónica la resuelve ADHOC con
`l10n_ar_fiscal_ws` (repo `odoo-argentina-ce`), que ya no usa pyafipws
(cliente SOAP propio con zeep, sin dependencias fuera de las de Odoo).

## Repos y módulos

Repos de ADHOC (todos rama 19.0, commits en `versiones.lock`):

| Repo | Módulos que usamos |
|---|---|
| `odoo-argentina` | `l10n_ar_purchase`, `l10n_ar_ux`, `l10n_ar_tax` |
| `odoo-argentina-ce` | `l10n_ar_fiscal_ws` |
| `account-payment` | `account_payment_pro`, `account_payment_pro_receiptbook`, `l10n_ar_payment_bundle` |
| `account-financial-tools` | `account_ux`, `account_internal_transfer` (dependencias) |
| `account-invoicing` | `account_background_post` (dependencia de `account_ux`) |

Módulos a instalar (raíz; el resto entra por dependencia): `purchase`,
`l10n_ar`, `l10n_ar_withholding`, `l10n_ar_purchase`, `l10n_ar_ux`,
`l10n_ar_fiscal_ws`, `account_payment_pro`,
`account_payment_pro_receiptbook`, `l10n_ar_payment_bundle`. Si se suma un
módulo nuevo, revisar sus `depends` recursivamente — pueden aparecer más
repos de `ingadhoc` (así apareció `account-invoicing`).

## Integración con `ot/`

- `ot/` habla con Odoo **solo por HTTP**, con la API **JSON-2** de Odoo 19
  (`POST /json/2/<modelo>/<método>`, header `Authorization: bearer <api
  key>`). No usar XML-RPC/JSON-RPC: están marcadas obsoletas en 19.
- Usuario técnico en Odoo con API key y permisos mínimos.
- Toda la comunicación vive en un único módulo de la app (p.ej.
  `ot/app/odoo_client.py`), no repartida por routers.
- Cada documento creado desde la app guarda el ID de la app en Odoo
  (campo propio vía módulo `aleste_integracion`) para que un reintento no
  duplique.
- Fuente de verdad por dato: a definir antes de programar la integración
  (proveedores, OC, pagos).

## Staging local

```
odoo/
├── CLAUDE.md
├── versiones.lock         # repo + sha fijo de cada repo de ADHOC
├── docker-compose.yml     # odoo:19.0-<fecha> + postgres:16, solo 127.0.0.1
├── config/odoo.conf       # addons_path apuntando a vendor/ y addons/
├── tools/
│   ├── clonar_vendor.sh   # clona/actualiza vendor/ según versiones.lock
│   └── instalar.sh        # crea la base y instala los módulos
├── addons/                # módulos propios (aleste_*), versionados
└── vendor/                # repos de ADHOC clonados (NO versionado)
```

Comandos (parado en `odoo/`, Git Bash):

```bash
bash tools/clonar_vendor.sh     # primera vez o tras cambiar versiones.lock
docker compose up -d            # http://localhost:8069
bash tools/instalar.sh          # crea la base aleste_staging e instala
docker compose down             # parar (los datos quedan en volúmenes)
docker compose down -v          # borrar TODO (base incluida)
```

- Contraseña maestra (`admin_passwd`) y la del usuario admin de la base
  viven en `odoo/.env` (no versionado), generadas en el primer
  `instalar.sh`.
- Postgres no expone puerto al host; Odoo solo escucha en `127.0.0.1`.
- Datos de la empresa (CUIT, responsabilidad frente a ARCA) quedan
  **a completar a mano** en Ajustes → Compañías.
- Próximo paso tras levantar: probar a mano proveedor → OC → factura de
  compra → orden de pago con retenciones (punto 6 del research). Si el
  circuito no cierra, no seguir con la integración.
