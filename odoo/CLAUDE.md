# odoo/ — ERP contable (Odoo 19 Community + localización ADHOC)

Tercer subproyecto hermano de `informes/` y `ot/`. Objetivo a largo plazo
(decidido con Javier 2026-12-01): **reemplazar a Advertys** como sistema
contable/fiscal de ALESTE ADS S.A., conectado a la app `ot/`.

## Estado actual

Solo **staging local** (Docker en la máquina de Javier). Nada en
producción, ningún dato real cargado. Advertys sigue siendo el sistema
oficial y nada de acá lo toca.

**Producción (plan 4.4, decidido con Javier 2026-12-14):** un VPS propio con el mismo
Docker (`docker-compose.prod.yml` encima del de staging, Caddy para HTTPS, subdominio de
`aleste.ar`) y una base **nueva**, no una copia de staging. `ODOO_ENTORNO=prod` en el `.env`
del servidor hace que `instalar.sh`, `respaldar.sh` y `restaurar.sh` usen la plantilla
`config/odoo.prod.conf.example` y el compose de producción. Paso a paso, seguridad y
respaldo: `prod/PUESTA_EN_MARCHA.md`. Sin cambios para staging: sin `ODOO_ENTORNO` todo
sigue igual.

## Reparto de responsabilidades

**Fuente de verdad (decidido con Javier, 2026-12-10, plan 3.3):** desde el corte de libros,
proveedores (con su régimen de Ganancias), órdenes de compra y órdenes de pago viven **solo en
Odoo**; la app los lee de ahí. Antes del corte Advertys sigue siendo el sistema oficial y lo que
se cargue ahí se copia a Odoo **a mano, en una sola vía (Advertys → Odoo)**; no se construye
sincronización automática ni se carga todo por duplicado.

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
- **Orden de carga**: `cargar_datos_staging.py` (crea los productos `SRV-*`), después
  `python tools/cargar_cuentas_agencia.py` (sin esto no se confirma una factura con ítems de
  terceros: falta la cuenta de diferencia) y `python tools/cargar_retenciones_ganancias.py
  --demo-staging` (sin esto no se puede pagar a ningún proveedor: `aleste_retenciones` exige
  el régimen de Ganancias).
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
  `rpc`, vence a los 90 días (2027-03-01). La usan las herramientas de `odoo/tools`.
  **La app OT usa otra** (ver "Usuario técnico de la app OT").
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
  - ~~Régimen de Ganancias por concepto~~: resuelto el 2026-12-10, ver "Régimen de
    Ganancias por proveedor" más abajo.
  - **Aleste es agente de retención solo de Ganancias** (confirmado por
    Javier 2026-12-01): en los pagos a proveedores no se configuran
    retenciones de IVA ni de IIBB. Las retenciones de IIBB/IVA/SUSS que
    trae el plan son las que nos practican los clientes al cobrar (van en
    los recibos, no en las órdenes de pago).
  - Cuenta de gasto: las compras caen en "Purchase of merchandise";
    definir cuentas de costo de servicios por categoría de producto.
  - ~~El plan de cuentas quedó en inglés~~: era una lectura por API sin `lang`
    (devuelve `en_US`). Con `es_AR` está traducido salvo 3 nombres, ya traducidos a
    mano el 2026-12-10 (Cheques de terceros, Cheques de terceros rechazados, Pagos
    múltiples). Para leer nombres por la API pasar `context: {"lang": "es_AR"}`.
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

## Ingreso con Google en Odoo (2026-12-03) — REEMPLAZADO

Odoo ya no ingresa con Google ni redirige a Google: ver "Ingreso unificado" más
abajo (2026-12-09). Se conserva de esa etapa lo que sigue vigente:

- Sin sitio web ni marca Odoo: módulo `website` desinstalado (si un reinstall lo
  vuelve a traer, desinstalarlo de nuevo); `aleste_login` saca el "Powered by Odoo"
  y fija `auth_signup.invitation_scope = b2b` (estaba en `b2c`: cualquiera podía
  registrarse solo).
- Logo de Aleste: `odoo/branding/logo_aleste.png` (PNG transparente desde "Branding
  ALESTE.pdf") cargado como logo de la compañía; sale en el login y los PDF. Para
  repetirlo en otra base: escribirlo en `res.company.logo` (base64) por la API.
- Menú "App OT" que abre la app (`http://127.0.0.1:8130/` en staging; en producción
  cambiar la URL en Ajustes > Técnico > Acciones de URL).
- Gotcha: `button_immediate_upgrade` por API no toma la versión nueva del manifest;
  actualizar con `docker compose run --rm --no-deps --entrypoint odoo odoo server
  -c /etc/odoo/odoo.conf -d aleste_staging -u aleste_login --stop-after-init` (con
  `MSYS_NO_PATHCONV=1` en Git Bash).

## Ingreso unificado: Odoo solo se entra por la app OT (2026-12-09)

Reemplaza al ingreso con Google propio de Odoo (decidido con Javier: la app OT es
la única puerta; Odoo ya no habla con Google, no hace falta el URI de redirección
de Odoo en Google Cloud).

- Flujo: botón "Odoo" de la app → `/odoo/ingresar` (exige sesión de la app) →
  token firmado (HMAC-SHA256, vence a los 60 s, `jti` de un solo uso) →
  `<Odoo>/aleste/sso?token=...` → `aleste_login` valida y abre la sesión del
  usuario cuyo `login` = mail. Formato en `ot-odoo/app/odoo_sso.py` y
  `addons/aleste_login/sso.py`.
- Secreto compartido: `ALESTE_SSO_SECRET` en `odoo/.env` (lo genera `instalar.sh`;
  llega al contenedor por `docker-compose.yml`) = `SSO_ODOO_SECRET` de la app
  (`qa_server.py` lo lee solo de `odoo/.env`). `ALESTE_APP_URL` = dónde está la app
  (default `http://127.0.0.1:8130`).
- Sin sesión, `/web/login` redirige a la app; al salir de Odoo se vuelve a la app.
  Único escape: `/web/login?manual=1` (usuario y clave, para el admin si la app cae).
- Los proveedores OAuth (Google y Odoo.com) quedan apagados. **No se crean usuarios
  solos**: alta a mano en Ajustes > Usuarios, con login = mail `@aleste.ar`; si falta
  se muestra el aviso en el login. Se pueden dejar sin clave.
- **Probado contra Odoo real (2026-12-09)**: token válido abre sesión y respeta el
  `next`; token reusado, firma mala y mail sin usuario en Odoo se rechazan con aviso
  en el login; sin sesión `/web/login` va a la app; el logout vuelve a la app.
  Recorrido completo desde la app (`/odoo/ingresar`) verificado en el navegador.
  Gotcha: el controlador usa el cursor del request (`request.env.cr`), no uno propio
  (con cursor propio da "Cursor already closed" al guardar la sesión).
- Usuario de Javier creado en staging: `javier@aleste.ar` (rol Administrador, ventas,
  compras y contabilidad como administrador); sin clave, entra solo por la app.
- **Con clave solo entra un administrador** (`base.group_system`, vía
  `_check_credentials` tipo `password`): `?manual=1` es un escape para el admin si la
  app cae, no una puerta para el resto. Además `auth_signup.reset_password = False`
  (`/web/reset_password` da 404): nadie se fija una clave para saltear la app.
  La API JSON-2 con API key no pasa por ahí y sigue andando (verificado).
- **Links profundos**: sin sesión, `/web/login?redirect=<ruta>` va a
  `<app>/odoo/ingresar?next=<ruta>` (validada como ruta local) y vuelve al documento;
  el middleware de la app ahora conserva `?next=` con query al ir al login.
- **Altas y bajas**: alta = usuario en Odoo con login = mail `@aleste.ar` (sin clave).
  **Baja = desactivar en la app Y archivar en Odoo**: cerrar sesión o desactivar a
  alguien en la app no corta su sesión abierta de Odoo (dura ~una semana), y salir
  de la app no cierra Odoo.
- El aviso de rechazo del login (usuario inexistente, token vencido o reusado) se
  verificó en el HTML de `/web/login`.

## Analítica por OT interna (2.2, decidido 2026-12-09)

Decidido con Javier, **igual que Advertys**: allá la OT es el contenedor (anunciante,
marca, producto, rentabilidad teórica y real) y de ella cuelgan los Estimados de
Costo (~3,7 por OT), de los que cuelgan las OC y las facturas; la rentabilidad se
calcula por estimado y se suma en la OT. Equivalencia acá: Estimado = presupuesto
(`sale.order`, ya enlazado a sus compras y facturas), OT = **OT interna** de la app.

- **Una cuenta analítica por OT interna**, en el plan nuevo **"OT internas"** (el plan
  viejo "Órdenes de Trabajo", con una cuenta por OT de Advertys, queda solo para los
  datos de prueba de `cargar_datos_staging.py`; archivarlo al cortar con Advertys).
  Nombre `OT <número> - <título>`, con el anunciante como partner.
- `aleste_presupuesto` 19.0.1.3.0: `account.analytic.account.aleste_ref` (único,
  `OT-INT-<id>`), para que un reintento no duplique la cuenta.
- La app (`odoo_client.cuenta_analitica_ot`) crea la cuenta (y el plan) si falta, al
  enviar el presupuesto, y pone `analytic_distribution` = 100 % en **cada línea** de
  venta. Un presupuesto puede mezclar OT: cada línea lleva la suya.
- **Cada ítem exige OT interna** para enviarse. Los de tarea la heredan; fee y terceros
  cargados a mano la eligen en el ítem (solo OT abiertas del mismo anunciante).
- Probado contra Odoo real (S00009, dos OT, ya cancelado; las cuentas de prueba se
  borraron): la cuenta de cada línea llegó a la solicitud de compra (aun con dos OT en
  la misma RFQ) y a la línea de la factura de venta; el reintento no duplicó
  presupuesto ni cuentas.
- **Contabilidad analítica activa**: `aleste_presupuesto` 19.0.1.3.1 la activa solo
  (función en `data/analytic_data.xml` que suma `analytic.group_analytic_accounting` a
  `base.group_user`; no sirve un `<record>` porque `base.group_user` es noupdate).
  Verificado: sin eso la API da 403 en `account.analytic.plan`; tras `-u` vuelve. Antes
  solo la activaba el script de datos de prueba.
- Las cuentas **archivadas** también se reusan (búsqueda con `active_test=False`). Para
  borrar una cuenta de prueba usar `unlink`, no archivar: el ref único la dejaría
  ocupada para siempre.
- La cuenta guarda el nombre de la OT al crearse y **no sigue** cambios posteriores del
  título. Tras un `qa_server --reset` los ids de OT vuelven a empezar: limpiar las
  cuentas del plan "OT internas" y los `aleste_ref` viejos (pasa igual con `OT-APP-<id>`).
- El usuario técnico de la integración (3.1) crea cuentas y planes analíticos (le alcanza con ser usuario interno).
- Pendiente (otra tarea): los presupuestos ya enviados antes (S00004 a S00008 y similares)
  no tienen analítica; no se retroalimentan.

## Cuentas de agencia y partición costo/markup de terceros (2.3, 2026-12-10)

Decidido con Javier: el plan de ADHOC (genérico, de fábrica) se mantiene para balance,
impuestos y retenciones y se **suman** las cuentas de ingreso/costo que Advertys usa en
producción, con **código estilo Odoo**. Medios (411070/075/076, 510020), gastos generales
y staff monotributista no entran acá (Fase 5 y otra tarea).

| Advertys | Odoo | Tipo |
|---|---|---|
| 411010 FEE | 4.1.1.01.030 Fee de agencia | income |
| 411030 VTA SERVICIOS PROPIOS | 4.1.1.01.040 Venta de servicios propios | income |
| 411040 VTA SERVICIOS DE TERCEROS (OC) | 4.1.1.01.050 Venta de servicios de terceros (OC) | income |
| 411035 VTA X DIFERENCIA DE SERV 3EROS | 4.1.1.01.060 Venta por diferencia de servicios de terceros | income |
| 510010 COSTO PRODUCCIÓN DE TERCEROS (OC) | 5.1.1.01.040 Costo de producción de terceros (OC) | expense_direct_cost |

- `python tools/cargar_cuentas_agencia.py` (idempotente) crea las cuentas y las asigna:
  categoría Tarifario y `SRV-AGENCIA` -> propios; `SRV-FEE` -> fee; `SRV-TERCEROS` ->
  venta de terceros (ingreso) y costo de terceros (gasto). Deja la cuenta de diferencia en
  la compañía (`res.company.aleste_cuenta_dif_terceros_id`).
- **Partición solo en los libros** (elegida por Javier sobre "una cuenta" y "dos líneas
  visibles"): el cliente ve UNA línea por ítem. `aleste_presupuesto` 19.0.1.4.0
  (`models/account_move.py`) agrega al confirmar la factura dos líneas ocultas
  `display_type = 'cogs'` (el mecanismo de Odoo para el costo de ventas de stock: no entran
  en `invoice_line_ids`, PDF, portal, importes ni impuestos) que pasan el markup de la
  cuenta de venta de terceros a la de diferencia: terceros queda **al costo** y la
  diferencia = precio de venta (con descuento) − costo. Se borran al volver a borrador o
  cancelar; la nota de crédito arma la suya espejada; reconfirmar no duplica. Llevan la
  analítica de la línea, así que la rentabilidad de la OT no cambia.
- **El costo es el de la línea del presupuesto** (`purchase_price`), no el de la O.C.: si
  Compras cambia el precio de la compra, la partición sigue al costo presupuestado.
  Advertys lo ata a la O.C. (y de ahí salen los desfasajes de OT 235/253).
- Si falta la cuenta de diferencia y hay un ítem de terceros, **no deja confirmar** la
  factura (error claro). Se puede facturar por partes: la partición usa la
  cantidad facturada de cada línea (probado: 1 de 2 unidades y luego la restante).
  El importe de venta sale del balance de la propia línea (respeta una cotización
  manual) y el costo se pasa con la cotización de la factura; **en USD no se probó**.
- Probado contra Odoo real (`python tools/probar_particion_terceros.py`, 14 comprobaciones,
  deja facturas de prueba posteadas y **solo sirve mientras el diario de ventas no sea
  electrónico**: con la 1.4 cada corrida pediría un CAE): importes e IVA sin cambios, asiento
  cuadrado, una línea por ítem, descuento y cantidad 2, borrador/reconfirmar, cancelar, nota
  de crédito, "Revertir y crear nueva" (no parte dos veces: el marcador `aleste_particion`
  se copia en la reversión), facturación parcial, analítica de la OT y factura del
  proveedor en la cuenta de costo.
- **Visto en pantalla**: la factura A (informe HTML del módulo argentino) muestra una fila
  por ítem y subtotal/IVA/total sin cambios; no aparece la partición. La vista de portal
  no se abrió.
- ARCA (1.4 pospuesta): `l10n_ar_fiscal_ws` arma los importes desde las líneas base de
  impuestos y `amount_total`, por lo que las líneas ocultas no le llegan. **Revisado solo
  en el código**; falta verlo con el envío real de homologación.
- Las facturas de prueba (FA-A 00001-0000000x y sus notas de crédito) y las cuentas
  analíticas `OT-INT-9xxx` de prueba quedan en staging; borrar la base o ignorarlas.

## Régimen de Ganancias por proveedor (2.4, 2026-12-10)

Advertys guarda por proveedor una categoría de "Retención Ganancia" (obligatoria al crear
el proveedor). En Odoo/ADHOC es un registro `l10n_ar.partner.tax` (proveedor -> impuesto de
retención, con `from_date`/`to_date`) en la pestaña Contabilidad del contacto. La posición
fiscal **"Retención de Ganancias a proveedores"** (se aplica a RI y Monotributo; antes
"Retenciones Ganancias (staging)") toma ese impuesto al pagar; si el proveedor no tiene
ninguno, ADHOC cae **en silencio** en el impuesto por defecto de la posición (régimen 94).

Decidido con Javier:
- **Sin régimen cargado, el pago se bloquea** (como Advertys): módulo `aleste_retenciones`
  (`account.payment.action_post`; mensaje claro, el pago queda en borrador). El régimen se
  carga en el contacto: pestaña **Facturación > Retención de Compra**. Solo aplica a pagos a
  proveedores cuya posición fiscal tiene retenciones (Proveedor del exterior no).
- **El asistente "Registrar pago" del core no calcula retenciones** (postea el pago antes de
  que exista la posición fiscal: sale completo, con una línea de retención en $ 0). ADHOC lo
  usa solo al pagar facturas de varios proveedores juntos; con uno solo abre la orden de pago
  de payment pro. `aleste_retenciones` también lo bloquea para proveedores con retención y
  manda a pagar de a un proveedor desde la orden de pago.
- **MONOTRIBUTO = NO RETENER = impuesto "Retenciones de ganancias no retiene (0%)"**: ADHOC
  no genera línea de retención con monto 0. Se cargan como un régimen más (así no se bloquean).
- Mapeo de las categorías de Advertys: LOCACION DE OBRAS Y SERVICIOS -> 94; ENAJENACION -> 78;
  NO RETENER y MONOTRIBUTO -> 0 %. **Pendientes**: ALQUILERES e INTERESES los confirma el
  contador (una fuente de 2026 indica **27 para alquileres, que ADHOC no trae**, y 21 para
  intereses fuera de entidades financieras; mis candidatos 30/31/32 y 19/21 salían de la lista
  de ADHOC y de memoria: no usarlos sin confirmar). Texto oficial: RG 830 en la biblioteca de
  ARCA y su Anexo VIII (códigos, alícuotas y montos no sujetos); ARCA tiene un Simulador RG 830;
  la RG 5740/2025 modificó el Anexo II inc. p) y los códigos 112 y 113; FACTURAS M - GANANCIAS no existe en ADHOC (falta tasa
  y régimen). Todos los impuestos de ADHOC son de **inscriptos**: no hay régimenes de no
  inscriptos (Javier: Aleste no les paga).
- Los **mínimos no sujetos** (94: $ 67.170,00; 78: $ 224.000,00; etc.) vienen del ADHOC
  fijado en `versiones.lock`: el contador debe confirmar que están vigentes.
- `python tools/cargar_retenciones_ganancias.py` (idempotente): crea el impuesto al 0 %,
  asegura la posición fiscal y, con `--demo-staging`, asigna régimen a los proveedores de
  prueba; con `--asignar archivo.csv [--desde AAAA-MM-DD]` (columnas `cuit,categoria`) asigna
  por CUIT, cierra el régimen anterior el día previo (queda historial) y avisa de lo pendiente.
  `cargar_datos_staging.py` reconoce la posición con el nombre nuevo (no la duplica).
- Probado contra Odoo real (`python tools/probar_retenciones_ganancias.py`, 10 comprobaciones,
  proveedores nuevos en cada corrida con CUIT 30-99…, archivados al final aunque falle): régimen 94 (2 % sobre base − mínimo), **acumulado
  mensual** (el segundo pago del mes no vuelve a descontar el mínimo; el mes siguiente
  arranca de nuevo), régimen 78, monotributo sin línea de retención, bloqueo sin régimen y
  vigencia por fecha. Ojo: el script deja pagos posteados y sus valores esperados dependen de
  las tasas y mínimos del ADHOC fijado.
- **Falta (traspaso, 4.5)**: el régimen real de cada proveedor existe solo en la pantalla de
  Advertys (no está en `advertys.db`). Hay que extraerlo (módulo de lectura en `informes/`) y
  cargarlo con `--asignar`. Los pagos a proveedores nuevos creados directo en Odoo exigen
  cargar el régimen antes del primer pago.
- **Consecuencia para el traspaso**: los proveedores de ALQUILERES, INTERESES o FACTURAS M
  quedan sin régimen y **no se les puede pagar en Odoo** hasta que el contador confirme esos
  códigos (es a propósito).
- **Abierto**: la posición solo aplica a las responsabilidades 1 (RI) y 6 (Monotributo).
  Un proveedor "IVA Sujeto Exento" (4) o "IVA No Alcanzado" (15) no entra en la posición y
  se le pagaría sin retención ni bloqueo; ser exento de IVA no exime de Ganancias. Si Aleste
  tiene proveedores así, sumar esos códigos a la posición (y a `RESPONSABILIDADES` del script).
- La rama de **creación** de la posición fiscal (la que usará producción) se probó
  renombrando la de staging: crea `auto_apply`, Argentina, responsabilidades 1 y 6 y la línea
  de retención con el 94.

## Usuario técnico de la app OT (3.1, 2026-12-10)

La app OT no usa la key del admin: entra como `integracion-app-ot`, que solo está en el
grupo **"Integración App OT"** (`aleste_presupuesto` 19.0.1.5.0, `security/security.xml`):
usuario interno + Ventas "todos los documentos" (todos los documentos hace que la búsqueda
por `aleste_ref` vea cualquier presupuesto aunque cambie el vendedor, así un reintento no
duplica). La analítica (planes y cuentas) ya viene con `base.group_user`.

- **Puede**: leer clientes, proveedores y tarifario; crear planes y cuentas analíticas;
  crear presupuestos en borrador. **No puede** (probado): confirmar, cancelar ni borrar
  presupuestos, ni modificar uno que ya no es borrador, ni borrar planes o cuentas analíticas
  (`models/integracion.py` lo bloquea, porque Ventas y el grupo analítico sí podrían), crear
  facturas, productos ni clientes, escribir usuarios ni la compañía, leer pagos. Sí lee
  facturas (viene con Ventas, solo lectura). Los presupuestos que arma quedan con él de
  vendedor, y **el PDF no muestra vendedor** (decidido con Javier 2026-12-10: se oculta en
  `report/sale_report.xml`, `aleste_presupuesto` 1.5.2; verificado renderizando el PDF).
- **Excepción: anular un envío por error** (`aleste_presupuesto` 19.0.1.6.0, decidido con
  Javier 2026-12-14): método público `sale.order.aleste_anular_desde_app(ref)`
  (`models/integracion.py`). Solo si `aleste_ref == ref` (lo creó la app), el pedido está en
  borrador (o ya cancelado; "enviado" no, porque ya le llegó al cliente) y no tiene facturas ni compras; si no, `UserError`. Deja
  la ref en el chatter, **libera `aleste_ref`** (si no, un reenvío de la app reusaría el
  pedido cancelado) y cancela por `_action_cancel()`. `action_cancel`/`unlink` siguen
  negados: `_negar` solo se saltea con `env.su` (sudo del servidor, imposible por la API);
  **no** usar un flag de contexto, que la API JSON-2 deja mandar. Probado en
  `probar_usuario_integracion.py` (positivo, otra ref, enviado, confirmado, sin ref).
- **Crear / ajustar**: `python tools/crear_usuario_integracion.py` (idempotente; `--rotar`
  genera una key nueva). Sin key nueva no toca la existente. La key se genera con
  `odoo shell` (la UI no sirve: solo el admin entra con clave) y se guarda en `odoo/.env`
  como `ODOO_INTEGRACION_API_KEY`, con su vencimiento en `ODOO_INTEGRACION_API_KEY_VENCE`
  (2027-03-10; **rotar antes**). Nunca se imprime. No pisa `ODOO_API_KEY`.
- **Probar**: `python tools/probar_usuario_integracion.py` (positivos y negativos contra el
  Odoo real; crea y borra sus propios datos).
- `ot-odoo/tools/qa_server.py` toma `ODOO_INTEGRACION_API_KEY` y solo cae al admin si no existe.
- Para actualizar el módulo con el Odoo corriendo hay que **reiniciar el contenedor** después
  del `-u` (si no, el proceso web sigue con el código viejo).
- En producción: pendiente 4.4c del plan.

## Circuito de compras desde un presupuesto de terceros (3.2, 2026-12-10)

`../ot/.venv/Scripts/python.exe tools/probar_circuito_terceros.py` (37 comprobaciones, todo
OK, con un proveedor RI y uno monotributista) recorre de punta a punta lo que hará el equipo: la app (usuario técnico) arma el
presupuesto con un ítem de terceros y su OT -> una persona lo confirma (el técnico no puede) ->
nace **una** solicitud de compra al proveedor del ítem, en borrador, con el **costo** del ítem
(no el precio de venta) y la cuenta analítica de la OT -> se confirma y se crea la factura
de compra (tipo de comprobante elegido solo, cae en 5.1.1.01.040, con la analítica) -> se postea
con su número -> orden de pago con retención de Ganancias régimen 94 (2 % de base - mínimo) y
factura pagada -> factura de venta -> la analítica de la OT da venta - costo. Con un **monotributista** la factura
de compra sale sola como Factura C con "IVA No Corresp" (no hereda el 21 %) y se paga sin retención.

- El proveedor es nuevo en cada corrida (CUIT ficticio, se archiva al final). Deja posteadas
  una factura de venta, una de compra y su pago, y la OT de prueba; como la de la partición,
  **solo sirve mientras el diario de ventas no sea electrónico** (con la 1.4 pediría CAE).
- No cubre: moneda extranjera, IVA distinto de 21 % o exento, facturas de compra con varias solicitudes
  o importes distintos del pedido, ni proveedores reales (régimen real: 4.5b).
