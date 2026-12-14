# ot-odoo/ — copia de la app ot/ para integrar con Odoo (solo local)

Copia de `ot/` hecha el 2026-12-01 (desde el commit `ed83a8b`) para
desarrollar la integración con Odoo **sin tocar la app de producción**.
Decisión de Javier: carpeta copiada (no rama de git) y **todo en local**.

## Reglas

- **Nunca contra Neon ni Vercel.** Esta copia no tiene `.env` de `ot/`
  (ese apunta a la base de producción en Neon) ni `.vercel/`. No
  vincularla a ningún proyecto de Vercel ni desplegarla.
- Base propia: Postgres en Docker `ot-odoo-pg`, `127.0.0.1:15434`, base
  `ot_odoo`, datos ficticios de `scripts/seed.py`. Levantar con
  `bash tools/levantar_pg.sh` (`--reset` borra todo).
- Servidor: `tools/qa_server.py` (puerto **8130**, login simulado en
  `/auth/qa-login`, guardarraíl que aborta si la base no es local). Desde la
  raíz del repo: `preview_start({name: "ot-odoo"})`. `--reset` re-migra y
  re-siembra.
- Usa el venv de `ot/` (`ot/.venv`). Si la integración suma dependencias,
  crear `ot-odoo/.venv` propio en vez de instalarlas en el de `ot/`.
- Odoo de staging: ver `odoo/CLAUDE.md` (http://localhost:8069).

## Copia con datos reales (2026-12-14)

Base nueva del 4.3 (producción al 2026-12-10, migrada, sin lo de Advertys) en un
**Postgres local**: contenedor `ot-odoo-copia-pg`, `127.0.0.1:15435`, base `ot_copia`
(`bash tools/levantar_pg_copia.sh`; clave en `.env.copia-local`, ignorado). Decidido con
Javier: hasta que todo ande bien queda en local; la nube (Neon, Vercel, hosting de Odoo)
es el último paso. La misma copia sigue en Neon ("Aleste new OT app", `.env.neon-nueva`)
pero la app ya no la usa. Servidor: `preview_start({name: "ot-odoo-copia"})` (puerto
**8000**, el del redirect de Google; login real; sin Gmail; prefijo `COPIA-` en Odoo).
**Son datos reales**: sin `--reset`; lo que se cargue acá no está en la app de producción.
La copia **no corre alembic sola** (`servidor_copia.py`): migrarla a mano con su
`DATABASE_URL` y respaldo antes. 2026-12-14: migrada a `f2b8d4a6c1e3` (respaldo previo en
`C:\Users\javie\backups-aleste\ot-copia-2026-12-14\`) y probado el circuito 1.6 con una tarea
real: P-2 (tarea 53, ALUAR, OT 4192, 3 h diseñador $ 145.050,00) → S00042 → factura
FA-A 00001-00000017 en staging → al abrir Tareas, tarea 53 en CERRADO con su factura.

## Relación con `ot/`

- Las reglas de negocio, modelo de datos y decisiones de la app siguen
  documentadas en `ot/CLAUDE.md` — leerlo antes de tocar código acá. No se
  copió para no tener dos versiones de la misma documentación.
- **La copia se separa de `ot/` con el tiempo.** Arreglos que se hagan en
  `ot/` mientras tanto no llegan solos acá (ni al revés). Cuando la
  integración esté lista, se pasan los cambios a `ot/` a mano (comparar
  con `git diff --no-index ot ot-odoo`), migración de prod incluida.
- Lo propio de la integración (cliente HTTP de Odoo, mapeo de IDs, etc.)
  va en archivos nuevos (p.ej. `app/odoo_client.py`) para que ese pase a
  `ot/` sea lo más limpio posible.

## Presupuestos desde la app, enviados a Odoo (2026-12-02)

Decidido con Javier: el sector Facturación pasa a armarse con **presupuestos**
que se crean en Odoo como pedidos de venta (sale.order). **El Google Sheet de
items del Estimado ya no se usa** para esto: los items se cargan en la app.
**Actualización 2026-12-02: se sacó todo lo de Advertys de esta copia** (ver
"Qué se sacó" abajo); Presupuestos reemplaza a Facturación.

- **Flujo** (`app/routers/presupuestos.py`, `/presupuestos`): tareas del
  anunciante activo en PARA FACTURAR y sin presupuesto -> se tildan las que
  van juntas (mismo anunciante, 409 si ya están en otro presupuesto) -> el
  presupuesto nace en BORRADOR con **un ítem por tarea** (descripción = detalle
  de la tarea, links = sus links de Drive) -> se edita descripción, cantidad,
  precio unitario sin IVA y **links opcionales a los trabajos por ítem** (uno
  por línea, solo http/https), se pueden agregar ítems sueltos o quitar
  (la tarea vuelve a la cola) -> "Enviar a Odoo".
- **Modelo** (migración `a1d6f3c9b2e7`): `presupuestos`, `presupuesto_items`
  (`tarea_id` único: una tarea en un solo presupuesto) y
  `clientes.odoo_partner_id` (a qué cliente de Odoo se le factura; se elige
  una vez desde el presupuesto, los nombres de acá no coinciden con los de
  Odoo).
- **Cliente HTTP** `app/odoo_client.py` (API JSON-2, bearer key): único lugar
  que habla con Odoo. Idempotente: el presupuesto se crea con
  `aleste_ref = OT-APP-<id>` (único en Odoo), un reintento devuelve el
  existente. Se niega a hablar con un Odoo que no sea localhost **salvo** que su host
  esté en `ODOO_HOSTS_PERMITIDOS` (coma, vacío por defecto) y la URL sea https
  (2026-12-14, plan 4.4: Odoo de producción en un VPS propio). `/odoo/ingresar` aplica la
  misma regla antes de mandar el token (503 si no).
  **Prefijo de referencias** (`ODOO_REF_PREFIJO`, default vacío, 2026-12-14):
  `OT-APP-<id>` y `OT-INT-<id>` usan ids de la base de la app, así que dos
  bases contra un mismo Odoo chocan (el P-1 de una reusaba el `OT-APP-1` =
  S00004 de la otra). La copia de datos reales (`tools/servidor_copia.py`) usa `COPIA-`. Config:
  `ODOO_URL`, `ODOO_API_KEY` (el QA server lee de `odoo/.env` la del usuario técnico, `ODOO_INTEGRACION_API_KEY`; ver `odoo/CLAUDE.md`),
  `ODOO_PRODUCTO_REF` (default `SRV-AGENCIA`).
- **Tras enviar**: el presupuesto queda EN_ODOO (solo lectura acá, se sigue en
  Odoo) y sus tareas quedan con `presupuestado = true`. **Las tareas PARA
  FACTURAR pasan a FALTA OK CLIENTE** (decidido por Javier 2026-12-03): el botón
  "Enviar a Odoo" avisa con un `confirm` ("las N tareas pasan a FALTA OK
  CLIENTE") y se puede cancelar; si Odoo falla no cambia nada.
- Si Odoo está caído o rechaza, el borrador queda intacto y se muestra el
  motivo.
- **Anular envío** (2026-12-14, `POST /presupuestos/<id>/anular-envio`, botón en la vista
  EN_ODOO con `confirm()`): para un envío por error. Primero Odoo
  (`odoo_client.anular_presupuesto` → `aleste_anular_desde_app`, ver `odoo/CLAUDE.md`); si
  Odoo lo rechaza (enviado al cliente, confirmado, con facturas o compras) no cambia nada y muestra el
  motivo. Si anda: presupuesto a BORRADOR (sin `odoo_order_id`/`odoo_name`/`enviado_en`) y
  las tareas que estén en FALTA OK CLIENTE vuelven a PARA FACTURAR (`presupuestado` no se
  toca: viene del Sheet). Idempotente (pedido inexistente o ya anulado = éxito). Reenviar
  crea otro pedido. Si una persona cancela o borra el pedido en Odoo, la app lo
  muestra (ver "Qué vuelve de Odoo") y "Anular envío" libera las tareas (pedido cancelado o
  inexistente = éxito). El botón no aparece si el pedido ya está confirmado o facturado. Los montos aceptan formato AR (`1.234,56`).
- Tests: `tests/test_presupuestos.py` (Odoo simulado). Para correr la suite
  hace falta `SYNC_TOKEN` en el entorno (acá no hay `.env`):
  `SYNC_TOKEN=x ../ot/.venv/Scripts/python.exe -m pytest tests`.
- **Pendiente**: el pase a `ot/` (producción) es manual y recién cuando todo
  el circuito esté probado; incluye migrar prod ANTES del push.

## Qué vuelve de Odoo: confirmado, facturado, cancelado (plan 1.6, 2026-12-14)

**Pull desde la app** (`app/sync_odoo.py`, lectura en `odoo_client.estado_pedidos`): Odoo no
llama a la app y no hubo que tocar `aleste_presupuesto`. Se lee al abrir la pestaña
*Presupuestos* (todos los EN_ODOO del anunciante, 3 pedidos HTTP juntos, timeout 8 s) y el
detalle de uno. Si Odoo no responde, la pantalla anda igual con lo último leído y un aviso.

- Migración `e7c2a9f4d1b6`: `presupuestos.odoo_estado` (draft/sent/sale/cancel o
  `inexistente`), `odoo_facturas` (números de las facturas posteadas), `odoo_sincronizado_en`;
  `presupuesto_items.odoo_line_id` y `odoo_facturado`.
- **Cada ítem sigue a SU línea** del `sale.order` (el id se guarda al enviar). Los enviados
  antes se asocian por orden la primera vez que se leen, solo si la cantidad de líneas coincide;
  si alguien agregó o borró líneas en Odoo no se adivina.
- **Solo cuentan facturas POSTEADAS, netas de notas de crédito** (`account.move.line` con
  `parent_state = posted`). Ojo: Odoo marca la línea como facturada (`qty_invoiced`,
  `invoice_status`) apenas existe una factura **en borrador**; verificado en staging (S00041).
- **Línea facturada completa → su tarea pasa a CERRADO** (el estado "ya facturada" que no se
  toca a mano; antes lo ponía el agente según Advertys). Facturación parcial = se cierran solo
  esas tareas; el badge dice `FACTURADO 1/2`. **Nunca se reabre sola**: una nota de crédito
  posterior saca la marca del ítem, pero la tarea queda CERRADO.
- **Confirmado sin facturar**: las tareas no cambian (siguen FALTA OK CLIENTE; no hay estado de
  "aprobado" en la app); el presupuesto muestra `CONFIRMADO`.
- **Cancelado o borrado en Odoo**: badge de alerta y aviso para usar "Anular envío"; no se
  revierte solo.
- El usuario técnico lee `sale.order`, `sale.order.line` y `account.move.line` (verificado con
  su key, sin 403).
- **Confirmado por Javier (2026-12-14)**: CERRADO (no FACTURADO) al facturar, no tocar las
  tareas al confirmar, y no reabrir con nota de crédito.
- Probado contra el Odoo local: P-5 (S00040, factura FA-A 00001-00000014) cerró sus 3 tareas
  por el camino de asociación por orden; P-6 (S00041) con una factura posteada y otra en
  borrador quedó `FACTURADO 1/2` y cerró solo la tarea posteada; al postear la segunda,
  `FACTURADO` y las dos cerradas. Tests en `tests/test_presupuestos.py` (220 en total).
- Las fechas de la vista del presupuesto salen en hora de Argentina (filtro `hora_ar`,
  `templating.py`); antes "Enviado a Odoo el" mostraba UTC.
- **La tarea muestra su presupuesto** (2026-12-14): en Tareas la columna "Presup" lleva
  `P-<n>` con link al presupuesto (verde si su línea ya está facturada; tooltip con estado y
  factura) en vez de Sí/No; el panel de la tarea muestra el presupuesto con su badge y llena
  "Número de factura" con las facturas posteadas **de su línea**
  (`presupuesto_items.odoo_facturas`, migración `f2b8d4a6c1e3`). **Abrir Tareas también lee
  Odoo** (`sync_odoo.sincronizar_pendientes`, solo en la carga completa, no en cada refresco
  de la tabla): solo presupuestos EN_ODOO del anunciante con algún ítem sin facturar, así que
  una tarea facturada aparece CERRADO sin pasar por Presupuestos. Si Odoo no responde, Tareas
  anda igual sin aviso (el aviso lo da Presupuestos). Ojo: los presupuestos ya facturados
  completos antes de esta migración llenan su factura por línea recién al abrir Presupuestos.

## Presupuestado Sí/No obligatorio (2026-12-14)

Decidido con Javier: al guardar una tarea (crear o editar) hay que elegir **Presupuestado
Sí o No**; el checkbox (que mandaba "no" por defecto) pasó a dos opciones sin ninguna marcada
si la tarea no tiene valor (`required` nativo + `_validar_campos_obligatorios`, 422 si falta).
Es solo una marca y se puede cambiar: una tarea en "No" igual aparece en *Por presupuestar*
y, al enviarse a Odoo, pasa a "Sí". Las tareas viejas con valor vacío obligan a elegir la
próxima vez que se editen. Duplicar copia el valor de la original (vacío sigue vacío).

## Qué se sacó y qué se quedó (2026-12-02)

Decidido con Javier: **OT internas se queda** (es el número de trabajo interno
del equipo, una guía sin valor hacia afuera: no sale en los presupuestos);
**se va todo lo que habla con Advertys**, porque Odoo lo reemplaza.

- **Se sacó**: Estimados (pantalla, sheet de items, pedidos de alta, "Desdoblar"),
  la cola de Facturación por Estimado, OT de sistema (asignar, reasignar,
  "Generar OT en Advertys", pedidos de alta), los endpoints `/api/sync/*`
  (ya no hay push desde `informes/`; tampoco hace falta `SYNC_TOKEN`), el
  catálogo de Productos/Anunciantes de Advertys y la relación cliente ↔
  Anunciantes de Advertys, y las columnas "OT DPS" y "Estim." de las tablas.
- **Migración `b3e7d1a9c4f2`** (IRREVERSIBLE): borra las tablas `estimados`,
  `solicitudes_alta_estimado`, `solicitudes_alta_ot`, `cliente_anunciantes`,
  `ordenes_trabajo_espejo`, `productos_advertys`, `sync_log` y las columnas
  `tareas.estimado_id`, `tareas.es_desdoblada`, `ot_interna.numero_ot_advertys`,
  `ot_interna.solicitud_alta_id`. **Antes de pasarla a prod, resguardar lo que
  haga falta** (hay datos reales de Estimados y OT de sistema en Neon).
- **Se quedó**: Tareas, OT internas (numeración por anunciante, título),
  Vencimientos, mails a responsables, Anunciantes (ABM), Usuarios y Presupuestos.
- En el sidebar: Tareas, Vencimientos y Presupuestos (no hay más Estimados,
  Facturación ni OT internas como sección aparte). `/estimados` y
  `/facturacion` dan 404.
- **Presupuestos unifica OT internas** (2026-12-02): `/presupuestos` tiene
  tres pestañas (`?vista=`): *Por presupuestar* (tareas PARA FACTURAR agrupadas
  por OT interna, para tildar), *Presupuestos* (los armados) y *Todas las OT*
  (el listado de OT internas con búsqueda/estado). `/ordenes-trabajo` redirige
  a la pestaña; el detalle `/ordenes-trabajo/<n>` se mantiene y su "volver"
  apunta a la pestaña. El badge del menú cuenta las tareas por presupuestar
  (`sidebar_n_presup`, `templating.py`), no las OT.
- Tests: 169 al 2026-12-02, 216 al 2026-12-14 (se borraron los de Estimados, solicitudes de alta, sync y
  catálogo de Advertys). Correr: `../ot/.venv/Scripts/python.exe -m pytest tests`
  (ya no hace falta `SYNC_TOKEN`).
- Una tarea que está en un presupuesto no se puede anular (2026-12-03,
  `motivo_no_anulable`, vía `Tarea.presupuesto_item`); hay que quitarla del
  presupuesto primero.

## Tipos de ítem, tarifario, terceros y margen (2026-12-02)

Pedido de Javier (como los rubros de Advertys): los ítems del presupuesto son
**propios**, **fee** o **de terceros**. Decisiones: el tipo/artículo/proveedor
viven en el **ítem del presupuesto** (una tarea puede dar varios ítems); el
tarifario vive en **Odoo**; margen sobre el precio de venta.

- **Propia**: se elige un **artículo del tarifario** (producto de Odoo de la
  categoría "Tarifario") y trae su precio de lista sin IVA, **modificable** en
  el ítem. Sin artículo = precio libre.
- **Fee**: abono, solo descripción y monto.
- **Terceros**: proveedor (de Odoo), **costo unitario** y precio de venta; se
  puede cargar el **markup %** (sobre el costo) o el precio y el otro se
  calcula (el último que se edita manda). **Margen por ítem** = (precio − costo)
  × cantidad y su % **sobre el precio de venta** (markup 25 % = margen 20 %);
  el resumen suma el margen de todos los ítems de terceros. Solo terceros tiene
  costo conocido: en propias y fee no hay margen.
- Modelo (migración `c4f8a2d6e1b9`): `presupuesto_items.tipo` (PROPIA / FEE /
  TERCEROS), `articulo_odoo_id`/`articulo_nombre`, `proveedor_odoo_id`/
  `proveedor_nombre`, `costo_unitario`; propiedades `margen` y `margen_pct`.
- Al enviar, `odoo_client` arma cada línea según el tipo: propia → el producto
  del artículo (o `SRV-AGENCIA` si no tiene); fee → `SRV-FEE`; terceros →
  `SRV-TERCEROS` con `purchase_price` = costo (módulo `sale_margin`, así Odoo
  calcula el margen) y `aleste_proveedor_id`. Validación: un ítem de terceros
  sin proveedor o sin costo no se envía.
- `listar_tarifario()` y `listar_proveedores()` van con caché de 60 s.
- Tarifario y proveedores se cargan en la pantalla con **pedidos separados**: si
  falla uno, el otro igual aparece y se avisa.
- Gotcha de JS ya corregido: la opción del desplegable llevaba `data-precio`,
  igual que el input de precio, y el precio de lista se escribía en la opción.
  Ahora es `data-lista` (hay test de regresión).
- Al **confirmar** el presupuesto en Odoo se generan solas las solicitudes de
  compra a los proveedores de los ítems de terceros (ver `odoo/CLAUDE.md`,
  "Compra automática a terceros"). La app no hace nada: es de Odoo.

## Menú unido con Odoo (2026-12-03)

El menú lateral tiene un acceso **"Odoo"** (`settings.odoo_url`, global `odoo_url`
en los templates). Odoo tiene el espejo ("App OT") y entra con la misma cuenta de
Google @aleste.ar: ver `odoo/CLAUDE.md`, "Ingreso con Google".

## Ingreso directo a Google (2026-12-03)

`LOGIN_DIRECTO_GOOGLE=true` (default false): sin sesión, `/auth/login` redirige a
`/auth/login/google`, así que con sesión de Google activa se entra sin pantalla
intermedia. Odoo hace lo mismo (`aleste_login`, controlador `web_login`): entrar
a uno ya deja adentro del otro. Escapes: `?manual=1` (el logout lo usa, si no
reingresaría al toque) y cualquier `error`. Son dos sesiones separadas que se
abren solas con la misma cuenta de Google, no una sesión compartida.

## Ingreso unificado a Odoo (2026-12-09)

`/odoo/ingresar` (`app/routers/odoo_sso.py`, firma en `app/odoo_sso.py`) pasa la
sesión de la app a Odoo con un token firmado; los links "Odoo" de la barra y "Abrir
en Odoo" pasan por ahí. Requiere `SSO_ODOO_SECRET` (igual a `ALESTE_SSO_SECRET` de
`odoo/.env`). Detalle del lado de Odoo en `odoo/CLAUDE.md`.

## OT interna por ítem = cuenta analítica (2026-12-09)

`PresupuestoItem.ot_interna_id` (migración `d5a9c3e7f1b2`, rellena los ítems de tarea).
Los de tarea heredan la OT de su tarea; los sueltos la eligen en el detalle (select de
OT abiertas del anunciante) y **no se envía a Odoo si falta**. Al enviar, el cliente
crea/reusa la cuenta analítica de cada OT y la pone en la línea. Detalle en
`odoo/CLAUDE.md`.
