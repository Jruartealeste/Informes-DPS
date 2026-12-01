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
