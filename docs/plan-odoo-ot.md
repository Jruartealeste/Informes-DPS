# Plan general: Odoo + app OT (creado 2026-12-03)

**Objetivo:** que ALESTE facture y compre desde Odoo, con la app OT como lugar
donde el equipo carga tareas y arma presupuestos. Advertys queda solo de
consulta hasta el corte.

Orden de menor a mayor riesgo: staging y `ot-odoo` primero, producción al final.

## Fase 1: Cerrar el circuito de venta en staging
Meta: de la tarea a la factura electrónica de venta, probado de punta a punta.

- [x] 1.1 (hecho 2026-12-03) Bloquear "Anular" en tareas que ya están en un presupuesto (`ot-odoo`, con test)
- [x] 1.2 (hecho 2026-12-03) Al enviar a Odoo las tareas pasan de PARA FACTURAR a FALTA OK CLIENTE, con aviso en pantalla y "Cancelar" antes de enviar
- [x] 1.3 (hecho 2026-12-03) CUIT 30-71128995-6, RI, domicilio fiscal Roca 3057 Dpto 201, Mar del Plata, Buenos Aires 7600, cargados en la compañía de staging (de la constancia ARCA vigente al 02-01-2027)
- [ ] 1.4 (POSPUESTA por Javier 2026-12-03, junto con 1.5 y 1.6; incluye FCE MiPyme: CBU, tipo de transmisión, si corresponde) Configurar `l10n_ar_fiscal_ws`: alias de homologación y CSR generados en staging (2026-12-03, `odoo/branding/aleste_homologacion.csr`); falta que Javier lo suba a ARCA (WSASS), baje el .crt y lo cargue, y crear el punto de venta electrónico — *Javier*
- [ ] 1.5 Probar confirmar presupuesto → factura de venta → CAE de homologación — depende de 1.4
- [ ] 1.6 Qué vuelve a la app al facturar (número de factura, estado "facturado") para cerrar tareas — depende de 1.5. Hecho aparte (2026-12-14): botón "Anular envío" en la app para un presupuesto enviado por error (cancela la cotización en Odoo si sigue en borrador, libera su ref y devuelve las tareas a PARA FACTURAR). Sigue faltando: si alguien cancela o borra la cotización **en Odoo**, la app no se entera
- [ ] 1.7 (2026-12-09) Ingreso unificado: Odoo solo se entra por la app OT con token firmado (`aleste_login` 2.0.0), con clave solo el admin; hecho y probado en staging contra Odoo real. Falta probar con tu cuenta real de Google en la app real (no en el servidor de QA) — *Javier*

## Fase 2: Datos reales y configuración contable
Meta: que Odoo tenga lo que hoy está solo en Advertys.

- [x] 2.1 (hecho 2026-12-03, 82 artículos; la columna "Costo (ARS)" del sheet es PRECIO de venta, confirmado por Javier; faltan decidir las 4 filas de OTROS) Cargar el tarifario real con `cargar_tarifario.py`
- [x] 2.2 (hecho 2026-12-09, decidido con Javier) Analítica por OT interna, por línea, en un plan nuevo "OT internas", como Advertys (OT agrupa, el presupuesto es el estimado); cada ítem exige OT; probado en Odoo real hasta la compra y la factura de venta
- [x] 2.3 (hecho 2026-12-10) Cuentas de agencia con código estilo Odoo (fee, propios, terceros, diferencia, costo de terceros) asignadas a los productos, partición costo/markup de terceros solo en los libros (el cliente ve una línea) y traducción del plan; probado en Odoo real. Pendiente: gastos generales, staff y Medios; ver el envío a ARCA (1.4)
- [x] 2.4 (hecho 2026-12-10, decidido con Javier) Régimen de Ganancias por proveedor: `l10n_ar.partner.tax` por proveedor, monotributo/no retener = impuesto al 0 %, pago bloqueado si falta el régimen (`aleste_retenciones`), acumulado mensual probado en Odoo real. Pendiente: que el contador confirme ALQUILERES, INTERESES, FACTURAS M, los mínimos vigentes y si hay proveedores exentos/no alcanzados de IVA (hoy sin retención ni bloqueo)
- [x] 2.5 (2026-12-03) Cierre de ejercicio: mes 6 (30 de junio), según la constancia ARCA. Corte de libros natural: 1/7 (el próximo, 1/7/2027)

## Fase 3: Compras y pagos reales
Meta: el circuito de compras ya probado, con datos y reglas definitivas.

- [x] 3.1 (hecho 2026-12-10) Usuario técnico `integracion-app-ot` en el grupo "Integración App OT" (`aleste_presupuesto` 1.5.2): Ventas con todos los documentos, solo crea y lee: no confirma, cancela, modifica confirmados ni borra presupuestos (excepción 2026-12-14, decidida por Javier: puede **anular un envío por error** con `aleste_anular_desde_app`, solo un presupuesto suyo, en borrador, sin facturas ni compras; `aleste_presupuesto` 1.6.0), no borra planes ni cuentas analíticas, no escribe en contabilidad ni usuarios (sí lee facturas, viene con Ventas); queda de vendedor en los presupuestos y el PDF no muestra vendedor (decidido con Javier); key propia en `odoo/.env` (`ODOO_INTEGRACION_API_KEY`, vence 2027-03-10); probado en Odoo real, positivo y negativo, y con el cliente de la app. Pendiente: rotar la key antes de que venza y repetir en producción (4.4c)
- [x] 3.2 (hecho 2026-12-10) Circuito probado en Odoo real con `probar_circuito_terceros.py` (37 comprobaciones, proveedor RI y monotributista): presupuesto de la app → confirma una persona → solicitud de compra con el costo del ítem y la OT → factura de compra en costo de terceros → orden de pago con retención 94 → factura de venta; la analítica de la OT da la ganancia; el monotributista sale con Factura C, IVA No Corresponde y sin retención. Pendiente: probar con proveedores y montos reales cuando se carguen (4.5b) y con ítems en USD
- [x] 3.3 (decidido por Javier 2026-12-10) Desde el corte de libros, la verdad de proveedores (con su régimen de Ganancias), OC y pagos es **solo Odoo**. Antes del corte Advertys sigue siendo el oficial y lo que se carga ahí se copia a Odoo a mano (una sola vía, Advertys → Odoo, sin sincronización automática); ver 4.5 y 4.5b

## Fase 4: Pase a producción
Meta: la app `ot/` real con Presupuestos, sin romper nada.

- [x] 4.1 (hecho 2026-12-10) Respaldo de la base de prod (Neon, `.env.prod`, PG 18.7, solo lectura) en `C:\Users\javie\backups-aleste\ot-prod-2026-12-10\` (fuera del repo y de OneDrive, tiene datos de clientes): `ot_prod.dump` (completo, `pg_dump -Fc`) y `tablas_a_borrar.sql` (INSERTs de las 7 tablas que borra `b3e7d1a9c4f2`). Restauración probada en un Postgres 18 descartable: conteos iguales a prod (estimados 17, solicitudes_alta_estimado 9, solicitudes_alta_ot 10, cliente_anunciantes 8, ordenes_trabajo_espejo 311, productos_advertys 84, sync_log 7, tareas 69, ot_interna 48, clientes 9; alembic en `e5b9c3a7d1f2`). Verificado además (2026-12-11): restauración con solo 2 errores (extensión `pg_session_jwt` de Neon, irrelevante), 17 tablas de `public` restauradas, datos frescos (última tarea id 71 con fecha_pedido 2026-12-10; último sync_log 2026-11-27). Javier confirmó (2026-12-11) que la última tarea en la app de prod es la 71 del 10-12: el respaldo es de la base real. Pendiente: volver a respaldar justo antes de 4.3; copiar la carpeta a un lugar seguro (no Drive compartido: el dump trae `usuarios.gmail_refresh_token_enc`). Ojo: `ot/.env` apunta a otra base (dev, vacía de estimados), la de prod es la de `ot/.env.prod`
- [ ] 4.2 (cambiado 2026-12-11, decidido con Javier: app paralela, sin pase a mano ni pase aditivo; `ot` actual no se toca porque el equipo sigue usando Estimados y OT de sistema) Proyecto nuevo en Vercel con la carpeta `ot-odoo/` y URL propia. Hay que cambiar la regla de `ot-odoo/CLAUDE.md` ("nunca Neon ni Vercel"), cargar sus variables (`DATABASE_URL`, `SESSION_SECRET`, Google, `ODOO_URL`, `ODOO_API_KEY`, `SSO_ODOO_SECRET`; ya no hace falta `SYNC_TOKEN`) y agregar la URL nueva a las redirecciones del login de Google — depende de Fases 1 a 3
- [ ] 4.3 Base nueva = **proyecto de Neon nuevo "Aleste new OT app"** (`wandering-scene-89684989`, sa-east-1, PG 18.7; cambiado 2026-12-11 respecto de la rama de producción, porque una rama no puede vivir en otro proyecto; aísla del todo la app nueva y no tiene la Data API de la vieja). **Hecho 2026-12-11:** el respaldo del 4.1 está restaurado ahí (17 tablas, 0 errores, conteos iguales a producción, última tarea id 71, alembic en `e5b9c3a7d1f2`); todavía **no se corrió ninguna migración**. La URL de conexión está en `ot-odoo/.env.neon-nueva` (ignorado por git). Para el corte hay que repetir la copia (nuevo respaldo + restauración sobre una base vacía o recreada). **2026-12-11 a 12-14:** migraciones corridas en la base nueva (queda en `d5a9c3e7f1b2`, sin las tablas de Advertys, datos reales intactos); `ot-odoo` levantado en local contra ella (`preview_start ot-odoo-neon`, `tools/servidor_neon.py`: sin credenciales de Gmail, prefijo `NEON-`) y probado con una tarea real: P-1 (tarea 19, ALUAR, OT 4173) → S00025 en el Odoo de staging, línea "Gráfica - Original 1 página" $ 182.113,00 + IVA, cuenta analítica `NEON-OT-INT-9` "OT 4173 - Programa pasantias", tarea 19 a FALTA OK CLIENTE. En el camino apareció que dos bases contra el mismo Odoo chocan en `aleste_ref` (el P-1 iba a reusar el S00004 de otra prueba): se agregó `ODOO_REF_PREFIJO` (vacío por defecto). El confirm() de "Enviar a Odoo" no se puede aceptar en el navegador integrado de Claude: enviar desde un navegador común.
  - **Riesgo para el corte (el prefijo no lo cubre):** al recrear la base, `presupuestos` vuelve a empezar en id 1. Si el Odoo de producción tiene pedidos de prueba con `aleste_ref` `OT-APP-1`, `NEON-OT-APP-1`, etc. (p.ej. si se promueve staging), el primer presupuesto real reusa ese pedido y pasa sus tareas a FALTA OK CLIENTE sin crear nada. Resolver con una de estas: Odoo de producción limpio, borrar antes los `sale.order` de prueba o un prefijo propio para producción. De fondo: `crear_presupuesto` devuelve el pedido existente sin comprobar que coincida (comparar partner y monto distinguiría un reintento de un choque). Las `OT-INT-<id>` no tienen este problema (ids de `ot_interna` estables, vienen de producción).
  - **Seguridad, base de producción `ALESTE-OTs` (pendiente, sin tocar):** tiene la Data API de Neon activada y el esquema da permisos por defecto de lectura y escritura al rol `authenticated`; no vi RLS en las tablas. Verificar si esa API acepta algún login y, si la app no la usa, desactivarla en la consola de Neon (*Data API*). Decisión de Javier. Correr ahí las 4 migraciones de `ot-odoo`, incluida `b3e7d1a9c4f2` (borra lo de Advertys, solo en la copia; irreversible, el respaldo del 4.1 sigue valiendo). Probar con el equipo sin tocar la app vieja. El día del corte: congelar la vieja, volver a crear la rama, migrar y cambiar la dirección — depende de 4.1, 4.2. Ojo: Estimados y OT de sistema no pasan a la nueva (quedan en Advertys y en el respaldo); la app vieja y las skills de `informes/` que usan su sync siguen apuntando a la vieja hasta 5.4
- [ ] 4.4 Odoo en un servidor accesible para la app (hoy solo localhost) — *decisión de hosting*
- [ ] 4.4b Producción: correr `cargar_cuentas_agencia.py` (cuentas, productos y cuenta de diferencia de la compañía) antes de la primera factura con ítems de terceros
- [ ] 4.4c Producción: actualizar `aleste_presupuesto` (a 19.0.1.6.0 o posterior: trae "Anular envío") y crear el usuario `integracion-app-ot` con su key (la app usa esa, no la del admin). `crear_usuario_integracion.py` está atado a localhost/`aleste_staging`/docker compose: adaptarlo o generar la key con `odoo shell` en el servidor. `probar_usuario_integracion.py` crea y borra datos reales: no correrlo en producción sin pensarlo
- [ ] 4.5 Carga en paralelo con Advertys y corte de libros — depende de 2.5
- [ ] 4.5b Extraer de Advertys el régimen de Ganancias de cada proveedor (hoy solo está en su pantalla) y cargarlo con `cargar_retenciones_ganancias.py --asignar`; en producción correr antes `cargar_retenciones_ganancias.py`

## Fase 5: Medios y retiro de Advertys
Meta: reemplazo total. Medios (bruto/neto) es lo más específico de Advertys y va al final.

- [ ] 5.1 Relevar cómo se maneja Medios hoy
- [ ] 5.2 Diseñar el circuito en Odoo y la app
- [ ] 5.3 Desarrollo y prueba
- [ ] 5.4 Apagar `informes/` y los skills de Advertys

## Datos que faltan de Javier
Estado al enviar (1.2), CUIT y datos fiscales (1.3), archivo del tarifario (2.1),
criterio de analítica (2.2), fecha de cierre de ejercicio (2.5).
