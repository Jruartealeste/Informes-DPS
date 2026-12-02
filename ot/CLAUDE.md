# OTs — app de tareas del equipo + vínculo a facturación

Reemplaza el Google Sheet compartido donde ~10 personas del equipo (diseño,
producción, redacción, estrategia) cargan tareas por cliente. Hoy ese Sheet
no tiene ningún vínculo real a las Órdenes de Trabajo de Advertys ni a las
facturas emitidas — el estado de facturación es texto libre
("FACTURADO"/"PARA FACTURAR"/etc.) sin número de factura asociado. Esta app
cierra ese gap: cada tarea se vincula a una OT real, y más adelante
(Fase 2) al número de factura que la cubre.

Proyecto hermano de `Informes/` (mismo repo, misma agencia — ALESTE ADS
S.A.), pero de otra categoría de sistema: `Informes/` es scripts +
HTML estático corridos a demanda por un solo operador; esto es una
**aplicación web multiusuario** con servidor persistente, base de datos y
login. Por eso vive en su propia carpeta con su propio `CLAUDE.md`, en vez
de sumarse al pipeline de informes.

## Estado actual

Todavía no hay código — este documento es el punto de partida. El primer
trabajo real es el modelo de datos + CRUD de tareas (ver "Roadmap" abajo).

## Alcance: dos fases

**Fase 1 (la que se construye ahora):** app donde el equipo carga y edita
tareas. Cada tarea se vincula a una OT real de Advertys (nunca texto libre
suelto — se valida contra datos ya sincronizados, no contra Advertys en
vivo). Estados de tarea y de facturación normalizados. Login con Google
OAuth restringido a `@aleste.ar` (la agencia ya tiene Google Workspace
pago).

**Fase 2 (fuera de alcance por ahora, no empezar sin decisión explícita):**
facturación semi-automática — seleccionar tareas/OT terminadas → aprobación
humana → Advertys crea la factura en BORRADOR → revisión humana → recién
ahí se solicita el CAE (paso fiscal sin retorno) → se captura el número de
factura resultante y se vincula a la(s) tarea(s) que la originaron. Esto
implica escribir en Advertys (hoy de solo lectura en todo el proyecto
`Informes/`, salvo la excepción puntual y muy acotada de
`modules/ordenes_trabajo/cerrar_ot.py`, aprobada explícitamente por
Javier). Antes de tocar una sola línea de esto hace falta: (a) relevar en
modo lectura el formulario "Nueva Factura" de Advertys (todavía no se hizo
nunca) y (b) aprobación explícita de Javier antes de cualquier click que
cree o edite algo ahí.

## Stack

- **Backend:** FastAPI.
- **Base de datos:** PostgreSQL, vía SQLAlchemy 2.x + Alembic para
  migraciones.
- **Frontend:** Jinja2 + HTMX, sin build de JS (HTMX vendorizado local, sin
  CDN). El caso de uso es CRUD + filtros + formularios con autocompletado —
  no justifica el costo de mantenimiento de una SPA para un equipo no
  técnico.
- **Auth:** Google OAuth (Authlib), validando el claim `hd` del id_token
  contra `aleste.ar` del lado del servidor (no alcanza con mirar el sufijo
  del email). Sesión en cookie httponly firmada — no se exponen tokens al
  cliente.
- **Captura visual puntual:** no hace falta sumar Playwright como
  dependencia propia de `ot/` para una captura rápida — `informes/tools/
  screenshot.py` (Playwright headless, ya usado para QA de informes)
  también funciona contra una URL local en desarrollo
  (`http://localhost:8000/...`). Ver skill `captura-visual`
  (`.claude/skills/captura-visual/SKILL.md`).
- **QA interactivo (clicks, forms, drawers) — no solo capturas:** skill
  `qa-ot` (`.claude/skills/qa-ot/SKILL.md`) + subagent `ot-qa`
  (`.claude/agents/ot-qa.md`). Corre contra `ot/tools/qa_server.py`, un
  server descartable propio en `:8123` con un **Postgres local en Docker**
  (`ot-qa-pg`, `127.0.0.1:15433`, schema por `alembic upgrade head`) + datos
  ficticios de `scripts/seed.py` y login simulado — nunca contra `.env` real
  ni Neon. Levantar con `.claude/skills/qa-ot/scripts/levantar-entorno.sh`;
  flujos en `references/flujos.md`, informes en `.claude/qa-informes/`.
  Detalle completo en `informes/workflows/arquitectura_claude_code.md`
  (sección "QA interactivo de `ot/`").

## Arquitectura / estructura de carpetas (a crear)

```
app/
├── main.py            # instancia FastAPI, monta routers y SessionMiddleware
├── config.py           # settings vía env: DATABASE_URL, GOOGLE_CLIENT_ID/SECRET, SYNC_TOKEN, SESSION_SECRET
├── db.py                # engine/session de SQLAlchemy
├── models.py             # ORM: ver "Modelo de datos" abajo
├── schemas.py             # Pydantic
├── auth.py                # OAuth Google + dominio + AuthMiddleware (valida activo por request) + requiere_admin
├── routers/
│   ├── tareas.py           # /, /tareas, /tareas/{id}, /tareas/partial
│   ├── clientes.py          # /clientes/{cliente_id}, /anunciantes (ABM, solo ADMIN)
│   ├── usuarios.py          # /usuarios (rol y activo, solo ADMIN)
│   ├── facturacion.py        # /facturacion/listas (cola de "listas para facturar", semilla de Fase 2)
│   ├── ordenes_trabajo.py     # /api/ordenes-trabajo/buscar (autocompletar OT)
│   ├── sync.py                 # /api/sync/ordenes-trabajo, /api/sync/facturas
│   └── auth_routes.py           # /auth/login, /auth/callback, /auth/logout
├── templates/                    # Jinja2
└── (static vive en public/static/: HTMX vendorizado, CSS propio)
migrations/                         # Alembic
scripts/
└── migrar_sheet.py                 # migración one-off del Google Sheet real
tests/
```

## Modelo de datos

**Clave de negocio confirmada con Javier (2026-07-31):** la OT interna NO
es 1 a 1 con la OT de sistema (Advertys). Son trabajos chicos que a
veces conviene agrupar: **varias OT internas pueden compartir una misma
OT de sistema** (para no generar de más en Advertys). Por eso `ot_interna`
es una entidad propia, no un número suelto en `tareas`:

- El flujo principal es agrupar **antes** de generar la OT de sistema
  (varias `ot_interna` sin `numero_ot_advertys` todavía, se juntan y se
  dispara un único alta). Pero tiene que poder corregirse después
  (reasignar a qué OT de sistema apunta una `ot_interna` ya creada) —
  no es un campo que se setea una vez y listo.
- Una OT (interna) puede durar meses: las tareas de adentro se van
  facturando de a partes a medida que se van cerrando, y se pueden sumar
  tareas nuevas más adelante. Por eso `estado_facturacion` sigue viviendo
  en `tareas`, no en `ot_interna` ni en la OT de sistema — compartir OT de
  sistema con otra OT interna es una decisión administrativa/de
  numeración en Advertys, no ata la facturación de las tareas entre sí.
- **Alcance inicial de la escritura en Advertys: solo el alta de la OT**
  (el "encabezado" — cliente/anunciante, marca, producto, resumen,
  responsable, equipo). Crear una tarea NO crea nada en Advertys todavía:
  en Advertys eso equivaldría a crear Estimados de Costo (y
  potencialmente disparar Órdenes de Compra), que implica un
  entrenamiento del equipo que no se va a encarar ahora. Las `tareas` son
  100% internas a esta app en Fase 1.

Enums (normalizan los valores reales del Sheet, typos incluidos):

- `estado_tarea`: PARA_INICIAR, EN_PROCESO, PAUSADO, PENDIENTE_OK (normaliza
  el typo real "PENDIETE OK" además de "PENDIENTE OK"), FINALIZADO,
  APROBADO.
- `estado_facturacion`: SIN_FACTURAR (default), PARA_FACTURAR,
  FALTA_OK_CLIENTE, FACTURADO, NO_CORRESPONDE, CERRADO (solo agente de IA, ver "Estado CERRADO y filtros por defecto").
- `estado_ot_interna`: ABIERTA, CERRADA (agregado 2026-07-31 — una OT
  interna puede durar meses con tareas abriéndose y cerrándose adentro).
- `rol_usuario`: MIEMBRO, APROBADOR_FACTURACION (modelado ya, sin uso hasta
  Fase 2), ADMIN.

Tablas:

- `usuarios` — id, email (único), nombre, rol, activo, ultimo_login.
- `clientes` — id, nombre. `cliente_anunciantes` (id, cliente_id, anunciante)
  es 1 a N contra `clientes` — confirmado 2026-09-24 relevando la tabla
  "Clientes" de Advertys que un cliente de acá puede tener varios
  Anunciantes reales (ver decisión abajo), así que dejó de ser un campo
  suelto en `clientes`.
- `ot_interna` (agregada 2026-07-31, reemplaza el campo suelto
  `tareas.numero_ot` del diseño original) — id, `numero_interno` (el
  número que hoy es la columna "OT" del Sheet, único), cliente_id,
  fecha_apertura, estado (`estado_ot_interna`), `numero_ot_advertys`
  (nullable, **no único** — varias `ot_interna` pueden compartir el mismo
  valor cuando se agrupan bajo una sola OT de sistema; se puede reasignar
  después de creada, con auditoría en `tareas_historial` o un historial
  propio de `ot_interna`).
- `tipos_tarea` — catálogo (diseño, redaccion, produccion, estrategia,
  campania, gestion, mant_web, pautas_medios, otro) — en el Sheet
  "TIPO DE TAREA" es multivalor separado por coma.
- `tareas` — id, `ot_interna_id` (FK a `ot_interna`; nullable solo durante
  la migración para casos que no resuelven), `ot_ambigua` (texto crudo
  cuando no resuelve a una `ot_interna` real, ej. "4086/4110" — puede
  terminar siendo dos `ot_interna` reales agrupadas, a revisar caso a caso
  en la migración, no asumir que es solo ruido de tipeo), fecha_pedido,
  detalle, pedido_por, link_drive, presupuestado, estado_tarea,
  estado_facturacion, `numero_factura`/`cae` (nullable, placeholders de
  Fase 2), `fila_sheet_original` (trazabilidad de la migración),
  creado_por_id, timestamps.
- `tarea_tipos_tarea` / `tarea_responsables` — N:M ("RESPONSABLES" en el
  Sheet también es multivalor, separado por "/"; `tarea_responsables`
  incluye `nombre_libre` como fallback cuando no matchea a un usuario real).
- `tareas_historial` — auditoría de cambios de campo (10 personas editando
  lo mismo).
- `ordenes_trabajo_espejo` — espejo de solo lectura de la tabla
  `ordenes_trabajo` de `Informes/advertys.db`, poblado únicamente por sync
  (upsert por `numero_ot`). `ot_interna.numero_ot_advertys` referencia acá
  cuando ya se generó el alta real.
- `facturas_espejo` — opcional en Fase 1, deja el terreno listo para
  Fase 2.
- `sync_log` — auditoría de cada sync recibido.

## Relación con `Informes/` y con Advertys

- Esta app nunca habla directo con Advertys. Todo lo que sabe de OT viene
  de `ordenes_trabajo_espejo`, sincronizada desde `Informes/advertys.db`.
- Las credenciales de Advertys (`.env` de `Informes/`) no se copian ni se
  usan en este proyecto.
- **Sync `ordenes_trabajo` → `ordenes_trabajo_espejo`: construido y
  probado (2026-09-22, roadmap ítem 5).**
  - `Informes/modules/sync_tareas_app/push.py`: lee `ordenes_trabajo` con
    `db.get_connection()` y hace `POST` de la lista completa a
    `/api/sync/ordenes-trabajo` acá, autenticado con bearer token fijo
    (`OT_SYNC_TOKEN` del lado de `Informes/`, tiene que matchear
    `SYNC_TOKEN` acá — ambos viven en `.env`, no en `.env.example`). No es
    un script de escritura contra Advertys (la salvaguarda de solo
    lectura no aplica) — Advertys ni se toca, es Informes hablando con
    otra app propia. Se corre a mano después de un `ingest.py` de
    `ordenes_trabajo`, igual de manual que el resto del pipeline hoy; no
    está sumado a `tools/actualizar_todo.py` todavía.
  - `app/routers/sync.py`: valida el bearer token y hace upsert manual
    (get-then-set, no `ON CONFLICT` de Postgres) por `numero_ot` contra
    `ordenes_trabajo_espejo`, más un registro en `sync_log` por corrida
    (éxito o error). El upsert manual es a propósito dialect-agnostic:
    corre igual contra el sqlite descartable de `tools/qa_server.py`
    (skill `qa-ot`) que contra Neon — nunca hizo falta la sintaxis
    específica de Postgres para el volumen real (~300 OT).
    `/api/sync/*` está exento de `AuthMiddleware` (no hay usuario
    logueado en este flujo) y valida su propio token adentro.
  - **Probado end-to-end**: `push.py` contra el server de QA (297 OT
    reales sincronizadas), upsert confirmado corriendo dos veces sobre el
    mismo `numero_ot` (actualiza, no duplica), y rechazo 401 sin token.
    Falta correr `push.py` una vez contra el `ot/` de dev real (Neon) —
    la migración (`c4e8a1f5d2b7_agrega_ordenes_trabajo_espejo_y_sync_log`)
    ya está aplicada ahí.
  - Nadie lee `ordenes_trabajo_espejo` todavía del lado de la UI (ni
    autocompletado de `numero_ot_advertys`, ni nada) — esta vuelta solo
    deja el espejo poblado y sincronizable a demanda. Consumirlo queda
    para cuando haga falta (ej. roadmap ítem 7, autocompletado de OT).

## Quirks conocidos del Google Sheet real (relevado 2026-07-23)

- **Typos reales en "ESTADO"**: aparece "PENDIETE OK" (sic) además de
  "PENDIENTE OK" — reconocer ambos en la migración.
- **"OT" no siempre es un número limpio**: valores como "4086/4110" (dos OT
  en una tarea) o vacío. Si no resuelve a una `ot_interna` real, guardar el
  texto crudo en `ot_ambigua` y flaggear para revisión manual — **ojo,
  esto puede no ser solo ruido de tipeo**: confirmado con Javier
  (2026-07-31) que agrupar varias OT chicas bajo una misma OT de sistema
  es una operación real y querida, así que un caso "4086/4110" puede
  representar dos `ot_interna` reales que ya se pensaban juntas — revisar
  con Javier caso a caso en la migración, nunca descartar ni adivinar.
- **"TIPO DE TAREA" y "RESPONSABLES" son multivalor** en una sola celda
  (coma y "/" respectivamente).
- **Columna "OT DPS"**: la nota original (2026-07-23) decía "casi siempre
  vacía, propósito legacy no claro". Revisado de nuevo el 2026-07-31: en
  las filas más recientes de ALUAR (numero interno 4129 en adelante) ya
  aparece completa con una numeración propia (255, 256, 257...) — es
  exactamente el número de OT de sistema que hoy se empezó a cargar a
  mano, no un campo legacy muerto. Al migrar, este valor (cuando está) es
  el `numero_ot_advertys` inicial de esa `ot_interna` — no se descarta.
- **"FACTURACION" es texto libre sin número de factura** — es exactamente
  el gap que esta app viene a cerrar; no asumir que "FACTURADO" implica que
  existe un número recuperable en algún lado del Sheet (no existe).

## Decisiones confirmadas con Javier (2026-07-31)

- **Hosting: costo cero inicialmente.** Se descarta Render/Railway (mínimo
  ~USD 5-20/mes) y Cloud SQL (sin tier gratis real). Se usa **Cloud Run**
  para la app (escala a cero, sin tráfico no hay costo — mismo ecosistema
  que el Google Workspace del login OAuth) + **Neon.tech** para Postgres
  (tier gratis serverless, no se "duerme" por completo como el free de
  Supabase). Revisar esta decisión cuando el uso crezca o los límites del
  free tier empiecen a doler (cold starts de Cloud Run, tope de storage de
  Neon) — no es una decisión para siempre, es la de arranque.
- **Alcance de datos: solo ALUAR primero.** El Sheet real tiene ~10
  pestañas con templates distintos entre sí (confirmado leyendo el Sheet:
  algunas de 8-9 columnas sin "OT DPS" ni LINK DRIVE, ALUAR con 12). Se
  migra y valida el modelo con ALUAR (el template más completo) antes de
  sumar el resto, uno por vez, mapeando cada template dispar al mismo
  esquema. Hay además una pestaña "Control de horas x cliente" que es un
  timesheet por empleado, no tracking de OT — fuera de alcance de esta
  migración.
- **Creación automática de OT en Advertys: SÍ está en alcance de Fase 1**
  (no queda para Fase 2 como se había asumido originalmente), pero
  **acotada solo al alta del encabezado de la OT** — cliente/anunciante,
  marca, producto, resumen, responsable, equipo. NO incluye crear nada
  a nivel tarea dentro de Advertys: eso equivaldría a dar de alta
  Estimados de Costo (y potencialmente disparar Órdenes de Compra), que
  requiere un entrenamiento del equipo que Javier decidió no encarar
  todavía (confirmado 2026-07-31). Las `tareas` de esta app siguen siendo
  100% internas.
  - El flujo principal es agrupar varias `ot_interna` **antes** de
    generar la OT de sistema (a criterio de quien gestiona) y disparar un
    único alta para el grupo. Tiene que existir también una vía de
    corrección posterior (reasignar el `numero_ot_advertys` de una
    `ot_interna` ya creada) para cuando cambian las cosas — no es
    "agrupás una vez y ya".
  - Esto es la primera escritura de "alta" en todo el proyecto
    `Informes/` (hasta ahora solo existía la transición de cierre en
    `cerrar_ot.py`, aprobada puntualmente) — se trata con el mismo nivel
    de cuidado: relevamiento de solo lectura primero, aprobación
    explícita de Javier antes de ejecutar el primer click real de alta.
  - **Trigger recomendado (default, revisar si Javier prefiere otro):**
    una acción explícita del usuario ("Generar OT en Advertys", un botón,
    no un cambio de estado silencioso) — crear una OT en Advertys implica
    numeración/contabilidad y no es trivial de deshacer, así que se prefirió
    no dispararlo automáticamente ante cualquier cambio de estado que
    alguien toque sin querer.
  - Script nuevo en `Informes/`: `modules/ordenes_trabajo/crear_ot.py` (el
    segundo script de escritura del proyecto, junto a `cerrar_ot.py`,
    mismas salvaguardas — ver `CLAUDE.md` raíz). Solo crea el encabezado
    de la OT, nunca Estimados ni OC. No se escribe una sola línea de este
    script hasta que el relevamiento de abajo esté hecho y aprobado.

## Decisiones confirmadas con Javier (2026-08-06)

- **`numero_interno` de `ot_interna` es siempre puramente numérico** (sin
  prefijo/sufijo) — confirmado, aunque la columna sigue siendo
  `String(20)` (no `Integer`) porque el resto del código la trata como
  texto (comparaciones, `ot_ambigua`, etc.).
- **Numeración de OT interna nueva: autogenerada, no tipeada a mano.**
  Antes, el campo "OT interna" del form de tarea creaba una OT nueva con
  cualquier número que la persona tipeara ahí (necesario para preservar
  los números históricos del Sheet en la migración). Eso ya no es el
  flujo para altas nuevas: el campo pasa a ser buscador (con datalist
  sobre los `numero_interno` existentes) y al lado hay un botón "+ Nueva"
  que pide el próximo número al backend (`GET
  /api/ordenes-trabajo/nuevo-numero`, `MAX(numero_interno::int) + 1`) y
  lo precarga en el campo — la fila en `ot_interna` recién se crea cuando
  se guarda la tarea (mismo `_resolver_ot_interna` de siempre, sin
  cambios), no al tocar el botón. Implementado en
  `app/routers/ordenes_trabajo.py` + `app/templates/tareas/_campo_ot.html`.
  - Conocido y aceptado: es un MAX+1 sin lock explícito, así que dos
    personas apretando "+ Nueva" casi al mismo tiempo podrían llevarse el
    mismo número sugerido; si ambas guardan, la segunda choca con el
    `unique=True` de `numero_interno` (no manejado todavía — hoy da error
    genérico). Con el volumen de uso actual (un puñado de personas
    cargando tareas, no en ráfaga) no se consideró prioritario resolverlo
    con una sequence de Postgres o un lock; revisar si empieza a doler.
- **La OT interna de una tarea, una vez asignada, es definitiva — y nace
  el concepto de tarea "borrador".** Antes, el campo "OT interna" del
  drawer de tarea quedaba siempre editable como buscador de texto, incluso
  en una tarea ya guardada: reescribirlo reasignaba la tarea a otra OT (o
  creaba una nueva) por error. Ahora:
  - ~~Se puede crear una tarea con solo el nombre (`detalle`, ya era el
    único campo obligatorio), sin OT — sirve de ayuda-memoria.~~ Revertido
    2026-09-17: ver "Decisiones confirmadas con Javier (2026-09-17)" abajo
    — OT interna pasó a ser obligatoria siempre, ya no existe la tarea
    "borrador" sin OT.
  - Mientras la tarea no tenga OT asignada (`ot_interna_id` y `ot_ambigua`
    ambos vacíos) — solo alcanzable hoy en datos legado de la migración del
    Sheet, ya no se puede llegar a este estado creando desde la sheet —,
    los selects de Estado y Facturación se ocultan en el drawer (no tiene
    sentido fijarlos todavía).
  - En cuanto se le asigna una OT real (existente o generando un número
    nuevo con "+ Nueva") y se guarda, el campo pasa a mostrarse como caja
    de solo lectura — ya no se puede volver a tocar. Excepción: si quedó
    con `ot_ambigua` sin resolver (caso legado de la migración del Sheet,
    ej. "4086/4110"), el campo sigue editable para poder terminar de
    resolverlo a mano.
  - Nuevo estado `EstadoTarea.ANULADA` + botón "Anular" en el drawer (con
    confirmación). Se deshabilita si la tarea ya está `FINALIZADO` o su
    facturación ya es `FACTURADO`/`PARA_FACTURAR` — no se puede anular
    algo que ya se cerró o ya se está facturando.
  - No toca `ot_interna.numero_ot_advertys` (la reasignación de OT de
    sistema post-alta) — ese campo sigue siendo editable siempre, es una
    decisión distinta y ya tomada (ver más arriba, "Clave de negocio
    confirmada con Javier (2026-07-31)").
  - Implementado en `app/models.py`, `app/labels.py`, `app/viewmodels.py`
    (`puede_anular`, `ot_bloqueada`, `ot_asignada`),
    `app/routers/tareas.py` (`POST /tareas/{id}/anular`),
    `app/templates/tareas/_campo_ot.html` y `_detalle.html`.

## Decisiones confirmadas con Javier (2026-08-20)

- **Mail a responsables desde el drawer de tarea — implementado (Fase 1,
  remitente único).** Botón "Enviar mail" en el footer del drawer de
  tarea (deshabilitado solo si la tarea no tiene ningún responsable
  asignado — no hace falta que tengan mail cargado, ver "borradores"
  abajo) abre una sheet apilada (`app/templates/tareas/_mail_sheet.html`)
  con destinatarios (checkboxes de todos los responsables de la tarea,
  con o sin mail; los sin mail se pueden tildar igual pero quedan
  marcados "sin mail" y no reciben nada al mandar), asunto y cuerpo
  prellenados desde los datos de la tarea (OT, cliente, detalle, link
  Drive) y completamente editables — ahí se redacta el detalle más largo.
  Al mandar, queda guardado en `tarea_mails` (asunto + cuerpo +
  destinatarios + estado + `gmail_message_id`) y se ve en una sección
  "Mails" colapsable dentro del drawer. Envío por tarea individual (no
  agrupado por OT, según lo decidido).
  - **Borradores (sumado 2026-08-20):** aunque ningún responsable tenga
    mail cargado todavía, se puede redactar y "Guardar borrador"
    (`EstadoMail.BORRADOR`, tercer estado además de ENVIADO/ERROR — el
    enum de Postgres no soporta sacar valores, ver downgrade no-op en la
    migración `d3f8a1b4e6c9`) para no perder el trabajo de redacción. La
    próxima vez que se abre "Enviar mail" para esa tarea, si hay un
    borrador guardado se precarga ESE texto (no se regenera el template
    genérico) — así, apenas alguien carga el mail del responsable, el
    texto ya está listo para mandar tal cual quedó redactado.
  - Mecanismo: **Gmail API con OAuth** (no SMTP) desde la cuenta del
    **usuario logueado** (2026-10-26; antes salía todo de un remitente fijo
    del `.env`, y eso hacía que un mail de Emiliana saliera como Javier).
    Cada usuario conecta su Gmail una vez desde el composer ("Conectar
    Gmail" → `/auth/gmail/conectar`): scope `gmail.send`,
    `access_type=offline` + `prompt=consent` (sin eso Google no repite el
    refresh token), `login_hint` con su mail. Reusa el OAuth client del
    login (`AUTH_GOOGLE_*`) y **la misma redirect URI `/auth/callback`**,
    que distingue el flujo por `gmail_next` en la sesión — así no hubo que
    registrar otra URI en Google Cloud. El callback rechaza si eligió otra
    cuenta que la logueada (`?gmail=otra_cuenta`) o si destildó el permiso
    (`?gmail=sin_permiso`); `base.html` muestra el aviso según `?gmail=`.
    El refresh token queda cifrado (Fernet, `MAIL_TOKEN_ENC_KEY`) en
    `usuarios.gmail_refresh_token_enc` (migración `f6a2d8c4e1b9`). Sin
    conexión, "Enviar mail" queda deshabilitado (borrador sí se puede). Si
    Google rechaza el token (revocado) o la clave cambió, se borra la
    conexión y el composer vuelve a ofrecer conectar. "Desconectar" en el
    composer revoca en Google y borra. `tarea_mails.remitente` guarda desde
    qué cuenta salió cada mail (los anteriores se completaron con
    javier@aleste.ar). La firma sugerida es el nombre del usuario.
    `scripts/gmail_authorize.py` y `GOOGLE_CLIENT_ID`/`GOOGLE_CLIENT_SECRET`/
    `GMAIL_*` del `.env` quedaron obsoletos y se sacaron.
  - **Otros responsables (2026-11-12):** además de los responsables de la
    tarea (tildados por defecto), el composer ofrece "Sumar otros
    responsables" con todos los responsables activos que no están en la
    tarea (sin tildar). `_destinatarios` resuelve los ids tildados contra
    toda la tabla `responsables`, no solo `tarea.responsables`. El botón
    "Enviar mail" del drawer ya no exige que la tarea tenga responsables.
  - **Mail obligatorio en responsables (2026-11-12):** no se puede crear un
    responsable sin mail (ni desde el combo de la tarea, que pide nombre +
    mail, ni desde "Gestionar responsables"), y en el gestor no se puede
    vaciar el mail de uno existente. Validación server-side
    (`responsables.mail_valido`); los errores se re-renderizan en el combo o
    el panel. Los responsables legados sin mail siguen existiendo: en el
    gestor su campo de mail queda visible, y volver a "crear" uno existente
    sin mail por el combo le exige cargarlo. En el dropdown de responsables,
    "Gestionar responsables" va primero.
  - **Misma cadena (2026-10-02):** si la tarea ya tiene un mail ENVIADO con
    hilo, el composer muestra un checkbox tildado por defecto "Enviar en la
    misma cadena" (destildar = mail nuevo con asunto libre). Al enviar encadenado
    se manda `In-Reply-To`/`References` y el asunto se fuerza a
    `Re: <asunto original>` (Gmail solo agrupa si coincide); el `threadId`
    solo se manda si el anterior salió de la misma cuenta (es un id de la
    casilla del remitente). `tarea_mails`
    guarda `gmail_thread_id` y `rfc_message_id` (Message-ID que generamos
    nosotros; migración `a1d4c7e9b2f6`). Los mails enviados antes de esto no
    tienen hilo y no sirven de ancla. Ojo: la cadena solo se ve completa en la
    cuenta remitente; cada destinatario ve lo que le llegó a él.

## Decisiones confirmadas con Javier (2026-08-21)

- **Auth con Google OAuth — implementado (roadmap ítem 4).** Toda la app
  queda detrás de login salvo `/auth/*` y `/static/*`
  (`app/auth.py::AuthMiddleware`, montada en `main.py` después de
  `SessionMiddleware` de Starlette — sesión en cookie httponly firmada,
  nunca se guarda un token de Google, solo `user_id`/`email`/`nombre`/`rol`).
  Sin sesión: una request normal redirige a `/auth/login?next=...`; una
  request HTMX (`HX-Request: true`) devuelve `401` + header
  `HX-Redirect: /auth/login` en vez de un redirect plano, porque HTMX solo
  swapea el fragmento target con un redirect normal — no navega la
  página.
  - `app/auth.py::procesar_login(db, claims)` valida `claims["hd"] ==
    "aleste.ar"` y `email_verified` (si no, `DominioNoAutorizado`, no
    crea nada) y hace upsert de `Usuario` por email, actualizando
    `ultimo_login` en cada login. Primera vez que alguien de `@aleste.ar`
    entra, se crea solo con eso — no hay paso de invitación separado
    (el dominio restringido de Google Workspace ya es el gate).
  - ~~`rol_usuario` se guarda en la sesión pero nada lo usa para gatear
    rutas; un cambio de rol o `activo=False` tarda hasta el próximo
    login~~ — **reemplazado 2026-10-14**: el rol (ADMIN gatea Anunciantes y
    Usuarios) y `activo` se leen de la base en cada request, ver "Pantalla
    Usuarios y bloqueo de inactivos (2026-10-14)" al final.
    `request.session["rol"]` sigue escribiéndose pero no se usa para nada.
  - **Credencial OAuth separada de la de Gmail** (histórico: desde
    2026-10-26 el envío de mail usa esta misma credencial web), a propósito:
    `AUTH_GOOGLE_CLIENT_ID`/`AUTH_GOOGLE_CLIENT_SECRET` (nuevos, en vez
    de reusar `GOOGLE_CLIENT_ID`/`GOOGLE_CLIENT_SECRET` de Gmail) porque
    un login por navegador necesita una credencial tipo **"Web
    application"** con redirect URI registrada — la de Gmail es tipo
    "Desktop app" (pensada para el flujo de `gmail_authorize.py`, sin
    redirect URI real) y no sirve para esto.
  - **Falta para que funcione en la práctica (a hacer vos):** crear ese
    segundo OAuth client en el mismo proyecto de Google Cloud que ya
    usás para Gmail, con `http://localhost:8000/auth/callback` como
    redirect URI en dev (sumar la URL de Vercel cuando se despliegue), y
    cargar `SESSION_SECRET` (random, ver `.env.example`),
    `AUTH_GOOGLE_CLIENT_ID` y `AUTH_GOOGLE_CLIENT_SECRET` en `ot/.env` —
    son settings requeridos, la app no arranca sin ellos (a propósito:
    mejor que falle a que arranque con todo abierto por falta de
    config).

## Decisiones confirmadas con Javier (2026-09-17)

- **OT interna, fecha de pedido, tipo de tarea y responsables pasan a ser
  obligatorios siempre en la sheet de tarea** (detalle ya lo era). Revierte
  la decisión de 2026-08-06 que permitía crear una tarea "borrador" con
  solo el detalle, sin OT, como ayuda-memoria — ya no se puede crear ni
  editar una tarea sin completar los 5 campos.
  - Doble capa, no solo cosmética: la sheet bloquea el guardado del lado
    del cliente (`required` nativo en OT interna/fecha/tipo de tarea/
    detalle; el combo de responsables usa un hidden `type="hidden"` que
    queda "barred from constraint validation" por spec HTML, así que ahí
    hace falta un listener de `submit` propio en `app/templates/base.html`
    que lo valida a mano antes de dejar pasar el request de htmx) **y**
    `app/routers/tareas.py::_validar_campos_obligatorios` repite la
    validación server-side (422 si falta algo) para no dejar la puerta
    abierta a quien pegue directo contra `POST/PATCH /tareas` sin pasar
    por la UI.
  - OT interna solo se exige cuando el campo está editable en la sheet —
    si la tarea ya tiene `ot_interna_id` (campo bloqueado, de solo
    lectura) no se vuelve a pedir en el POST/PATCH porque directamente no
    viaja en el form.
  - **Presupuestado pasó de combo Si/No/— a checkbox** (destildado = No,
    tildado = Si) — se pierde el tercer estado "sin dato" (`presupuestado
    IS NULL` en la DB) para carga nueva desde la sheet; datos legado con
    `NULL` siguen existiendo y se muestran como "—" donde ya se leían así
    (ej. tabla de tareas), pero en cuanto se vuelve a guardar esa tarea
    desde el drawer, el checkbox resuelve a un booleano explícito.
  - Implementado en `app/templates/tareas/_detalle.html`,
    `_campo_ot.html`, `_campo_responsables.html`, `app/templates/base.html`
    (validación de submit + sync del checkbox), `public/static/css/app.css` y
    `app/routers/tareas.py`.

## Decisiones confirmadas con Javier (2026-09-21) — Estimados de Costo

- **Alcance confirmado: "una vez creada la OT en Advertys, adentro se hacen
  los Estimados de Costo, y cada Estimado puede incluir una o más
  tareas."** Esto amplía el límite que hasta ahora dejaba `tareas` 100%
  interna a la app (ver "Clave de negocio confirmada con Javier
  (2026-07-31)" más arriba, sección "Alcance inicial de la escritura en
  Advertys") — pero **acotado**: la carga de items (líneas con costo,
  proveedor) dentro de un Estimado **sigue siendo 100% manual en
  Advertys**, igual que ya lo es el encabezado de una Orden de Compra. La
  app no automatiza esa parte ni la releva a fondo (se evaluó relevarla
  creando un Estimado de prueba y descartando el paso, pero Javier lo
  frenó: "esa parte sigue siendo manual", 2026-09-21).
  - Lo que sí aporta la app: un **resumen de Estimado** — una vista propia
    en `ot/` (no un export, no texto para copiar) donde se seleccionan las
    tareas que van a formar parte de un Estimado y se ve una tabla con
    detalle + tipo de tarea de cada una, para tener abierta al lado de
    Advertys mientras se carga el Estimado (encabezado y items) a mano.
    Explícitamente fuera de este resumen por ahora: responsables, link
    Drive, fecha de pedido (se puede sumar después si hace falta, no se
    descartó por diseño sino por alcance inicial).
  - Lo que sí se automatiza: el **alta del encabezado** del Estimado en
    Advertys (no los items) — un botón "Generar Estimado en Advertys" en
    `ot/`, mismo patrón que "Generar OT en Advertys" (acción explícita del
    usuario, nunca disparada por un cambio de estado silencioso).
- **Relevamiento ya hecho (2026-09-18), en modo lectura, contra Advertys
  real** (`Informes/modules/estimados_costos/explore_nuevo_estimado.py`,
  corrido sobre la OT 289 — abrió el formulario y lo cerró sin guardar,
  confirmado que la grilla de Estimados de esa OT no cambió):
  - **El alta es CONTEXTUAL, no suelta**: no hay un botón "Nuevo" en el
    listado global de Estimado Costos (`ViewID=EstimadoCostos_ListView`) —
    ese listado solo tiene Editar/Facturar/Importar/Clonar
    Estimado/Exportar. El único camino real es entrar al detalle de una OT
    (existente o recién creada) y usar el botón **"Nuevo Estimado"** que
    está en la barra "Acciones:" del detalle de la OT (junto a "Lista
    OT"), no dentro de la pestaña "Estimados Costo" en sí.
  - El popup de alta ("Agregar Estimado (ALESTE ADS S.A.)") tiene
    **solo 3 campos**: `Fecha Solicitada` (date, default hoy),
    `Fecha Analisis` (date, default hoy — es el "periodo" AAAAMM que ya
    usa el pipeline de lectura de `estimados_costos`) y `Titulo` (texto
    libre, vacío). Nada de Cliente/Anunciante/Producto/Moneda ahí —
    Advertys los hereda automáticamente de la OT al aceptar. Son 3 inputs
    HTML normales dentro de un iframe propio del popup (ojo si se
    automatiza: hay que ubicar el frame por texto antes de tocar los
    inputs, `document.querySelectorAll` sobre la página principal no los
    encuentra).
  - Pregunta que quedó respondida por este relevamiento: no hace falta
    entrar primero a una pantalla separada de "Estimados" — el flujo
    completo (abrir OT → Nuevo Estimado → completar 3 campos → Aceptar)
    encaja con un único script de escritura, mismo nivel que `crear_ot.py`.
- **Un Estimado puede agrupar tareas de más de una `ot_interna`**, siempre
  que compartan el mismo `numero_ot_advertys` — coherente con la regla ya
  confirmada de que varias OT internas comparten una OT de sistema para no
  duplicar altas (ver 2026-07-31 más arriba). El agrupamiento para armar un
  Estimado se arma **por lote, a criterio manual de quien gestiona**
  (selecciona qué tareas ya cerradas/listas entran en ese Estimado), no un
  Estimado automático por tarea individual — mismo criterio que ya se usa
  para "Generar OT en Advertys".
- **Modelo de datos (implementado 2026-09-21):** tabla `estimados` — id,
  `titulo`, `numero_ot_advertys` (a qué OT de sistema pertenece — no FK a
  una tabla espejo real todavía, ver nota abajo), `numero_estimado`
  (nullable hasta generarse en Advertys), `estado` (`EstadoEstimado`:
  BORRADOR/GENERADO), `creado_por_id`, timestamps. Sin campos de
  costo/monto: eso vive únicamente en Advertys.
  - **FK directo en `tareas.estimado_id`, no tabla puente N:M** (se pensó
    N:M al principio, se descartó al implementar): una tarea se factura
    como un todo (`estado_facturacion` es un único valor por tarea, sin
    facturación parcial modelada) así que no hay caso real de que una
    tarea pertenezca a dos Estimados a la vez — mismo patrón ya usado para
    `tareas.ot_interna_id`.
  - Nota de estado real del código (chequeado 2026-09-21): `ordenes_trabajo_espejo`
    todavía NO existe en `app/models.py` — sigue siendo un campo de texto
    suelto (`OtInterna.numero_ot_advertys: str | None`), no una FK. El sync
    real (roadmap ítem 5) y `crear_ot.py` (ítem 6) siguen sin construirse
    todavía. Esto no bloquea Estimados: las OT ya existen hoy en Advertys
    (creadas a mano por el equipo), así que `crear_estimado.py` puede
    apuntar a un `numero_ot_advertys` ya cargado sin depender de que
    `crear_ot.py` exista primero.
  - Script nuevo en `Informes/`: `modules/estimados_costos/crear_estimado.py`
    (mismo nivel de cuidado que `crear_ot.py`/`cerrar_ot.py` — ver
    salvaguarda en `CLAUDE.md` raíz). Solo el alta de encabezado (3
    campos), nunca items.

## Decisiones confirmadas con Javier (2026-09-22) — Generar OT en Advertys

- **Relevamiento de solo lectura del formulario "Nueva OT" hecho**
  (`Informes/modules/ordenes_trabajo/explore_nueva_ot.py`, corrido contra
  Advertys real: abre el formulario, releva campos y opciones de combo,
  abre el popup de Anunciante y cierra todo sin guardar — confirmado que
  no quedó ninguna OT nueva). Volcado en
  `Informes/exploracion/ot_nuevo_campos.json` y
  `Informes/exploracion/ot_nuevo_opciones_combos.json`. Hallazgos clave:
  - **Autogenerado por Advertys, no se toca:** Nro OT, Estado ("Abierta"),
    F.Abierta (hoy), Abierta por (usuario logueado).
  - **Negocio:** combo con una sola opción real ("PRODUCCION"), ya viene
    preseleccionado.
  - **Resumen:** texto libre.
  - **Anunciante NO es un combo simple** — es un lookup con botón de
    búsqueda que abre un popup en un iframe propio (`Dialog=true` en la
    URL) con un buscador de texto y una grilla de resultados (Id
    Anunciante / Nombre). Hay que buscar y elegir una fila, no alcanza con
    tipear el nombre en el campo. **Gatea por cascada** a Producto y
    Contacto Anunciante (quedan vacíos hasta elegir un Anunciante).
  - **Centro Costo** es un combo fijo de 4 valores: `ADMINISTRACION`,
    `AGENCIA - ESTRUCTURA`, `CREATIVIDAD - PRODUCCION`, `MEDIOS` — no
    dependen del cliente elegido.
  - **Equipo** es otro combo fijo: `ALUAR-LA RESPUESTA`, `Area Beta`,
    `Equipo Grafica`, `Riádigos`.
  - **Tag** es un combo fijo pero de valores que parecen libres/por
    campaña (ej. "Campaña Donación de sangre", "DENARI") — no hay un
    conjunto cerrado de tags "correctos" por cliente.
  - **Contacto Anunciante** es un contacto del lado del **cliente**
    (cascada de Anunciante), no un responsable interno de la agencia — el
    plan original ("cliente/anunciante, marca, producto, resumen,
    responsable, equipo", ver "Decisiones confirmadas con Javier
    (2026-07-31)" arriba) asumía un campo "responsable" que en la práctica
    no existe tal cual en el formulario real; lo más parecido es este
    contacto externo, no un usuario interno.
- **Decisión: qué completa `crear_ot.py` y qué no.**
  - **Centro Costo es obligatorio siempre** — no hay un default seguro
    por cliente, lo elige quien genera la OT en el momento (parámetro
    obligatorio del script, y futuro campo obligatorio en el botón
    "Generar OT en Advertys" de `ot/`).
  - **Equipo es opcional** — si no se pasa, queda en N / D.
  - **Producto, Tag y Contacto Anunciante quedan siempre sin completar**
    — se cargan a mano en Advertys después si hace falta, mismo criterio
    que ya se usa para los items de Estimados.
- **Script `Informes/modules/ordenes_trabajo/crear_ot.py` escrito**
  (2026-09-22, mismo nivel de cuidado que `crear_estimado.py`/
  `cerrar_ot.py`): busca y selecciona el Anunciante por el popup (corta
  con error si la búsqueda no resuelve a exactamente una fila, nunca
  asume), completa Resumen + Centro Costo + Equipo (opcional), clickea
  "Guardar" y lee el número de OT nuevo directo del campo Nro OT (a
  diferencia de `crear_estimado.py`, ese campo está en la misma página
  así que no hace falta comparar grillas antes/después).
  `python -m modules.ordenes_trabajo.crear_ot "<anunciante>" "<resumen>" "<centro_costo>" [--equipo "<equipo>"]`.
  **Todavía no se corrió contra Advertys real** — falta tu confirmación
  explícita (con un Anunciante/Resumen/Centro Costo reales para la
  primera prueba) antes del primer alta real, no hay ambiente de prueba
  separado.
- ~~Pendiente, mismo problema abierto que con Estimados: cómo dispara el
  botón "Generar OT en Advertys" de esta app la ejecución de
  `crear_ot.py`~~ — **resuelto para OT (2026-09-23), ver sección siguiente**
  ("solicitud + corrida manual": la app arma el pedido, nunca corre el
  script). El mismo trade-off para Estimados (botón "Generar Estimado en
  Advertys") sigue sin resolverse — se decidió enfocar primero en OT
  porque `crear_ot.py` ya estaba escrito y probado.

## Decisiones confirmadas con Javier (2026-09-23) — Producto pasa a obligatorio

- **Primera corrida real de `crear_ot.py` (Anunciante ALUAR, Resumen
  "Prueba 123", Centro Costo CREATIVIDAD - PRODUCCION) reveló dos bugs
  contra el relevamiento original de `explore_nueva_ot.py`:**
  1. El popup de búsqueda de Anunciante no siempre espera un click en
     "Aceptar" — a veces el click en la fila ya dispara el postback y
     cierra el iframe solo (el relevamiento original nunca probó el flujo
     completo de selección, solo abría y cerraba el popup con Escape).
     Corregido en `seleccionar_anunciante`: tolera que el frame quede
     detached y valida releyendo el campo del formulario principal.
  2. **Advertys exige completar Producto para poder Guardar** ("Falta
     Producto") — contradice la decisión original (2026-09-22) de dejarlo
     siempre sin completar. Ninguna OT llegó a crearse en ninguno de los
     dos intentos (el segundo cortó antes de Guardar, con el error de
     validación, sin persistir nada).
- **Decisión: Producto pasa a ser obligatorio**, tanto en `crear_ot.py`
  como (a futuro) en el formulario de "Generar OT en Advertys" de esta
  app — el conjunto obligatorio queda **Anunciante, Resumen, Producto y
  Centro Costo** (Equipo sigue opcional).
- **Producto es un catálogo propio de cada Anunciante** (combo en
  cascada, no una lista fija global como Centro Costo) — hay que
  relevarlo cliente por cliente a mano, no se puede asumir ni adivinar.
  Nuevo script de solo lectura
  `Informes/modules/ordenes_trabajo/explore_producto_por_anunciante.py`
  (abre el form "Nuevo", selecciona el Anunciante, lee las opciones del
  combo Producto, cierra sin Guardar) vuelca el resultado en
  `Informes/modules/ordenes_trabajo/productos_por_anunciante.json`, que
  `crear_ot.py` usa para validar el parámetro `producto` cuando el
  Anunciante ya está relevado ahí (si no está, no bloquea — deja que
  Advertys sea la última palabra, para no trabar altas de clientes
  nuevos por falta de relevamiento previo).
  - **Relevado hasta ahora: ALUAR** (9 productos, ver el JSON). Falta
    relevar el resto de los clientes — se suma uno por uno a medida que
    haga falta generar una OT para ellos (mismo criterio incremental que
    "Alcance de datos: solo ALUAR primero" de la migración del Sheet).
- **Probado contra Advertys real (2026-09-23, con tu OK explícito):**
  `python -m modules.ordenes_trabajo.crear_ot "ALUAR" "Prueba 123"
  "INSTITUCIONAL" "CREATIVIDAD - PRODUCCION"` creó la **OT 298**
  correctamente de punta a punta (Anunciante resuelto por el popup,
  Producto y Centro Costo seleccionados, Guardar, número leído del
  campo). Los dos intentos previos (sin Producto) habían fallado antes de
  Guardar sin dejar nada creado. Pendiente: que vos anules/borres la OT
  298 de prueba en Advertys cuando quieras (no lo hace este agente, mismo
  criterio que el Estimado 558 de prueba).

## Decisiones confirmadas con Javier (2026-09-23) — Solicitud de alta en Advertys (UI)

- **Resuelto el "cómo dispara el botón" para OT: "solicitud + corrida
  manual"** (opción elegida sobre "subprocess local como MVP" -- ver
  discusión en la sección "Decisiones confirmadas con Javier (2026-09-22)
  — Generar OT en Advertys" arriba). Motivo: `ot/` va a Cloud Run (roadmap
  ítem 8) y las credenciales de Advertys nunca se copian acá (ver
  "Relación con `Informes/` y con Advertys"), así que un subprocess local
  sería trabajo tirado apenas se despliegue. La app nunca corre
  `crear_ot.py` ni va a correrlo.
- **Modelo nuevo: `SolicitudAltaOt`** (`app/models.py`, migración
  `a5c9e2f4b8d1_agrega_solicitudes_alta_ot`) — `anunciante`, `resumen`,
  `producto`, `centro_costo`, `equipo` (nullable), `estado`
  (`PENDIENTE`/`RESUELTA`), `numero_ot_advertys` (nullable hasta
  resolverse), `creado_por_id`, timestamps. `OtInterna.solicitud_alta_id`
  (FK nullable) agrupa qué OT internas quedan bajo un mismo pedido --
  mismo patrón que `Tarea.estimado_id` → `Estimado`.
- **Flujo implementado** (`app/routers/ordenes_trabajo.py`,
  `app/templates/ordenes_trabajo/list.html` +
  `app/templates/ordenes_trabajo/solicitudes.html`):
  1. En el listado de OT internas, el panel de selección en lote suma un
     tercer modo "Generar OT en Advertys" (junto a "Cargar número" y
     "Asignar a una ya usada") -- pide Resumen, Producto (texto libre,
     catálogo por Anunciante todavía no vive acá) y Centro Costo
     (obligatorio, combo fijo de 4 valores), Equipo opcional (combo fijo
     de 4 valores). El Anunciante NO se tipea: se toma de
     `cliente.anunciante_advertys` de las OT internas tildadas, que tienen
     que ser todas del mismo cliente (`POST /ordenes-trabajo/generar-ot`
     corta con 422 si no).
  2. Eso crea una `SolicitudAltaOt` PENDIENTE y redirige a
     `/ordenes-trabajo/solicitudes` -- un listado de pedidos con los datos
     confirmados, un botón "Copiar" con la línea exacta de
     `crear_ot.py` lista para pegar en la terminal de `informes/`, y un
     campo para cargar el número de OT resultante
     (`POST /ordenes-trabajo/solicitudes/{id}/resolver`) que propaga
     `numero_ot_advertys` a todas las OT internas del pedido de una. Hay
     también "Cancelar pedido" (`.../cancelar`) para pedidos tipeados mal,
     que libera las OT internas para armar otro.
  3. El listado de OT internas suma un link "Solicitudes de alta
     pendientes" con contador (junto al filtro "Sin OT de sistema" ya
     existente) para no perder de vista pedidos sin resolver.
- **Validado con el server descartable de QA** (`tools/qa_server.py
  --reset`, no contra Neon real): armar solicitud con 2 OT internas
  ALUAR, ver el comando generado, resolver con un número de prueba y
  confirmar que se propagó a ambas OT internas (`compartida con 1 OT
  interna más`) -- flujo completo probado por navegador, no solo capturas.
  Suite de tests (`pytest`, 30 casos) sigue en verde.
- **Mismo patrón queda disponible para Estimados** (la decisión pendiente
  de "Generar Estimado en Advertys" que seguía abierta) pero no se tocó
  todavía -- explícitamente fuera de esta vuelta, Javier pidió enfocar en
  OT primero.

## Decisiones confirmadas con Javier (2026-09-24) — Sección Facturación

- **Habilitada la sección "Facturación" del sidebar** (antes placeholder
  deshabilitado "todavía no construido") — primera pieza de la vista
  `/facturacion/listas` prevista en el roadmap ítem 7, con la condición de
  negocio confirmada por Javier: **una tarea entra a la cola de facturación
  cuando tiene OT de sistema asignada Y está agrupada en un Estimado** —
  porque Advertys, cuando exista el script de alta automática, va a
  facturar por Estimado (no tarea por tarea), así que agrupar por ahí es lo
  que después va a mapear 1 a 1 con esa facturación.
  - Implementado en `app/routers/facturacion.py` (nuevo router, montado en
    `main.py`) + `app/templates/facturacion/list.html` y `_grupos.html`.
    `GET /facturacion` arma la cola agrupando por `Estimado` las tareas con
    `estimado_id` no nulo Y `ot_interna.numero_ot_advertys` no nulo (ambas
    condiciones explícitas, aunque hoy la segunda ya suele venir implícita
    de la primera por cómo `estimados.py` valida el alta — se chequea igual
    por si `numero_ot_advertys` de la OT interna se reasigna después).
  - Cada grupo (Estimado) se muestra como card con sus tareas y el mismo
    `<select class="chip-fac">` de facturación por tarea que ya existía en
    la tabla de Tareas (mismo componente visual, mismo enum
    `EstadoFacturacion`) — `POST /facturacion/tareas/{id}/estado` actualiza
    el estado y reusa el patrón de `tareas.py` para re-renderizar solo el
    fragmento (`facturacion/_grupos.html`) vía htmx.
  - Grupos ordenados con los que tienen tareas pendientes primero
    (`pendientes` desc, después `titulo`) — para que lo que falta accionar
    quede arriba.
  - **Gotcha de implementación (htmx out-of-band + `{% include %}`):** el
    kicker del header (`ALUAR · N Estimados en cola · M tareas pendientes`)
    necesita actualizarse en vivo cuando cambia el estado de una tarea, pero
    vive fuera del contenedor que hace swap (`#lista-facturacion`). Poner el
    `<div hx-swap-oob="true">` del kicker *dentro* de `_grupos.html` rompe
    todo: como esa plantilla también se renderiza con `{% include %}` en la
    carga normal de página, el id del kicker queda duplicado en el HTML
    inicial y el navegador vacía ambos nodos. Solución: el `<div
    hx-swap-oob>` del kicker se arma aparte, solo en la respuesta del POST
    (`HTMLResponse` con el fragmento renderizado + el div oob concatenado a
    mano, mismo patrón que `_tabla_y_cerrar_drawer` en `tareas.py`) — nunca
    dentro de la plantilla que también se incluye en la carga normal.
  - QA funcional contra `ot/tools/qa_server.py --reset`-style (server
    descartable, se resetea al reiniciar sin flag): armado un Estimado
    desde una OT con OT de sistema real, confirmado que aparece en
    `/facturacion`, que cambiar el estado de facturación de una tarea
    actualiza la card y el kicker del header en vivo, y probado con dos
    Estimados a la vez para el orden de las cards. Suite `pytest` (30 casos)
    sigue en verde — sin tests nuevos para este router todavía (pendiente,
    no bloqueante).
  - **Fuera de esta vuelta:** ningún botón de "marcar Estimado completo
    como facturado" en lote, ni el script `.py` que va a automatizar el
    alta de la factura en Advertys por Estimado (ese es el próximo paso
    real, todavía no arrancado — hoy la cola es de lectura + edición manual
    del estado de facturación por tarea, como ya existía en Tareas/OT).

## Decisiones confirmadas con Javier (2026-09-24) — Alta de Estimado en Advertys

- **Resuelto el "cómo dispara el botón" para Estimados, mismo patrón "solicitud
  + corrida manual" que OT** (ver "Decisiones confirmadas con Javier
  (2026-09-23) — Solicitud de alta en Advertys (UI)" arriba) — decisión
  pendiente desde el 2026-09-22, ahora cerrada. Punto clave que ajustó el
  diseño respecto a OT: **una OT de sistema puede tener varios Estimados en
  paralelo** (confirmado con Javier), así que el pedido de alta cuelga del
  **Estimado local** (ya es la unidad de agrupamiento de tareas en la app),
  no de la OT de sistema — dos Estimados de la misma OT arman y resuelven
  pedidos totalmente independientes.
- **Modelo nuevo: `SolicitudAltaEstimado`** (`app/models.py`, migración
  `f3c8a2e1b9d4_agrega_solicitudes_alta_estimado`) — a diferencia de
  `SolicitudAltaOt`, no duplica título ni OT de sistema (ya viven en el
  `Estimado` que referencia): solo `fecha_solicitada`/`fecha_analisis`
  (ambas opcionales, texto libre D/M/AAAA, tal cual las recibe
  `crear_estimado.py` -- vacías, Advertys precarga "hoy"), `estado`
  (`EstadoSolicitudAltaEstimado`: PENDIENTE/RESUELTA), auditoría.
  `Estimado.solicitud_alta_id` (FK nullable) es el lado que engancha, mismo
  patrón que `OtInterna.solicitud_alta_id` → `SolicitudAltaOt`.
- **Tres caminos en el detalle de un Estimado BORRADOR**
  (`app/templates/estimados/detalle.html`, card "Alta en Advertys"):
  1. **Cargar número** (`POST /estimados/{id}/cargar-numero`) — pega a mano
     un `numero_estimado` ya existente (creado por otro lado), sin pasar por
     solicitud. Pone el Estimado en GENERADO directo.
  2. **Generar Estimado en Advertys** (`POST
     /estimados/{id}/generar-en-advertys`) — arma una `SolicitudAltaEstimado`
     PENDIENTE (fechas opcionales) y redirige a `/estimados/solicitudes`.
  3. Desde ahí, **`/estimados/solicitudes/{id}/resolver`** (pegar el
     `numero_estimado` que devolvió correr `crear_estimado.py` a mano) o
     **`.../cancelar`** (libera el Estimado para reintentar, borra la
     solicitud) — mismo patrón exacto que `/ordenes-trabajo/solicitudes`,
     incluye el botón "Copiar comando" con la línea lista para pegar en
     `informes/` (`_comando_crear_estimado` en `app/viewmodels.py`).
  - Implementado en `app/routers/estimados.py` +
    `app/templates/estimados/solicitudes.html` (nueva) + link "Solicitudes
    de alta" con contador de pendientes en `estimados/list.html`, mismo
    patrón visual que la página equivalente de OT internas.
- **QA funcional contra `ot/tools/qa_server.py`** (server descartable,
  reseteado antes de la corrida): probados los tres caminos -- "Generar
  Estimado en Advertys" con fecha de análisis retroactiva (comando generado
  verificado carácter por carácter contra la firma real de
  `crear_estimado.py`), resolver con número de prueba (propaga a
  `numero_estimado` + estado GENERADO), "Cargar número" directo sin
  solicitud, y "Cancelar pedido" (libera el Estimado, confirmado que vuelve
  a mostrar el formulario de alta). Probado explícitamente el caso que
  motivó el diseño: dos Estimados de la misma OT de sistema 260, cada uno
  con su propio pedido resuelto por separado (Estimado N° 999-QA y 1002).
  Suite `pytest` (30 casos) sigue en verde.

## Decisiones confirmadas con Javier (2026-09-24) — Multi-cliente y Cliente↔Anunciante

- **Se activaron el resto de los clientes del sidebar** (FATE, Consultatio,
  Nordelta, FAA — antes placeholders deshabilitados "todavía no migrado")
  para que el equipo les pueda cargar tareas nuevas, **sin migrar historial**
  (eso sigue siendo alcance de `scripts/migrar_sheet.py`, roadmap ítem 3,
  todavía sin construir). Hasta esta vuelta toda la app estaba hardcodeada
  a un único cliente (ALUAR) — no existía ningún filtro por cliente en
  ningún lado del backend.
  - Nuevo mecanismo: cliente activo elegido en el sidebar, persistido en
    cookie (`cliente_id`, mismo patrón que `tema`/`sidebar`/`densidad`) vía
    `GET /clientes/{id}/activar` (`app/routers/clientes.py`, `app/
    cliente_ctx.py::cliente_activo`). Filtra `/tareas` y decide bajo qué
    cliente se crea una OT interna nueva (`_resolver_ot_interna`, antes
    hardcodeado a `Cliente.nombre == "ALUAR"`).
  - ~~La numeración de OT interna sigue siendo una secuencia global
    compartida entre clientes~~ — **revertido 2026-10-14**: cada anunciante
    numera por su cuenta (ver "Numeración por anunciante y ABM de
    anunciantes (2026-10-14)" al final).
  - El sidebar (lista de clientes + contador de tareas) se arma con un
    Jinja `context_processor` (`app/templating.py::_contexto_clientes`) en
    vez de repetirlo en cada router — resuelve `get_db` a mano respetando
    `app.dependency_overrides` (necesario para que seguiera funcionando
    bajo el `db_session` fixture de los tests).
  - **Fuera de esta vuelta:** Estimados, Facturación y "Generar OT en
    Advertys" ya funcionan genéricamente por cliente (cuelgan de
    `ot_interna.cliente`), pero `/ordenes-trabajo` (el listado de OT
    internas) sigue sin filtrar por cliente activo — muestra todas mezcladas
    a propósito, no se tocó todavía.

- **Cliente↔Anunciante de Advertys: NO es 1 a 1.** Al ir a completar el
  Anunciante real de los clientes nuevos, relevando en modo lectura la
  tabla maestra "Clientes" de Advertys (Entidades > Generales > Clientes >
  Clientes, `ViewID=Cliente_ListView` — nuevo script
  `Informes/modules/ordenes_trabajo/explore_lista_clientes.py`, screenshots
  en vez de scraping de grilla porque el id de tabla de DevExpress ahí es
  dinámico por sesión) se confirmó que **un cliente de esta app puede
  corresponder a varios Anunciantes reales de Advertys** — ej. FATE son
  6 Anunciantes separados (`FATE S.A.I.C.I.`, `FATE - AGRICOLA`,
  `FATE - AUTO Y CAMIONETA`, `FATE - MARKETING`, `FATE - PUNTOS DE VENTA`,
  `FATE - TRANSPORTE`). El campo único `Cliente.anunciante_advertys` (con
  el que se había cargado ALUAR de arranque, y con un valor además
  **incorrecto/abreviado**: `"ALUAR ALUMINIO ARG."` en vez del real
  `"ALUAR ALUMINIO ARGENTINO SOCIEDAD ANONIM"`) no alcanzaba para
  representar esto.
  - **Modelo nuevo: tabla `cliente_anunciantes`** (1 a N contra `clientes`
    — ver "Modelo de datos" arriba), migración
    `e332c0e4f95d_agrega_cliente_anunciantes` (backfillea el valor único
    viejo antes de dropear la columna; en prod se pisó después con los
    valores reales relevados).
  - **`POST /ordenes-trabajo/generar-ot` deja de derivar el Anunciante
    automáticamente** del cliente (antes exigía que todas las OT internas
    tildadas compartieran el mismo `anunciante_advertys`, lo cual en la
    práctica solo funcionaba porque había un único valor por cliente). Ahora
    valida que compartan el mismo **cliente** (no anunciante) y el
    Anunciante pasa a ser un campo de texto libre obligatorio en el panel
    ("Generar OT en Advertys"), con un `<datalist>` que sugiere los
    Anunciantes ya conocidos de ese cliente (`cliente_anunciantes`, mapa
    `{cliente_id: [anunciante,...]}` embebido en la página) — si el cliente
    tiene exactamente uno conocido se precarga solo, si tiene varios el
    campo queda vacío para elegir a mano.
  - **Datos reales cargados en producción (2026-09-24):** ALUAR (corregido
    al nombre completo), los 6 de FATE, `CONSULTATIO S.A.` (Consultatio —
    ojo, en el historial de `ordenes_trabajo.anunciante` de `Informes/`
    aparece también como `"Consultatio"` sin sufijo societario en algunas
    filas viejas, tratado como variante/typo, no como Anunciante real
    aparte — la tabla maestra "Clientes" solo tiene `CONSULTATIO S.A.`),
    `NORDELTA S.A.` (Nordelta — sin confundir con `Asociación Vecinal
    Nordelta S.A. - AVN`, un Cliente/Anunciante real pero distinto). **FAA
    quedó sin ningún Anunciante cargado** — no aparece ni en la tabla
    "Clientes" de Advertys ni en el historial de `ordenes_trabajo.anunciante`
    — se releva cuando haga falta generar la primera OT real para ese
    cliente (mismo criterio incremental que `productos_por_anunciante.json`).
  - Durante este relevamiento, un click en un link de menú de Advertys
    (buscando el listado de "Anunciante") aterrizó por error en un
    formulario de alta de Anunciante **en blanco** (`ViewID=
    Anunciante_DetailView&NewObject=true`) — nunca se tocó "Guardar", no se
    creó nada, pero quedó registrado acá por la salvaguarda de solo lectura
    de `Informes/CLAUDE.md`: ese link de menú (id tipo
    `Vertical_SHC_Menu_DXI0iNN_T`) resultó ser un índice alfabético de
    accesos directos de "alta rápida" por entidad, no una navegación segura
    — para releer cualquier listado maestro de Advertys, navegar por URL
    directa (`ViewID=<Entidad>_ListView`), no por ese menú.

## Roadmap inmediato

1. ~~Relevamiento de solo lectura del formulario "Nueva OT" en Advertys~~
   — hecho (2026-09-22, ver "Decisiones confirmadas con Javier
   (2026-09-22) — Generar OT en Advertys" abajo).
2. ~~Modelo de datos (`models.py` + primera migración de Alembic) y CRUD
   básico de tareas~~ — hecho, y bastante más allá de lo mínimo (mail a
   responsables con borradores, anular tarea).
3. `scripts/migrar_sheet.py` en modo dry-run contra la pestaña ALUAR del
   Sheet real, revisar el CSV de filas flaggeadas con Javier antes de
   `--commit` (casos reales ya vistos: OT compuesta "4086/4110",
   "9119 - 1602", filas sin número de OT).
4. ~~Auth con Google OAuth restringido a `@aleste.ar`~~ — implementado
   2026-08-21 (ver "Decisiones confirmadas con Javier (2026-08-21)"
   arriba); falta que vos cargues las credenciales reales en `.env` para
   que funcione en la práctica.
5. ~~Sync `ordenes_trabajo` ↔ `ordenes_trabajo_espejo` (script en
   `Informes/` + endpoint acá)~~ — hecho y probado (2026-09-22, ver
   "Relación con `Informes/` y con Advertys" arriba). Falta correr
   `push.py` una vez contra Neon real (solo probado contra QA hasta
   ahora) y, más adelante, consumir el espejo desde algún lado de la UI.
6. ~~`crear_ot.py`~~ — escrito (2026-09-22) y **probado con éxito contra
   Advertys real** (2026-09-23, OT 298 de prueba, ver "Decisiones
   confirmadas con Javier (2026-09-23) — Producto pasa a obligatorio"
   arriba). Producto resultó ser un campo obligatorio no previsto en el
   relevamiento original — ya está sumado como parámetro, validado contra
   un catálogo por-cliente relevado a mano (`productos_por_anunciante.json`,
   solo ALUAR por ahora). ~~Sigue sin resolverse cómo el botón "Generar OT
   en Advertys" de la UI dispara este script~~ — resuelto (2026-09-23,
   patrón "solicitud + corrida manual", ver "Decisiones confirmadas con
   Javier (2026-09-23) — Solicitud de alta en Advertys (UI)" arriba): el
   botón arma el pedido, vos corrés `crear_ot.py` a mano y pegás el
   número. Mismo trade-off sigue abierto para el botón de Estimados.
7. UI: vista unificada filtrable, vista por cliente, alta/edición de tarea
   con autocompletado de OT + botón "Generar OT en Advertys". ~~Vista
   `/facturacion/listas`~~ — primera versión hecha (2026-09-24, ver
   "Decisiones confirmadas con Javier (2026-09-24) — Sección Facturación"
   arriba): cola agrupada por Estimado, lectura + edición manual del estado
   de facturación por tarea. Falta el script de alta automática de factura
   en Advertys (ver nota de alcance ahí mismo).
8. Deploy en Cloud Run + Neon — con OK explícito de Javier antes de
   desplegar.
9. **Estimados de Costo** (agregado 2026-09-21, ver decisiones arriba) —
   no depende de (5)/(6), puede avanzar en paralelo apuntando a OT ya
   existentes en Advertys:
   - ~~Modelo de datos: tabla `estimados` + FK `tareas.estimado_id`~~ —
     hecho (`app/models.py` + migración `agrega_estimados`).
   - ~~UI: selección de tareas (de una o varias `ot_interna` que compartan
     `numero_ot_advertys`) → vista de "resumen de Estimado" (detalle + tipo
     de tarea) para tener al lado de Advertys~~ — hecho (`app/routers/
     estimados.py` + `app/templates/estimados/`, botón "Armar Estimado" en
     `ordenes_trabajo/detalle.html` cuando la OT ya tiene OT de sistema,
     ítem de sidebar propio). QA funcional + visual contra el server
     descartable de `ot/tools/qa_server.py` (2026-09-21): alta, agregar,
     quitar tareas, listado — todo probado, sin errores de servidor ni de
     layout. Falta agregar validación de campos obligatorios espejo del
     lado del cliente (hoy solo hay un `alert()` de JS, no bloqueo nativo
     como en la sheet de tarea) si llega a hacer falta más adelante.
   - ~~Script de escritura `Informes/modules/estimados_costos/
     crear_estimado.py`~~ — hecho (2026-09-22): alta de encabezado
     únicamente (Fecha Solicitada, Fecha Analisis, Titulo), mismo nivel de
     cuidado que `crear_ot.py`/`cerrar_ot.py` (solo clickea "Nuevo
     Estimado" y "Aceptar", nunca toca un estimado existente). Recupera el
     número de Estimado que asigna Advertys comparando la grilla antes/
     después del alta (el popup no lo muestra).
     **Probado contra Advertys real (2026-09-22, con tu OK explícito):**
     `python -m modules.estimados_costos.crear_estimado 258 "PRUEBA -
     Claude Code"` sobre la OT 258 (la reabriste vos para la prueba —
     estaba Anulada) creó el **Estimado N° 558** correctamente. El alta en
     sí funcionó a la primera; lo que falló fue la lectura posterior del
     script (la grilla se repinta async tras el postback, un solo
     `wait_for_timeout` fijo no le daba tiempo) — se reemplazó por un
     polling de hasta 10s, sin volver a correr todavía contra Advertys
     para no dejar un tercer estimado de prueba en la OT 258. Pendiente:
     que vos anules/borres el Estimado 558 de prueba en Advertys cuando
     quieras (no lo hace este agente).
   - ~~Decisión pendiente (2026-09-22): cómo dispara el botón "Generar
     Estimado en Advertys" de esta app la ejecución de ese script.~~ —
     **resuelto (2026-09-24), mismo patrón "solicitud + corrida manual" que
     OT** (ver "Decisiones confirmadas con Javier (2026-09-24) — Alta de
     Estimado en Advertys" arriba): el botón arma el pedido
     (`SolicitudAltaEstimado`), vos corrés `crear_estimado.py` a mano y
     pegás el número en `/estimados/solicitudes`. Ajuste clave sobre el
     patrón de OT: el pedido cuelga del Estimado local, no de la OT de
     sistema, porque una OT de sistema puede tener varios Estimados en
     paralelo.

## Rendimiento y backups (2026-10-01)

- **Región:** la función de Vercel corre en `gru1` (São Paulo) porque la base de
  producción (Neon) está en `sa-east-1`. Producción y desarrollo NO están en la
  misma región (dev: `us-east-2`) — medir latencia contra `.env.prod`, no `.env`.
  Se llegó ahí con la cabecera `Server-Timing` (`app/timing.py`: total, tiempo y
  cantidad de queries de cada respuesta).
- **Estáticos:** viven en `public/static/` (el CDN de Vercel los sirve sin pasar
  por Python) con `Cache-Control: immutable`; el `?v=` depende del deploy
  (`templating.static_version`), no del mtime.
- **Neon Free se suspende a los 5 min** y el primer query tarda varios segundos.
  `GET /auth/despertar` (público, `SELECT 1`, 1 vez cada 20 s por instancia) lo
  llama la página de login para despertar la base mientras la persona se loguea.
- **Ping en horario laboral:** `GET /auth/mantener` (público, 204) hace `SELECT 1`
  solo de lunes a viernes de 7:30 a 19:30 (hora de Argentina, UTC-3 fijo); fuera
  de ese horario responde 204 sin tocar la base (cabecera `X-Mantener`: `ok` o
  `fuera-de-horario`). Lo llama un cron EXTERNO cada 4 min — no el cron de Vercel
  (en Hobby es 1 vez por día) ni GitHub Actions (mínimo 5 min y con demoras: Neon
  se suspende a los 5 min). Configuración en cron-job.org (gratis): URL
  `https://ot-sand-iota.vercel.app/auth/mantener`, método GET, cada 4 minutos,
  lunes a viernes de 08:00 a 19:00, zona horaria America/Argentina/Buenos_Aires.
  Por qué el límite horario va en el servidor: Neon Free incluye 100 CU-horas/mes;
  con la base despierta 24 h serían ~180 (0,25 CU x 730 h) y se agotaría el cupo.
  En horario laboral son ~60 CU-horas/mes. Mirar el consumo en la consola de Neon
  (Billing/Usage) tras el primer mes.
- **Backups** (`.github/workflows/backup-neon.yml`, raíz del repo): `pg_dump`
  diario a las 03:17 (hora Argentina), cifrado con GPG y guardado 30 días como
  artefacto de Actions. Neon Free solo guarda 6 h de historial.
  - Secrets necesarios: `NEON_DATABASE_URL` (URL **directa**, sin `-pooler`) y
    `BACKUP_PASSPHRASE` (guardarla también en un gestor de contraseñas).
  - Restaurar: bajar el artefacto, `gpg -o ot.dump -d ot-AAAA-MM-DD.dump.gpg`,
    y `pg_restore --no-owner --no-acl --clean --if-exists -d "<URL destino>" ot.dump`.
    **Probar la restauración contra una base vacía antes de necesitarla.**
  - Prueba automatizada: `.github/workflows/restaurar-prueba-neon.yml` (a mano,
    "Run workflow"). Baja el último backup exitoso, lo descifra, lo restaura sobre
    una base DESCARTABLE y compara tabla por tabla con producción (resumen en la
    corrida). Necesita el secret `NEON_RESTORE_TEST_URL` = URL directa de un
    proyecto NUEVO y vacío de Neon (no una rama de producción: una rama copia los
    datos del padre y la prueba no probaría nada). Se niega a correr si ese host
    coincide con el de producción porque restaura con `--clean`.

## Anular tarea: no se anulan las facturadas (2026-10-07)

Una tarea con facturación `FACTURADO` o `PARA_FACTURAR` **no se puede
anular**: el botón queda deshabilitado con el motivo y `POST
/tareas/{id}/anular` devuelve 409 (decisión de Javier; reemplaza lo de "Anular
habilitado con advertencia" para esos dos estados). Una tarea `FINALIZADO` sin
facturación sí se anula, con advertencia. Lógica en
`app/viewmodels.py::motivo_no_anulable`/`puede_anular`.


## Catálogo de Productos de Advertys (2026-10-13)

El combo Producto del alta de OT (panel "Generar OT en Advertys" en
`/ordenes-trabajo`) se precarga con el catálogo real de Advertys
(Entidades > Generales > Productos > Producto), filtrado por el Anunciante
que se escribe. Flujo: `informes/` (`python -m modules.productos.export` y
`.ingest`) lo baja y lo guarda en la tabla `productos` de `advertys.db`;
`python -m modules.sync_tareas_app.push` lo manda a `POST /api/sync/productos`
y queda en `productos_advertys` (reemplazo total: lo deshabilitado o borrado en
Advertys desaparece; una lista vacía se rechaza). Solo trae productos
**Habilitados** (lo que ofrece Advertys al dar de alta una OT).

**2026-10-14: Producto es un `<select>` cerrado y el Anunciante ya no se
tipea** (decisión de Javier). El cliente es el **activo del sidebar** y el
combo lista solo los productos de los Anunciantes de Advertys de ese cliente,
agrupados por Anunciante cuando son varios (FATE: 6). El Anunciante del pedido
sale del Producto elegido (es el nombre real que `crear_ot.py` busca en
Advertys). La relación Cliente ↔ Anunciante se infiere en `app/anunciantes.py`
además de `cliente_anunciantes`: palabras del cliente como prefijo de las del
Anunciante ("ALUAR" → "ALUAR ALUMINIO ARGENTINO SOCIEDAD ANONIM", "Nordelta"
→ "NORDELTA S.A." pero no "Asociación Vecinal Nordelta"), o siglas: **FAA =
"FUNDACIÓN AURORA AUSTRAL"**. `POST /ordenes-trabajo/generar-ot` rechaza (422)
OT internas de otro cliente que el del sidebar y un Producto que no sea del
catálogo de ese cliente. Sin catálogo, el combo queda deshabilitado: hay que
volver a sincronizar desde `informes/`. El listado `/ordenes-trabajo` también
filtra por el cliente del sidebar (OT, contadores, kicker y picker de OT de
sistema existente) — deja atrás el "muestra todas mezcladas" del 2026-09-24.

**Deploy con migración:** el 2026-10-14 `/ordenes-trabajo` dio 500 en prod
porque se desplegó este código sin correr `alembic upgrade head` contra prod
(faltaba `productos_advertys`). Después de desplegar algo con migración nueva,
migrar prod con el `DATABASE_URL` de `.env.prod`. Para el sync a prod,
`OT_SYNC_URL=https://ot-sand-iota.vercel.app` y el `SYNC_TOKEN` de `ot/.env`
(en `.env.prod` el valor bajado por `vercel env pull` es relleno: es Sensitive).


## Título corto de la OT interna (2026-10-14)

`ot_interna.titulo` (String(60), `TITULO_OT_MAX` en `app/models.py`, migración
`c2e5a8d1f4b7`). Decisión de Javier: **obligatorio para toda OT interna nueva**,
máximo 60 caracteres. Las OT anteriores quedan con `NULL` ("Sin título" en la
tabla) y se completan desde el detalle (`POST /ordenes-trabajo/{n}/titulo`, no
admite vacío).
- Se carga al crear la OT, que sigue naciendo al guardar una tarea: "+ Nueva"
  agrega el input `ot_titulo` (required) debajo del número; si se cambia el
  número por una OT existente, `base.html` lo oculta y lo desactiva.
  `_resolver_ot_interna` devuelve 422 si va a crear una OT sin título (también
  si el número nuevo se tipeó a mano en vez de usar "+ Nueva").
- Se muestra en: la columna "Título" del listado de OT internas (el buscador
  también busca por título), el encabezado y la card del detalle, la caja de
  OT asignada en la tarea, la fila de grupo de Tareas agrupadas, y el
  buscador de OT de la tarea ("4163 · Catálogo en inglés"; elegir escribe
  solo el número). `cache.ot_numeros` devuelve `(numero, titulo)`.
- "Generar OT en Advertys" precarga el Resumen con los títulos de las OT
  tildadas, hasta que se escribe a mano.

## Numeración por anunciante y ABM de anunciantes (2026-10-14)

Decisiones de Javier (reemplazan la "secuencia global compartida" del 2026-09-24):
- **Cada anunciante numera sus OT internas por su cuenta** (ej. ALUAR va por
  4120 y FAA por 2033). `siguiente_numero_interno(db, cliente)` = mayor
  número del cliente + 1, o `clientes.numero_ot_inicial` si todavía no llegó
  ahí. **El mismo número puede existir en dos anunciantes** (son OT
  distintas), con aviso: la sheet de tarea muestra "La OT N ya existe en X"
  (no bloquea). Unicidad: `uq_ot_interna_cliente_numero (cliente_id,
  numero_interno)` en vez de `UNIQUE(numero_interno)` (migración
  `d4a7c9e2b5f1`, busca el nombre del unique viejo por columnas).
- Como el número ya no identifica una OT solo, todo se resuelve **dentro del
  anunciante del sidebar**: `_resolver_ot_interna`, `_cargar_ot`,
  asignar-lote, generar-ot, el buscador de OT de la tarea
  (`tareas.ot_catalogo_ctx`). `/ordenes-trabajo/{n}` de una OT de otro
  anunciante cambia a ese anunciante si es de uno solo (cookie + redirect); si
  el número se repite, 404 explicando en cuáles está.
- **Pantalla Anunciantes** (`/anunciantes`, `app/routers/clientes.py`,
  `templates/clientes/`), **solo ADMIN** (`app/auth.py::requiere_admin`: el
  rol se lee de la base en cada request, no de la sesión). Alta/edición: nombre (único sin
  distinguir mayúsculas), número inicial de OT, y Anunciantes de Advertys
  relacionados (`cliente_anunciantes`) elegidos de la lista de lo
  sincronizado (catálogo de Productos + espejo de OT), con sugerencia al
  escribir el nombre (`/anunciantes/sugeridos`, misma inferencia que el combo
  Producto). El link aparece en el sidebar solo para ADMIN.
- **Baja = desactivar, nunca borrar** (`clientes.activo`): sale del selector
  del sidebar y queda en **solo lectura**: `SoloLecturaMiddleware`
  (`app/cliente_ctx.py`) rechaza con 409 cualquier POST/PUT/PATCH/DELETE si el
  anunciante del sidebar está desactivado (salvo `/anunciantes`, `/clientes`,
  `/auth`, `/api/sync`). Se lo mira con "Ver" desde Anunciantes (aviso arriba,
  sin botones de alta) y se reactiva desde ahí. No se puede desactivar el
  único activo.
- QA: el usuario de `tools/qa_server.py` se crea ADMIN para cubrir esta
  pantalla.


## Pantalla Usuarios y bloqueo de inactivos (2026-10-14)

Antes no había forma de controlar accesos sin SQL en Neon: el login acepta
cualquier `@aleste.ar` y crea el usuario solo, y `activo` existía pero no se
aplicaba. Ahora:
- **Pantalla Usuarios** (`/usuarios`, `app/routers/usuarios.py`,
  `templates/usuarios/list.html`), **solo ADMIN**, link en el sidebar debajo
  de Anunciantes. Lista nombre, email, rol, último login (hora AR) y estado.
  Cambiar rol (select por fila con confirm, `POST /usuarios/{id}/rol`) y
  desactivar/reactivar (`POST /usuarios/{id}/desactivar|reactivar`). **No hay
  alta manual**: el usuario aparece en su primer login. Baja = `activo=False`,
  nunca borrar. `/usuarios` está en `_PREFIJOS_LIBRES` de
  `SoloLecturaMiddleware` (no depende del anunciante del sidebar).
- **Un ADMIN no puede quitarse el rol ni desactivarse a sí mismo** (409; la
  fila propia no muestra los controles). Como quien cambia es siempre un
  ADMIN activo, eso alcanza para que nunca se quede la app sin admins.
- **`activo=False` bloquea de verdad y de inmediato:**
  `procesar_login` levanta `UsuarioInactivo` (login → `/auth/login?error=
  inactivo`, con aviso, sin tocar `ultimo_login`), y `AuthMiddleware` valida
  en **cada request** contra la base que el `user_id` de la sesión exista y
  esté activo; si no, borra la sesión y redirige a `/auth/login?error=
  inactivo` (HTMX: 401 + `HX-Redirect`). El rol leído queda en
  `request.state.rol_usuario` y `templating._contexto_clientes` lo reusa
  (no repite la query para `es_admin`). Costo: una query liviana por PK por
  request, también en los parciales HTMX.
- `APROBADOR_FACTURACION` se puede asignar pero **todavía no gatea nada**
  (sigue reservado para Fase 2); hoy solo ADMIN cambia algo.
- QA: `tools/qa_server.py` siembra además `fer.qa` (MIEMBRO), `juli.qa`
  (APROBADOR_FACTURACION) y `ex.qa` (desactivado); `/auth/qa-login?email=...`
  entra como cualquiera de ellos.
- Tests: `tests/test_usuarios.py`.


## Links de la tarea: varios vínculos e hipervínculo en la tabla (2026-10-16)

Pedido de Javier: la celda "Drive" de la tabla de Tareas (y del detalle de OT)
abre el vínculo, y una tarea puede tener **más de un vínculo**.
- `tareas.link_drive` pasó de `String(300)` a `Text` (migración
  `e8b2f5c1a7d3`) y guarda **un vínculo por línea**. Sin tabla nueva a
  propósito: no hay datos por vínculo (título, tipo), solo la URL.
  `viewmodels.links_de` lo parte y `unir_links` lo arma desde los varios
  inputs `link_drive` del drawer (descarta vacíos y repetidos).
- Drawer: campo "Links" con un input por vínculo, "+ Agregar vínculo" y "×".
- Celda (`tareas/_celda_drive.html`): un vínculo → `<a target="_blank">`;
  varios → menú `<details>`; ninguno → flecha gris. Los clicks no abren el
  drawer de la fila. Solo se linkea http/https (`templating.href_externo`;
  sin esquema se asume https, `javascript:`/`data:` nunca).
- El mail sugerido a responsables lista todos los vínculos.


## Alta de OT en Advertys con Claude (2026-10-16)

Pedido de Javier: que las solicitudes queden pendientes en la app y que un
agente que él llama las cree en Advertys y las vincule solo. Sigue siendo
"solicitud + corrida manual" (la app nunca corre `crear_ot.py` ni tiene las
credenciales); lo que cambia es que la corrida y la vinculación las hace Claude.
- **Skill `procesar-solicitudes-ot`** (`.claude/skills/`) + script
  `informes/modules/ordenes_trabajo/procesar_solicitudes.py` (`listar`,
  `procesar --ids`, `descartar`). Lista los pedidos PENDIENTES, Javier aprueba
  por id en la conversación, corre `crear_ot` y resuelve en la app.
- **API con el mismo `SYNC_TOKEN` del sync** (`app/routers/sync.py`):
  `GET /api/sync/solicitudes-alta-ot?estado=PENDIENTE` y
  `POST /api/sync/solicitudes-alta-ot/{id}/resolver` (JSON
  `numero_ot_advertys`). Resolver es idempotente: mismo número sobre una ya
  RESUELTA = 200 sin cambios; otro número = 409; pedido cancelado = 404. Reusa
  `ordenes_trabajo.resolver_solicitud` (misma lógica que el botón).
- **Sin OT duplicadas:** el script anota el número en
  `informes/salida/solicitudes_alta_ot.jsonl` (gitignored) apenas Advertys lo
  devuelve y antes de resolver; si el resolver falla, la próxima corrida solo
  vincula. Una OT creada cuyo pedido ya no existe se reporta como huérfana
  hasta que Javier decide y se corre `descartar`.
- **Aviso en la app:** al crear un pedido, `generar-ot` redirige a
  `/ordenes-trabajo/solicitudes?nueva=<id>`, que muestra "todavía no está en
  Advertys — correr el alta con Claude" (con la frase a pedirle) mientras haya
  pendientes; cada card pendiente lo repite. El comando manual queda como
  alternativa plegada.
  En OT internas no hay cartel (Javier: "con el resaltado rojo basta"): el
  botón "Solicitudes de alta N" se resalta, cada OT de la tabla que espera
  su alta lleva una marca "!" junto al número, y el ítem "OT internas" del
  sidebar muestra el contador desde cualquier pantalla (punto en el ☰ a
  ≤720 px).
- Tests: `tests/test_solicitudes_api.py` y
  `tests/test_procesar_solicitudes_e2e.py` (el script real contra la app en
  proceso; `crear_ot` simulado, nunca toca Advertys).


## Alta de Estimado en Advertys con Claude (2026-11-03)

Mismo esquema que el alta de OT con Claude, para Estimados. Skill
`procesar-solicitudes-estimado` + `informes/modules/estimados_costos/
procesar_solicitudes.py` (`listar`, `procesar --ids`, `descartar`), con el
`SYNC_TOKEN` del sync: `GET /api/sync/solicitudes-alta-estimado?estado=PENDIENTE`
y `POST /api/sync/solicitudes-alta-estimado/{id}/resolver` (JSON
`numero_estimado`; idempotente: mismo número = 200, otro = 409, cancelado =
404). Reusa `estimados.aplicar_resolucion_estimado` (misma lógica que el botón).
Tests: `tests/test_solicitudes_estimado_api.py`. Hay que desplegar a prod para
que el endpoint exista allá (no tiene migración).


## Google Sheet de items del Estimado (2026-11-03)

Pedido de Javier: cargar los items de un Estimado en Advertys desde un Google
Sheet (siempre el mismo diseño). En el detalle del Estimado hay una card "Google
Sheet con los items" (`POST /estimados/{id}/sheet`): link (solo
`docs.google.com/spreadsheets`), pestaña (default "Presentación"), fila inicial
(default 15) y modo de precio (`cantidad` = cantidad × unitario, `total` =
precio final directo). Columnas nuevas en `estimados` (migración
`a9d4e7b2c5f1`): `sheet_url`, `sheet_pestana`, `sheet_fila_inicio`,
`items_modo`. La app no lee el sheet ni toca Advertys: `GET
/api/sync/estimados-con-sheet` (SYNC_TOKEN) lista los que tienen sheet y número
de Estimado, y el skill `cargar-items-estimado` lee el sheet con el conector de
Drive y corre `informes/modules/estimados_costos/cargar_items_estimado.py`
(relevado y probado en vivo con el Estimado 599). Diseño del sheet: B título,
C artículo, D cantidad, E total de la línea. **Deploy con migración: migrar prod
(`alembic upgrade head` con el `DATABASE_URL` de `.env.prod`) antes del push.**
Tests: `tests/test_estimados_sheet.py`.


## Desdoblar tarea para varios Estimados (2026-11-13)

Una tarea sigue perteneciendo a un solo Estimado (`tareas.estimado_id`). Si el
trabajo se factura en dos Estimados, se "desdobla" la tarea: botón **Desdoblar**
en `/estimados/nuevo`, en "Agregar más tareas" y en las filas del Estimado
(`POST /estimados/tareas/{id}/desdoblar`). Crea una copia en la misma OT interna
(detalle + " (desdoblada)", mismos tipos/responsables/links, sin Estimado, sin
mails, facturación SIN_FACTURAR); la original no se toca. No se pasó a N:M.
Tests: `tests/test_estimados.py`.

## Vencimientos globales (2026-11-18)

- Aviso de tareas vencidas que **no depende del anunciante activo**: ítem
  "Vencimientos" en el sidebar (badge rojo = vencidas, `+N` = por vencer en 3
  días), banner rojo en toda pantalla cuando hay vencidas en *otros*
  anunciantes (con link que activa ese anunciante y abre Tareas filtrada), marca
  "⚠ n vencidas" en el selector de anunciante, y página `/vencimientos` con todo
  agrupado por anunciante. Misma regla que `viewmodels.estado_vencimiento`
  (cerradas no cuentan); anunciantes desactivados quedan afuera.
- Código: `app/vencimientos.py` (consulta única, la usa el context processor de
  `templating.py` en cada request), `routers/vencimientos.py`,
  `clientes.activar_cliente` acepta `?next=` (solo rutas locales).

## Estado CERRADO y filtros por defecto (2026-11-26)

Reemplaza a "Anuladas y facturadas ocultas por defecto" (2026-11-25).

- **CERRADO** (`EstadoFacturacion.CERRADO`, migración `c4a9e2f7b1d8`): solo lo
  fija el agente de IA (`/api/sync/estimados-facturados`, skill
  `marcar-facturados`) cuando el Estimado de la tarea ya está facturado en
  Advertys. A mano no se puede poner ni sacar (`viewmodels.parsear_facturacion_manual`
  responde 403); los menús no lo ofrecen y una tarea CERRADO muestra el chip
  fijo, sin menú. Una tarea CERRADO no se anula.
- **FACTURADO** vuelve a elegirse a mano (el 2026-11-25 se había restringido al
  agente). El agente pasa a CERRADO también las que estén FACTURADO.
- **Tareas** (`/tareas`): filtros por defecto = Estado todo menos `ANULADA`
  (incluye la opción "SIN ESTADO" para tareas sin estado) y Facturación todo
  menos `CERRADO` y `NO_CORRESPONDE` (`labels.FACTURACION_OCULTA_DEFAULT`,
  `routers/tareas.py::F_EST_DEFAULT/F_FAC_DEFAULT`). Van **tildados** en los
  desplegables para que se vea qué está filtrado. El form manda siempre
  `filtrado=1`: sin él (primera carga, "Limpiar filtros") aplican los
  defaults; con él, un desplegable vacío = sin filtro. El contador del botón
  Filtros cuenta desplegables distintos del default (`data-def` en `_msel.html`).
- **OT internas** (`/ordenes-trabajo`): una OT con todas sus tareas anuladas,
  CERRADO o NO CORRESPONDE (`cerrada` en `viewmodels.grupo_vm`) se oculta por
  defecto; vuelve con el check "Mostrar anuladas y cerradas" o con "Todo
  facturado" en Facturación. Filtro client-side, como el resto de ese listado.

## Mails programados (2026-11-27)

Pedido de Javier: programar el envío de un mail de tarea para una fecha y hora.
- **Composer:** campo "Programar envío" (`datetime-local`, hora de Argentina) +
  botón **Programar** (`accion=programar` en `POST /tareas/{id}/mail`). Exige
  Gmail conectado, al menos un destinatario con mail y fecha futura. **Sin
  adjuntos de archivo** (la app no los guarda; los >4 MB que ya se subieron a
  Drive van como link en el cuerpo y sí sirven). Si hay fecha cargada y se toca
  "Enviar mail", pide confirmación.
- **Modelo:** `EstadoMail.PROGRAMADO` + `tarea_mails.programado_para` (UTC) y
  `misma_cadena` (migración `e5b9c3a7d1f2`). Se guardan los mails de los
  destinatarios y `remitente` = quien programó; sale desde su Gmail.
- **Despacho:** `mail.despachar_programados` lo llama **`/auth/mantener`** (el
  ping de cron-job.org cada 4 min, L-V 8-19): no hay cron nuevo. Una pasada por
  minuto por instancia, hasta 10 mails, `FOR UPDATE SKIP LOCKED` y commit por
  mail. Consecuencia buscada: **solo sale en horario laboral** (lo programado
  para la noche o el finde sale en el primer ping hábil) y con hasta ~4 min de
  demora. La cadena ("misma cadena") se resuelve al despachar, contra el último
  ENVIADO de la tarea. Errores (Gmail, usuario inactivo) quedan en `ERROR` con
  detalle, nunca se reintentan solos.
- **Drawer:** el mail aparece "Programado" con la fecha de salida; **Cancelar
  envío** (`POST /tareas/{id}/mail/{mail_id}/cancelar-programado`) lo pasa a
  BORRADOR, así el composer lo retoma para editar o reprogramar.
- **Deploy con migración:** migrar prod (`alembic upgrade head` con el
  `DATABASE_URL` de `.env.prod`) antes del push.
- Tests: `tests/test_mail_programado.py`.

## Contadores del sidebar unificados (2026-12-01)

Antes cada router pasaba `total_tareas`/`total_ots` con criterios distintos
(todos los anunciantes en unas pantallas, solo el activo en otras, sin los
filtros por defecto) y los badges cambiaban según la pantalla. Ahora los calcula
solo `templating._contexto_clientes` (`sidebar_n_tareas`, `sidebar_n_ots` y el
`(N)` del selector): **anunciante activo y lo que muestra cada listado por
defecto**. Tareas = no ANULADA (sin estado cuenta) y facturación fuera de
`FACTURACION_OCULTA_DEFAULT` (`_tarea_visible`). OT internas = sin las
"cerradas" de `viewmodels.grupo_vm` (una OT sin tareas sí cuenta; incluye Sin y
Con OT de sistema). El encabezado de Tareas y el de OT internas, y las pestañas
Sin/Con, usan el mismo criterio. Los resúmenes "N de M" siguen contando el total.
Tests: `tests/test_sidebar_contadores.py`.

## Tipos de tarea desde la UI (2026-12-02)

- El combo "Tipo de tarea" de la sheet tiene un campo "+ nuevo tipo de tarea"
  (mismo patrón que "+ nuevo responsable"): `POST /api/tipos-tarea`
  (`app/routers/tareas.py`) crea la fila en `tipos_tarea` y la deja tildada.
  El catálogo del combo = `TIPO_TAREA_LABELS` (etiquetas lindas, base) + los
  tipos extra de la tabla, que se muestran con su propio nombre (máx. 40
  caracteres). Si el nombre ya existe (por clave o etiqueta, sin distinguir
  mayúsculas) se tilda el existente en vez de duplicar. "otro" sigue afuera.
