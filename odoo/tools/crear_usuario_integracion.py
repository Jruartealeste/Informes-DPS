"""Usuario técnico de la app OT en Odoo (plan 3.1): permisos mínimos y su propia API key.

El usuario pertenece SOLO al grupo "Integración App OT" (módulo aleste_presupuesto):
usuario interno básico + Ventas con todos los documentos. Puede leer clientes,
proveedores y tarifario, crear presupuestos en borrador y las cuentas analíticas
por OT; no confirma ni borra presupuestos, no toca contabilidad ni usuarios.

Idempotente. Uso, parado en odoo/ con `docker compose up` y el módulo al día:
    python tools/crear_usuario_integracion.py            # crea/ajusta el usuario
    python tools/crear_usuario_integracion.py --rotar    # además genera una key nueva

La key va a odoo/.env como ODOO_INTEGRACION_API_KEY (NO pisa ODOO_API_KEY, que
es del admin y la usan las demás herramientas). Nunca se imprime. Se genera con
`odoo shell` (la UI no sirve: solo el admin entra con clave) y vence a los 90 días:
se anota la fecha en .env como ODOO_INTEGRACION_API_KEY_VENCE.
Solo acepta Odoo en localhost.
"""
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request
from datetime import date, timedelta
from pathlib import Path

ODOO_DIR = Path(__file__).resolve().parent.parent
URL = "http://127.0.0.1:8069"
LOGIN = "integracion-app-ot"
NOMBRE = "Integración App OT"
GRUPO_XMLID = "aleste_presupuesto.group_integracion_app_ot"
DIAS_KEY = 90
VAR_KEY = "ODOO_INTEGRACION_API_KEY"
VAR_VENCE = "ODOO_INTEGRACION_API_KEY_VENCE"
BASE_DATOS = "aleste_staging"


def leer_env() -> dict[str, str]:
    env = {}
    for linea in (ODOO_DIR / ".env").read_text(encoding="utf-8").splitlines():
        if "=" in linea and not linea.lstrip().startswith("#"):
            k, v = linea.split("=", 1)
            env[k.strip()] = v.strip()
    return env


def guardar_env(clave: str, valor: str) -> None:
    ruta = ODOO_DIR / ".env"
    texto = ruta.read_text(encoding="utf-8")
    linea = f"{clave}={valor}"
    if re.search(rf"^{clave}=.*$", texto, flags=re.M):
        texto = re.sub(rf"^{clave}=.*$", lambda _: linea, texto, flags=re.M)
    else:
        texto = texto.rstrip("\n") + "\n" + linea + "\n"
    ruta.write_text(texto, encoding="utf-8")


ADMIN_KEY = leer_env().get("ODOO_API_KEY") or sys.exit("Falta ODOO_API_KEY en odoo/.env")


def call(model, method, **params):
    params.setdefault("context", {"lang": "es_AR"})
    req = urllib.request.Request(
        f"{URL}/json/2/{model}/{method}",
        data=json.dumps(params).encode(),
        headers={"Authorization": f"bearer {ADMIN_KEY}", "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req) as r:
            return json.loads(r.read() or "null")
    except urllib.error.HTTPError as e:
        sys.exit(f"Error {e.code} en {model}.{method}: {e.read().decode(errors='replace')[:600]}")


def grupo_id() -> int:
    modulo, nombre = GRUPO_XMLID.split(".")
    filas = call("ir.model.data", "search_read", domain=[["module", "=", modulo], ["name", "=", nombre]],
                 fields=["res_id"], limit=1)
    if not filas:
        sys.exit(f"No existe {GRUPO_XMLID}: actualizar el módulo (-u aleste_presupuesto) y reiniciar Odoo.")
    return filas[0]["res_id"]


def asegurar_usuario() -> int:
    gid = grupo_id()
    # El grupo "Integración App OT" ya implica usuario interno + Ventas; se deja como único grupo directo.
    vals = {"name": NOMBRE, "login": LOGIN, "active": True, "group_ids": [[6, 0, [gid]]]}
    ids = call("res.users", "search", domain=[["login", "=", LOGIN]], limit=1, context={"active_test": False})
    if ids:
        call("res.users", "write", ids=ids, vals=vals)
        print(f"= usuario {LOGIN} (id {ids[0]}) ajustado")
        return ids[0]
    uid = call("res.users", "create", vals_list=[vals])[0]
    print(f"+ usuario {LOGIN} (id {uid}) creado")
    return uid


SCRIPT_SHELL = f"""
import datetime
u = env['res.users'].search([('login', '=', {LOGIN!r})])
venc = datetime.datetime.now() + datetime.timedelta(days={DIAS_KEY})
# _generate corre con la duracion maxima del grupo del usuario.
clave = env['res.users.apikeys'].with_user(u)._generate('rpc', 'App OT (integracion)', venc)
print('KEY>>' + clave)
env.cr.commit()
"""


def generar_key() -> None:
    cmd = ["docker", "compose", "run", "--rm", "--no-deps", "-T", "--entrypoint", "odoo", "odoo",
           "shell", "-c", "/etc/odoo/odoo.conf", "-d", BASE_DATOS, "--no-http"]
    r = subprocess.run(cmd, input=SCRIPT_SHELL.encode("utf-8"), capture_output=True, cwd=ODOO_DIR,
                       env={**os.environ, "MSYS_NO_PATHCONV": "1"})
    salida = r.stdout.decode("utf-8", "replace")
    m = re.search(r"KEY>>(\S+)", salida)
    if not m:
        sys.exit("No se pudo generar la key:\n" + (r.stderr.decode("utf-8", "replace") or salida)[-800:])
    guardar_env(VAR_KEY, m.group(1))
    guardar_env(VAR_VENCE, (date.today() + timedelta(days=DIAS_KEY)).isoformat())
    print(f"+ key nueva guardada en odoo/.env ({VAR_KEY}), vence {(date.today() + timedelta(days=DIAS_KEY)).isoformat()}")


def main() -> None:
    asegurar_usuario()
    if "--rotar" in sys.argv or VAR_KEY not in leer_env():
        generar_key()
    else:
        print(f"= {VAR_KEY} ya existe (usar --rotar para generar otra)")


if __name__ == "__main__":
    main()
