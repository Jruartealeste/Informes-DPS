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
  existente. Se niega a hablar con un Odoo que no sea localhost. Config:
  `ODOO_URL`, `ODOO_API_KEY` (el QA server la lee de `odoo/.env`),
  `ODOO_PRODUCTO_REF` (default `SRV-AGENCIA`).
- **Tras enviar**: el presupuesto queda EN_ODOO (solo lectura acá, se sigue en
  Odoo) y sus tareas quedan con `presupuestado = true`. **No se cambia el
  `estado_facturacion` de las tareas** (supuesto a confirmar con Javier: ¿pasan
  a FALTA OK CLIENTE al enviar?).
- Si Odoo está caído o rechaza, el borrador queda intacto y se muestra el
  motivo. Los montos aceptan formato AR (`1.234,56`).
- Tests: `tests/test_presupuestos.py` (Odoo simulado). Para correr la suite
  hace falta `SYNC_TOKEN` en el entorno (acá no hay `.env`):
  `SYNC_TOKEN=x ../ot/.venv/Scripts/python.exe -m pytest tests`.
- **Pendiente**: el pase a `ot/` (producción) es manual y recién cuando todo
  el circuito esté probado; incluye migrar prod ANTES del push.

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
- Tests: 169 (se borraron los de Estimados, solicitudes de alta, sync y
  catálogo de Advertys). Correr: `../ot/.venv/Scripts/python.exe -m pytest tests`
  (ya no hace falta `SYNC_TOKEN`).
- Pendiente: una tarea que está en un presupuesto debería bloquear "Anular"
  (hoy solo lo bloquea PARA FACTURAR / FACTURADO / CERRADO).
