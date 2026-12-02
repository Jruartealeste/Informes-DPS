"""Carga el TARIFARIO (artículos propios con su precio) en Odoo de staging.

Cada artículo es un producto de servicio de la categoría "Tarifario" con su
precio de lista; la app OT los lista por la API y el equipo puede modificar el
precio en cada presupuesto. Idempotente: busca por código y actualiza nombre y
precio si cambiaron.

Uso, parado en odoo/ (con docker compose up):
    python tools/cargar_tarifario.py archivo.csv
    python tools/cargar_tarifario.py archivo.xlsx        (necesita openpyxl)
    python tools/cargar_tarifario.py --ejemplo           (3 artículos de muestra)

Formato del archivo (primera fila = encabezados, en cualquier orden y con
mayúsculas o minúsculas): `codigo`, `articulo` (o `nombre`) y `precio`.
`codigo` es opcional: si falta se arma a partir del nombre. El precio acepta
formato argentino (1.234,56). Los precios son SIN IVA.

Solo acepta Odoo en localhost.
"""
import csv
import json
import re
import sys
import unicodedata
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

ODOO_DIR = Path(__file__).resolve().parent.parent
URL = "http://127.0.0.1:8069"
CATEGORIA = "Tarifario"

# Muestra para probar la pantalla. NO son precios reales.
EJEMPLO = [
    ("TAR-EJ-001", "Diseño gráfico - pieza simple (ejemplo)", 120000.0),
    ("TAR-EJ-002", "Edición de video - hasta 1 min (ejemplo)", 280000.0),
    ("TAR-EJ-003", "Redacción de contenido web (ejemplo)", 95000.0),
]

if urlparse(URL).hostname not in ("127.0.0.1", "localhost"):
    sys.exit("ABORTO: este script es solo para staging local.")


def leer_key() -> str:
    for linea in (ODOO_DIR / ".env").read_text(encoding="utf-8").splitlines():
        if linea.startswith("ODOO_API_KEY="):
            return linea.split("=", 1)[1].strip()
    sys.exit("Falta ODOO_API_KEY en odoo/.env")


KEY = leer_key()


def call(model, method, **params):
    req = urllib.request.Request(
        f"{URL}/json/2/{model}/{method}",
        data=json.dumps(params).encode(),
        headers={"Authorization": f"bearer {KEY}", "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req) as r:
            return json.loads(r.read() or "null")
    except urllib.error.HTTPError as e:
        sys.exit(f"Error {e.code} en {model}.{method}: {e.read().decode(errors='replace')[:600]}")


def parsear_precio(valor) -> float:
    if isinstance(valor, (int, float)):
        return float(valor)
    t = str(valor).strip().replace("$", "").replace(" ", "")
    if "," in t:
        t = t.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"\d{1,3}(\.\d{3})+", t):
        t = t.replace(".", "")
    return float(t)


def slug(nombre: str) -> str:
    base = unicodedata.normalize("NFKD", nombre).encode("ascii", "ignore").decode().upper()
    return "TAR-" + re.sub(r"[^A-Z0-9]+", "-", base).strip("-")[:40]


def leer_archivo(ruta: Path) -> list[tuple[str, str, float]]:
    if ruta.suffix.lower() == ".xlsx":
        try:
            import openpyxl
        except ImportError:
            sys.exit("Para leer .xlsx hace falta openpyxl (pip install openpyxl) o exportá la hoja a CSV.")
        filas = list(openpyxl.load_workbook(ruta, read_only=True, data_only=True).active.iter_rows(values_only=True))
    else:
        with ruta.open(encoding="utf-8-sig", newline="") as f:
            muestra = f.read(2048)
            f.seek(0)
            dialecto = csv.Sniffer().sniff(muestra, delimiters=",;\t") if muestra else csv.excel
            filas = list(csv.reader(f, dialecto))
    if not filas:
        sys.exit("El archivo está vacío.")
    enc = [str(c or "").strip().lower() for c in filas[0]]

    def col(*nombres):
        for n in nombres:
            if n in enc:
                return enc.index(n)
        return None

    i_cod, i_nom, i_pre = col("codigo", "código", "cod"), col("articulo", "artículo", "nombre", "descripcion"), col("precio", "importe", "valor")
    if i_nom is None or i_pre is None:
        sys.exit(f"Faltan columnas. Encabezados encontrados: {enc}. Se necesitan 'articulo' y 'precio'.")
    out = []
    for f in filas[1:]:
        if not f or not f[i_nom] or f[i_pre] in (None, ""):
            continue
        nombre = str(f[i_nom]).strip()
        codigo = str(f[i_cod]).strip() if i_cod is not None and f[i_cod] else slug(nombre)
        out.append((codigo, nombre, parsear_precio(f[i_pre])))
    return out


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    articulos = EJEMPLO if sys.argv[1] == "--ejemplo" else leer_archivo(Path(sys.argv[1]))
    ids = call("product.category", "search", domain=[["name", "=", CATEGORIA]], limit=1)
    categ = ids[0] if ids else call("product.category", "create", vals_list=[{"name": CATEGORIA}])[0]
    creados = actualizados = igual = 0
    for codigo, nombre, precio in articulos:
        existe = call("product.product", "search_read", domain=[["default_code", "=", codigo]],
                      fields=["name", "list_price"], limit=1)
        if existe:
            e = existe[0]
            if e["name"] != nombre or abs(e["list_price"] - precio) > 0.004:
                call("product.product", "write", ids=[e["id"]], vals={"name": nombre, "list_price": precio})
                actualizados += 1
            else:
                igual += 1
            continue
        call("product.product", "create", vals_list=[{
            "name": nombre, "default_code": codigo, "type": "service", "categ_id": categ,
            "list_price": precio, "sale_ok": True, "purchase_ok": False,
        }])
        creados += 1
    print(f"Tarifario: {creados} creados, {actualizados} actualizados, {igual} sin cambios ({len(articulos)} en total).")


if __name__ == "__main__":
    main()
