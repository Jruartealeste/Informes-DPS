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
- **Datos de prueba** (2026-12-01): `python tools/cargar_datos_staging.py`
  (idempotente, solo localhost, por la API JSON-2). Lee
  `informes/advertys.db` en solo lectura y carga: clientes 2026 con CUIT
  real, los proveedores más usados en OC de producción con **CUIT
  FICTICIO** (prefijo 99, dígito verificador válido; responsabilidad
  supuesta: sociedades RI, personas Monotributo — marcados en Referencia
  `ADV-PROV …` y en notas), rubros de producción como productos de
  servicio, plan analítico "Órdenes de Trabajo" (una cuenta por OT abierta,
  código = número de OT) y las últimas 5 OC de producción en borrador,
  imputadas a su OT. Activa "Contabilidad analítica" en Ajustes (sin eso
  la API da 403 en `account.analytic.plan`).
- **API key**: `ODOO_API_KEY` en `odoo/.env`, del usuario admin, scope
  `rpc`, vence a los 90 días (2027-03-01). Para la integración real, crear
  un usuario técnico con permisos mínimos y su propia key.
- **Circuito de compras probado (2026-12-01), por API, cierra de punta a
  punta:** OC → `button_confirm` → `action_create_invoice` (Factura A
  elegida sola por ser proveedor RI) → número de documento + fecha →
  `action_post` → `account.payment` con `to_pay_move_line_ids` (orden de
  pago de `account_payment_pro`) → `action_post`. Ejemplos en la base:
  RABBIONE (FA-A 00003-00001842, $ 72.140,20, OP-X 0001-00000001, sin
  retención por estar bajo el mínimo no sujeto) y DC Power SRL
  (FA-A 00002-00000517, $ 605.000,00, OP-X 0001-00000002, retención
  Ganancias $ 8.656,60 = 2% × (500.000 − 67.170), certificado
  2026-00000001). El gasto queda imputado a la cuenta analítica de la OT.
- **Retenciones (cómo funcionan en ADHOC):** salen de una posición fiscal
  con `l10n_ar_tax_ids` tipo `withholding`; la del pago se elige por la
  responsabilidad AFIP del proveedor (`l10n_ar_afip_responsibility_type_ids`
  — sin eso no se autoaplica). Por API los onchange no corren: hay que
  re-escribir `partner_id` para que calcule y fijar `amount` = a pagar −
  retenciones. Cada pago crea la línea de retención aunque dé $ 0.
- **Pendientes de configuración detectados en la prueba:**
  - Régimen de Ganancias por concepto (78 bienes, 94 servicios, 116
    honorarios, etc.): hoy todo cae en 94. Se configura por proveedor
    (`l10n_ar.partner.tax`) o con más posiciones fiscales.
  - **Aleste es agente de retención solo de Ganancias** (confirmado por
    Javier 2026-12-01): en los pagos a proveedores no se configuran
    retenciones de IVA ni de IIBB. Las retenciones de IIBB/IVA/SUSS que
    trae el plan son las que nos practican los clientes al cobrar (van en
    los recibos, no en las órdenes de pago).
  - Cuenta de gasto: las compras caen en "Purchase of merchandise";
    definir cuentas de costo de servicios por categoría de producto.
  - El plan de cuentas quedó en inglés pese a la base en es_AR — cargar
    traducciones de l10n_ar.
  - ~~CUIT de la compañía sin cargar~~: cargado 2026-12-03 desde la constancia
    ARCA (CUIT 30-71128995-6, RI, Roca 3057 Dpto 201, Mar del Plata, Buenos
    Aires 7600; actividad 731009; agente de retención SICORE Ganancias 94;
    **cierre de ejercicio: 30 de junio**). Falta para la factura electrónica:
    certificado digital y clave de ARCA (WS de homologación) en
    `l10n_ar_fiscal_ws`, puntos de venta y fecha de inicio de actividades.
- Próximo paso tras levantar: probar a mano proveedor → OC → factura de
  compra → orden de pago con retenciones (punto 6 del research). Si el
  circuito no cierra, no seguir con la integración.

## Presupuestos desde la app OT (2026-12-02)

- Módulo propio **`addons/aleste_presupuesto`** (depende de `sale`, instalado
  por `tools/instalar.sh`): agrega `sale.order.aleste_ref` (ID del presupuesto
  en la app, **único**, para reintentos sin duplicar) y
  `sale.order.line.aleste_links_trabajos` (links a los trabajos, uno por
  línea; se ven en la lista de líneas y salen **clickeables en el PDF** del
  presupuesto, heredando `sale.report_saleorder_document`).
- Producto genérico `SRV-AGENCIA` ("Servicios de agencia", con IVA 21% de
  venta) lo crea `tools/cargar_datos_staging.py`; la app arma todas las líneas
  con él.
- El Google Sheet de items del Estimado **no se usa más**: los items viven en
  el presupuesto.
- Probado de punta a punta: 3 tareas de la app -> S00004 en Odoo (borrador),
  $ 875.000,50 + IVA 21% = $ 1.058.750,61, links en el PDF, link `javascript:`
  descartado por la app.
- Pendiente: confirmar el presupuesto en Odoo (pasa a pedido de venta) y de
  ahí a factura de venta con factura electrónica (necesita CUIT de la compañía
  y `l10n_ar_fiscal_ws` configurado).
- 2026-12-02: la app `ot-odoo` ya no tiene Estimados, OT de sistema ni la cola
  de Facturación de Advertys; las OT internas siguen como guía interna del
  equipo. **Consecuencia para la contabilidad operativa**: las cuentas
  analíticas de Odoo hoy son una por OT de Advertys (cargadas por
  `tools/cargar_datos_staging.py` desde `informes/advertys.db`); con el
  reemplazo hay que decidir contra qué se imputa (presupuesto, OT interna u
  otro agrupador).

## Tarifario, tipos de ítem y margen (2026-12-02)

- **Tarifario** = productos de servicio de la categoría **"Tarifario"** (precio
  de lista sin IVA). La app los lista por la API y el precio se puede modificar
  en cada presupuesto. Se carga con `python tools/cargar_tarifario.py
  archivo.csv|.xlsx` (columnas `codigo` opcional, `articulo`, `precio`;
  idempotente: actualiza nombre y precio por código). `--ejemplo` crea 3
  artículos de muestra (`TAR-EJ-00x`, **precios inventados, no reales**).
  **2026-12-03: cargado el tarifario real** (Google Sheet "TARIFARIO", hoja
  "1. TARIFARIO 10/2026", 82 artículos nombrados "Categoría - Ítem"; el sheet usa
  formato US `182,113.00`; su columna "Costo (ARS)" es en realidad el PRECIO de
  venta sin IVA, confirmado por Javier; se pasó a CSV con punto decimal antes de cargar). Quedaron
  afuera las 4 filas de OTROS (Varios, Honorarios, Radio, Producción Video: precio 0 o
  con multiplicador). Los `TAR-EJ-00x` de ejemplo siguen en la base. El código sale
  del nombre (`slug`, ahora hasta 70 caracteres para que no choquen). `.xlsx`
  necesita `openpyxl`; si no está, exportar a CSV.
- Productos genéricos (los crea `cargar_datos_staging.py`): `SRV-AGENCIA`,
  `SRV-FEE`, `SRV-TERCEROS`.
- `aleste_presupuesto` 19.0.1.1.0: depende de `sale_margin` y suma en
  `sale.order.line` `aleste_tipo` (propia/fee/terceros) y `aleste_proveedor_id`.
  El costo de los ítems de terceros va en `purchase_price` (Costo) y Odoo
  calcula el margen. `instalar.sh` ahora hace `-u aleste_presupuesto`.
- **Ojo con el margen total de Odoo**: cuenta las líneas propias y fee con costo
  0, así que muestra un margen inflado (ej. S00006: 92 %). El margen real solo
  existe para terceros; la app lo muestra aparte. Si hace falta, cargar un costo
  estándar en los artículos del tarifario.

## Compra automática a terceros (2026-12-02)

Odoo ya trae la función (módulo estándar **`sale_purchase`**, instalado): al
**confirmar** un presupuesto, genera solo la solicitud de compra (RFQ, en
borrador) al proveedor de cada línea de servicio "subcontratado", con su
cantidad, su costo y su cuenta analítica. Líneas del mismo proveedor van juntas
en una sola solicitud.

- Estándar, el proveedor sale de la lista de proveedores del producto; nosotros
  lo elegimos **por ítem**. `aleste_presupuesto` 19.0.1.2.0 lo resuelve con el
  gancho oficial `_retrieve_purchase_partner` (devuelve `aleste_proveedor_id`):
  al confirmar, da de alta al proveedor como vendor de `SRV-TERCEROS` (precio 0:
  no se usa), marca el producto como "Subcontract Service" y toma el **costo de la
  línea** (`purchase_price`) como precio de la compra y la descripción de la línea
  como nombre. Las líneas propias y fee no generan compra.
- Probado: S00007 (2 líneas a RABBIONE + 1 a DC Power + 1 propia) → al confirmar
  se crearon P00008 (RABBIONE, 2 líneas, $ 120.000 sin IVA) y P00009 (DC Power,
  $ 100.000); la analítica de la línea viajó a la compra.
- Lo que se confirmó **antes** de instalar el puente (S00006) no generó compra;
  los presupuestos nuevos sí. Si hay que regenerar una, cancelar y reconfirmar.
- Las solicitudes quedan en borrador: Compras las revisa/envía/confirma y de ahí
  siguen el circuito ya probado (factura de compra → orden de pago con retención).

## Ingreso con Google, igual que la app OT (2026-12-03)

Decidido con Javier: **un solo ingreso + menú unido** (siguen siendo dos
sistemas; no se migra la app OT adentro de Odoo).

- Módulo propio **`addons/aleste_login`** (depende de `auth_oauth`, lo instala
  `instalar.sh`): habilita el proveedor "Google OAuth2" con **el mismo OAuth
  client de la app OT** (`AUTH_GOOGLE_CLIENT_ID`), apaga el ingreso con
  Odoo.com y agrega un menú **"App OT"** que abre la app.
- **No crea usuarios**: solo entra quien ya existe en Odoo con `login` = su mail
  `@aleste.ar`. La primera vez el módulo vincula la cuenta de Google por mail
  (Google verifica el mail y se exige el dominio `aleste.ar`); después entra por
  ID de Google. Alta de personas = Ajustes > Usuarios, con login = mail.
- **A mano en Google Cloud Console** (lo hace Javier): agregar al OAuth client
  los "URI de redireccionamiento autorizados": `http://127.0.0.1:8069/auth_oauth/signin`
  (el que usa Odoo según `web.base.url`) y, en producción, `<URL de Odoo>/auth_oauth/signin`.
  Sin eso Google rechaza el ingreso con `redirect_uri_mismatch`.
- El menú "App OT" apunta a `http://127.0.0.1:8130/` (copia local); en producción
  cambiar la URL de la acción (Ajustes > Técnico > Acciones de URL).
- Gotcha: `button_immediate_upgrade` por API no tomó la versión nueva del
  manifest; actualizar con `docker compose run ... -u aleste_login --stop-after-init`
  (con `MSYS_NO_PATHCONV=1` en Git Bash).
- Pendiente: crear en Odoo el usuario de Javier (`javier@aleste.ar`) y probar el
  ingreso real con Google (requiere el paso de Google Cloud de arriba).
- **Sin sitio web ni marca Odoo (2026-12-03)**: se desinstaló el módulo `website`
  (con `website_slides`, `website_mail`, `website_partner`, `website_payment`,
  `website_profile`, `website_sms`, `web_unsplash`; nada propio dependía de
  ellos) porque el sitio de ejemplo ("Your Logo", "Enlaces útiles", textos de
  muestra) molestaba: Odoo es un sistema propio. `aleste_login` 19.0.1.2.0 además
  saca el "Powered by Odoo" y el enlace al administrador de bases del login y
  fija `auth_signup.invitation_scope = b2b`: **estaba en `b2c`, o sea cualquiera
  podía registrarse solo (también con Google)**; ahora solo entran usuarios
  creados por un administrador. Si algún reinstall vuelve a traer `website`,
  desinstalarlo de nuevo. Queda el logo de ejemplo en el login: cargar el logo de
  Aleste en Ajustes > Compañías.
- **Logo de Aleste (2026-12-03)**: `odoo/branding/logo_aleste.png` (PNG transparente
  generado desde "Branding ALESTE.pdf") cargado como logo de la compañía en
  staging; sale en el login, los presupuestos y los PDF. Para repetirlo en otra
  base: escribirlo en `res.company.logo` (base64) por la API.
