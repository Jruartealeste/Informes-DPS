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
- [ ] 1.6 Qué vuelve a la app al facturar (número de factura, estado "facturado") para cerrar tareas — depende de 1.5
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

- [x] 3.1 (hecho 2026-12-10) Usuario técnico `integracion-app-ot` en el grupo "Integración App OT" (`aleste_presupuesto` 1.5.2): Ventas con todos los documentos, solo crea y lee: no confirma, cancela, modifica confirmados ni borra presupuestos, no borra planes ni cuentas analíticas, no escribe en contabilidad ni usuarios (sí lee facturas, viene con Ventas); queda de vendedor en los presupuestos y el PDF no muestra vendedor (decidido con Javier); key propia en `odoo/.env` (`ODOO_INTEGRACION_API_KEY`, vence 2027-03-10); probado en Odoo real, positivo y negativo, y con el cliente de la app. Pendiente: rotar la key antes de que venza y repetir en producción (4.4c)
- [x] 3.2 (hecho 2026-12-10) Circuito probado en Odoo real con `probar_circuito_terceros.py` (37 comprobaciones, proveedor RI y monotributista): presupuesto de la app → confirma una persona → solicitud de compra con el costo del ítem y la OT → factura de compra en costo de terceros → orden de pago con retención 94 → factura de venta; la analítica de la OT da la ganancia; el monotributista sale con Factura C, IVA No Corresponde y sin retención. Pendiente: probar con proveedores y montos reales cuando se carguen (4.5b) y con ítems en USD
- [x] 3.3 (decidido por Javier 2026-12-10) Desde el corte de libros, la verdad de proveedores (con su régimen de Ganancias), OC y pagos es **solo Odoo**. Antes del corte Advertys sigue siendo el oficial y lo que se carga ahí se copia a Odoo a mano (una sola vía, Advertys → Odoo, sin sincronización automática); ver 4.5 y 4.5b

## Fase 4: Pase a producción
Meta: la app `ot/` real con Presupuestos, sin romper nada.

- [ ] 4.1 Resguardar datos de Estimados y OT de sistema en Neon (antes de la migración irreversible)
- [ ] 4.2 Comparar `ot` con `ot-odoo` (`git diff --no-index`) y pasar los cambios a mano — depende de Fases 1 a 3
- [ ] 4.3 Migrar prod **antes** del push y desplegar — depende de 4.1, 4.2
- [ ] 4.4 Odoo en un servidor accesible para la app (hoy solo localhost) — *decisión de hosting*
- [ ] 4.4b Producción: correr `cargar_cuentas_agencia.py` (cuentas, productos y cuenta de diferencia de la compañía) antes de la primera factura con ítems de terceros
- [ ] 4.4c Producción: actualizar `aleste_presupuesto` y crear el usuario `integracion-app-ot` con su key (la app usa esa, no la del admin). `crear_usuario_integracion.py` está atado a localhost/`aleste_staging`/docker compose: adaptarlo o generar la key con `odoo shell` en el servidor. `probar_usuario_integracion.py` crea y borra datos reales: no correrlo en producción sin pensarlo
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
