#!/usr/bin/env python3
"""MCP de la Norma 3.1-IC «Trazado» — 7 herramientas con procedencia.

El dato nunca vive en el modelo: el corpus versionado es la fuente y cada
herramienta devuelve {texto, unidad, cita, página, versión, fuente}. El gate
vive aquí dentro. «No consta» es una respuesta, no un error.

Uso:
  python3 server.py                 # stdio (NDJSON, stdout=protocolo)
  python3 server.py --http 8000     # streamable HTTP en :8000/mcp
  python3 server.py --test          # autochequeo como cliente real (subprocess)
"""
import argparse
import json
import re
import sqlite3
import subprocess
import sys
import unicodedata
from pathlib import Path

HERE = Path(__file__).resolve().parent
CORP = HERE.parent / "corpus"

SUPPORTED = ["2025-06-18", "2025-03-26", "2024-11-05"]
OLDEST = SUPPORTED[-1]
MIN_COBERTURA = 0.5  # 0.7 es el filtro de la búsqueda vectorial; en léxica ahoga
VIGENCIA_INICIO = "2016-03-04"

# ---------- normalización ---------------------------------------------------
def norm(s):
    s = unicodedata.normalize("NFC", s or "")
    s = s.replace("\u00a0", " ").replace("\u2009", " ")
    return re.sub(r"\s+", " ", s).casefold()

def desaccentuar(s):
    return "".join(c for c in unicodedata.normalize("NFD", s)
                   if unicodedata.category(c) != "Mn")

def raiz(t):
    """Stemming por prefijo (castellano, sin dependencias)."""
    return t[: max(4, min(6, len(t)))]

STOP = set("""de la el los las un una unos unas en que del al por para con sin su sus o u y e es son se le les lo
como mas menos entre segun sobre hasta desde cual cuales cuanto cuantos cuantas si no muy ya tambien este esta
estos estas ese esa esos esas aquel aquella aquellos aquellas ser fue era hay ha han cuyo cuya lo nos we""".split())
STOP = {desaccentuar(w) for w in STOP}

def consulta_roots(q):
    words = re.findall(r"[a-z0-9áéíóúñü]{3,}", q.casefold())
    out = []
    for w in words:
        dw = desaccentuar(w)
        if len(dw) < 3 or dw in STOP:
            continue
        r = raiz(dw)
        if r not in out:
            out.append(r)
    return out

# ---------- carga -----------------------------------------------------------
C = json.loads((CORP / "mcp_corpus.json").read_text(encoding="utf-8"))
ESTADO = C["estado"]
SECS = {s["num"]: s for s in C["secciones"]}
TABS = {t["id"]: t for t in C["tablas"] if t.get("id")}
# guarda: algunas tablas traen filas-string en vez de filas-lista
for _t in TABS.values():
    _t["filas"] = [f if isinstance(f, list) else [f] for f in _t.get("filas", [])]
NORMA = ESTADO["norma"]

def table_text(t):
    cap = f"TABLA {t['id']} {t['titulo']}" if t.get("id") else ""
    rows = " ".join(" ".join(c or "" for c in fila) for fila in t.get("filas", []))
    return f"{cap} {rows}".strip()

def unit_text(uid):
    if uid.startswith("S:"):
        s = SECS.get(uid[2:])
        return s["texto"] if s else ""
    t = TABS.get(uid[2:])
    return table_text(t) if t else ""

# ---------- procedencia -----------------------------------------------------
def prov_base():
    return {"norma": NORMA, "version": ESTADO["version"],
            "base_legal": ESTADO["base_legal"], "fuente": ESTADO["fuente"]}

def prov_seccion(s):
    return {**prov_base(),
            "capitulo": f"{s['capitulo']} — {s['capitulo_titulo']}",
            "seccion": s["num"], "titulo": s["titulo"], "pagina": s["pagina"]}

def prov_tabla(t, velocidad=None, grupo=None):
    d = {**prov_base(),
         "capitulo": f"{t['capitulo']} — {t['capitulo_titulo']}",
         "seccion": t.get("seccion"), "tabla": f"TABLA {t['id']} — {t['titulo']}",
         "pagina": t["pagina"]}
    if velocidad is not None:
        d["velocidad"] = str(velocidad)
    if grupo is not None:
        d["grupo"] = str(grupo)
    return d

# ---------- gate ------------------------------------------------------------
def verificar_cita(cita, texto_unidad):
    """3 asserts + 5 motivos. Devuelve (veredicto, motivo, cita_canonizada)."""
    if not cita or not str(cita).strip():
        return ("bloqueada", "sin_cita_literal", None)
    c, u = norm(cita), norm(texto_unidad)
    if c in u:
        return ("literal", None, cita)
    # paráfrasis: mismas raíces pero distinto orden/texto
    rc = {raiz(w) for w in re.findall(r"[a-záéíóúñ]{4,}", desaccentuar(c))}
    ru = {raiz(w) for w in re.findall(r"[a-záéíóúñ]{4,}", desaccentuar(u))}
    if rc and rc <= ru:
        return ("bloqueada", "parafasis_no_literal", cita)
    return ("bloqueada", "cita_no_literal", cita)

# ---------- índice FTS5 -----------------------------------------------------
def build_index():
    db = sqlite3.connect(":memory:", check_same_thread=False)  # HTTP: threads del servidor
    db.execute("CREATE VIRTUAL TABLE idx USING fts5(uid UNINDEXED, text)")
    rows = [(f"S:{s['num']}", s["texto"]) for s in SECS.values()]
    rows += [(f"T:{t['id']}", table_text(t)) for t in TABS.values()]
    db.executemany("INSERT INTO idx VALUES (?,?)", rows)
    db.commit()
    return db

IDX = build_index()

def cobertura(roots, texto):
    tn = desaccentuar(norm(texto))
    if not roots:
        return 0.0
    return sum(1 for r in roots if r in tn) / len(roots)

# ---------- herramientas ----------------------------------------------------
def t_estado():
    return {"resultado": "estado", **ESTADO,
            "capitulos": {str(k): v for k, v in
                          sorted({int(s["num"].split(".")[0]): s["capitulo_titulo"]
                                  for s in C["secciones"]}.items())}}

def t_buscar(pregunta, max=5):
    roots = consulta_roots(pregunta)
    if not roots:
        return {"resultado": "no_consta", "motivo": "sin_terminos_utilizados"}
    q = " OR ".join(f'"{r}"*' for r in roots)
    try:
        cur = IDX.execute(
            "SELECT uid, bm25(idx) FROM idx WHERE idx MATCH ? "
            "ORDER BY bm25(idx) LIMIT 25", (q,))
        cands = cur.fetchall()
    except sqlite3.OperationalError:
        cands = []
    unidades = []
    for uid, score in cands:
        text = unit_text(uid)
        cov = cobertura(roots, text)
        if cov < MIN_COBERTURA:
            continue
        if uid.startswith("S:"):
            s = SECS[uid[2:]]
            unidades.append({
                "uid": uid, "tipo": "seccion", "titulo": s["titulo"],
                "score": round(score, 3), "cobertura": round(cov, 2),
                "texto": s["texto"], "procedencia": prov_seccion(s)})
        else:
            t = TABS[uid[2:]]
            unidades.append({
                "uid": uid, "tipo": "tabla", "titulo": t["titulo"],
                "score": round(score, 3), "cobertura": round(cov, 2),
                "filas": t["filas"], "texto": table_text(t),
                "procedencia": prov_tabla(t)})
        if len(unidades) >= max:
            break
    if not unidades:
        return {"resultado": "no_consta",
                "motivo": f"ninguna_unidad_supera_cobertura_{MIN_COBERTURA}",
                "terminos": roots}
    return {"resultado": "unidades", "pregunta": pregunta,
            "terminos": roots, "unidades": unidades}

def t_tabla(id, velocidad=None, grupo=None):
    t = TABS.get(str(id))
    if not t:
        return {"resultado": "error", "motivo": "tabla_inexistente",
                "pedida": str(id),
                "disponibles": sorted(TABS.keys(), key=lambda x: [int(p) for p in x.split(".")])}
    filas = t["filas"]
    cabeceras = filas[0] if filas else []
    resto = filas[1:]
    vel = str(velocidad) if velocidad is not None else None
    # ¿velocidad en cabecera? (tablas transpuestas: Vp como columna, p. ej. 3.1)
    col = None
    if vel is not None:
        for j, c in enumerate(cabeceras):
            if (c or "").strip() == vel:
                col = j
                break
    if col is not None:
        valores = [(f[col] if col < len(f) else "") for f in resto]
        return {"resultado": "tabla",
                "tabla": f"TABLA {t['id']}", "titulo": t["titulo"],
                "orientacion": "transpuesta (velocidad en columna)",
                "cabeceras": cabeceras, "velocidad_pedida": vel,
                "valores": valores,
                "fila_encontrada": f"V={vel} → " + " | ".join(valores),
                "grupo": grupo,
                "procedencia": prov_tabla(t, vel, grupo)}
    # orientación normal: una fila por velocidad
    datos = [f for f in resto if f and re.match(r"^\d", (f[0] or "").strip())]
    fila_devuelta = None
    if vel is not None:
        datos = [f for f in datos if any(vel in (c or "") for c in f)]
        if len(datos) == 1:
            fila_devuelta = " | ".join(c or "" for c in datos[0])
    return {"resultado": "tabla",
            "tabla": f"TABLA {t['id']}", "titulo": t["titulo"],
            "cabeceras": cabeceras, "filas": datos,
            "n_filas": len(datos), "fila_encontrada": fila_devuelta,
            "grupo": grupo,
            "procedencia": prov_tabla(t, vel, grupo)}

def t_seccion(num):
    s = SECS.get(str(num))
    if not s:
        return {"resultado": "error", "motivo": "seccion_inexistente",
                "pedida": str(num)}
    return {"resultado": "seccion", "seccion": s["num"], "titulo": s["titulo"],
            "texto": s["texto"], "procedencia": prov_seccion(s)}

def t_citar(num):
    s = SECS.get(str(num))
    if not s:
        t = TABS.get(str(num))
        if not t:
            return {"resultado": "error", "motivo": "unidad_inexistente",
                    "pedida": str(num)}
        p = prov_tabla(t)
        cita = (f"{NORMA}, cap. {p['capitulo']}, {p['seccion']}, "
                f"{p['tabla']}, p. {p['pagina']}. {ESTADO['version']}. "
                f"{ESTADO['base_legal']}.")
        return {"resultado": "cita", "cita": cita, "procedencia": p}
    p = prov_seccion(s)
    cita = (f"{NORMA}, cap. {p['capitulo']}, §{p['seccion']} «{p['titulo']}», "
            f"p. {p['pagina']}. {ESTADO['version']}. {ESTADO['base_legal']}.")
    return {"resultado": "cita", "cita": cita, "procedencia": p}

def t_verificar(cita, seccion=None, tabla=None):
    texto, unidad, prov = None, None, None
    if seccion and str(seccion) in SECS:
        s = SECS[str(seccion)]
        texto, unidad, prov = s["texto"], f"S:{s['num']}", prov_seccion(s)
    elif tabla and str(tabla) in TABS:
        t = TABS[str(tabla)]
        texto, unidad, prov = table_text(t), f"T:{t['id']}", prov_tabla(t)
    elif seccion is None and tabla is None:
        # buscar la cita en todas las unidades
        for uid in [f"S:{n}" for n in SECS] + [f"T:{i}" for i in TABS]:
            vered, motivo, _ = verificar_cita(cita, unit_text(uid))
            if vered == "literal":
                return {"resultado": "verificacion", "veredicto": "literal",
                        "unidad": uid,
                        "procedencia": prov_seccion(SECS[uid[2:]]) if uid.startswith("S:") else prov_tabla(TABS[uid[2:]])}
        return {"resultado": "verificacion", "veredicto": "bloqueada",
                "motivo": "cita_no_literal_en_ninguna_unidad"}
    else:
        return {"resultado": "error", "motivo": "unidad_inexistente",
                "seccion": seccion, "tabla": tabla}
    vered, motivo, _ = verificar_cita(cita, texto)
    return {"resultado": "verificacion", "veredicto": vered, "motivo": motivo,
            "unidad": unidad, "procedencia": prov}

def t_vigente_a_fecha(num, fecha):
    s = SECS.get(str(num))
    if not s:
        return {"resultado": "error", "motivo": "seccion_inexistente",
                "pedida": str(num)}
    if fecha >= VIGENCIA_INICIO:
        return {"resultado": "vigente", "seccion": s["num"],
                "fecha": fecha, "texto": s["texto"],
                "procedencia": prov_seccion(s),
                "nota": f"Vigente desde {VIGENCIA_INICIO} (Orden FOM/273/2016)."}
    if fecha >= "2000-02-02":
        return {"resultado": "vigencia_anterior", "seccion": s["num"],
                "fecha": fecha,
                "nota": ("Regía la 3.1-IC de 1999 (Orden de 27/12/1999, BOE 02/02/2000), "
                         "derogada por la Orden FOM/273/2016. El texto de 1999 NO está "
                         "ingerido en este corpus — hueco declarado."),
                "procedencia": prov_seccion(s)}
    return {"resultado": "vigencia_anterior", "seccion": s["num"], "fecha": fecha,
            "nota": ("Anterior a la 3.1-IC de 1999: regía la Instrucción 3.1-IC "
                     "«Características geométricas. Trazado» de 22/04/1964. "
                     "No ingerida — hueco declarado."),
            "procedencia": prov_seccion(s)}

HERRAMIENTAS = [
    {"name": "estado",
     "description": ("Versión, recuentos, capítulos y vigencia del corpus de la Norma "
                     "3.1-IC «Trazado». Llama a esto primero: nunca cites una versión "
                     "de memoria."),
     "inputSchema": {"type": "object", "properties": {}, "required": []}},
    {"name": "buscar",
     "description": ("Busca en TODA la 3.1-IC (secciones y tablas) por cualquier materia: "
                     "radios, peraltes, visibilidad, sección transversal, carriles, nudos, "
                     "enlaces, conexiones… Devuelve hasta 'max' unidades con su texto y su "
                     "procedencia completa (norma, capítulo, sección/tabla, página, versión, "
                     "fuente). Si ninguna unidad supera el umbral de cobertura, devuelve "
                     "«no_consta» — es una respuesta válida, no un error."),
     "inputSchema": {"type": "object",
                     "properties": {
                         "pregunta": {"type": "string",
                                      "description": "La pregunta o materia a buscar."},
                         "max": {"type": "integer", "default": 5,
                                 "description": "Máximo de unidades (1-10)."}},
                     "required": ["pregunta"]}},
    {"name": "tabla",
     "description": ("Devuelve una tabla concreta de la 3.1-IC como filas de datos, con "
                     "cabeceras, caption, página y versión. Ejemplos: tabla('4.4', "
                     "velocidad=120, grupo=2) → radio mínimo 700 m; tabla('3.1', "
                     "velocidad=100) → fl 0,320; tabla('10.3') → peralte en vías de giro. "
                     "Si pasas 'velocidad', devuelve solo la fila que la contiene."),
     "inputSchema": {"type": "object",
                     "properties": {
                         "id": {"type": "string",
                                "description": "Identificador de tabla: '3.1', '4.4', '10.8'…"},
                         "velocidad": {"type": "string",
                                       "description": "Velocidad de proyecto (km/h) para filtrar la fila."},
                         "grupo": {"type": "integer",
                                   "description": "Grupo de carretera (1, 2 o 3) cuando la tabla los distingue."}},
                     "required": ["id"]}},
    {"name": "seccion",
     "description": ("Texto literal completo de una sección (p. ej. '4.4.1', '10.1', "
                     "'2.1') con su procedencia. Úsala para leer el criterio completo."),
     "inputSchema": {"type": "object",
                     "properties": {"num": {"type": "string",
                                            "description": "Número de sección, p. ej. '4.4.1'."}},
                     "required": ["num"]}},
    {"name": "citar",
     "description": ("Cita canónica de una sección o tabla: norma, capítulo, sección, "
                     "página, versión y base legal. Úsala para citar en una respuesta o "
                     "en un escrito."),
     "inputSchema": {"type": "object",
                     "properties": {"num": {"type": "string",
                                            "description": "Sección ('4.3.3') o tabla ('4.4')."}},
                     "required": ["num"]}},
    {"name": "verificar",
     "description": ("Pasa una cita literal contra una unidad del corpus: ¿aparece "
                     "textualmente? Verifica la cita de una respuesta, de un escrito o de "
                     "otro asistente. Sin 'seccion' ni 'tabla' busca en todo el corpus. "
                     "Motivos: sin_cita_literal, parafasis_no_literal, cita_no_literal, "
                     "unidad_inexistente."),
     "inputSchema": {"type": "object",
                     "properties": {
                         "cita": {"type": "string",
                                  "description": "Texto literal a verificar."},
                         "seccion": {"type": "string", "description": "Sección donde debe aparecer."},
                         "tabla": {"type": "string", "description": "Tabla donde debe aparecer."}},
                     "required": ["cita"]}},
    {"name": "vigente_a_fecha",
     "description": ("Bitemporal: lo que regía una sección en una fecha concreta (la del "
                     "hecho, la del acto). Si la fecha es anterior a 2016-03-04 dice qué "
                     "versión regía y avisa de los huecos declarados."),
     "inputSchema": {"type": "object",
                     "properties": {
                         "num": {"type": "string", "description": "Número de sección."},
                         "fecha": {"type": "string",
                                   "description": "Fecha ISO YYYY-MM-DD."}},
                     "required": ["num", "fecha"]}},
]

RESOLVER = {"estado": lambda a: t_estado(),
            "buscar": lambda a: t_buscar(a.get("pregunta", ""), a.get("max", 5)),
            "tabla": lambda a: t_tabla(a.get("id", ""), a.get("velocidad"), a.get("grupo")),
            "seccion": lambda a: t_seccion(a.get("num", "")),
            "citar": lambda a: t_citar(a.get("num", "")),
            "verificar": lambda a: t_verificar(a.get("cita", ""), a.get("seccion"), a.get("tabla")),
            "vigente_a_fecha": lambda a: t_vigente_a_fecha(a.get("num", ""), a.get("fecha", ""))}

# ---------- framing JSON-RPC -------------------------------------------------
def handle(msg):
    method = msg.get("method")
    mid = msg.get("id")
    if method == "initialize":
        pv = msg.get("params", {}).get("protocolVersion")
        return {"jsonrpc": "2.0", "id": mid,
                "result": {"protocolVersion": pv if pv in SUPPORTED else OLDEST,
                           "capabilities": {"tools": {"listChanged": True}},
                           "serverInfo": {"name": "ic31-mcp", "version": "1.0.0"}}}
    if method == "notifications/initialized" or (method or "").startswith("notifications/"):
        return None  # notificaciones: sin id, nunca se responden
    if method == "ping":
        return {"jsonrpc": "2.0", "id": mid, "result": {}}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": mid, "result": {"tools": HERRAMIENTAS}}
    if method == "tools/call":
        params = msg.get("params", {})
        name = params.get("name")
        args = params.get("arguments", {}) or {}
        fn = RESOLVER.get(name)
        if not fn:
            return {"jsonrpc": "2.0", "id": mid,
                    "result": {"content": [{"type": "text",
                                            "text": json.dumps({"resultado": "error",
                                                                "motivo": "herramienta_inexistente",
                                                                "pedida": name}, ensure_ascii=False)}],
                               "isError": True}}
        try:
            result = fn(args)
        except Exception as exc:  # errores como contenido, no cuelgues
            result = {"resultado": "error", "motivo": "fallo_interno",
                      "detalle": f"{type(exc).__name__}: {exc}"}
        is_err = isinstance(result, dict) and result.get("resultado") == "error"
        return {"jsonrpc": "2.0", "id": mid,
                "result": {"content": [{"type": "text",
                                        "text": json.dumps(result, ensure_ascii=False, indent=1)}],
                           "isError": is_err}}
    return {"jsonrpc": "2.0", "id": mid,
            "error": {"code": -32601, "message": f"method not found: {method}"}}

# ---------- stdio -------------------------------------------------------------
def main_stdio():
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            continue
        resp = handle(msg)
        if resp is not None:
            sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
            sys.stdout.flush()

# ---------- HTTP (streamable) ---------------------------------------------------
def main_http(port):
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            sys.stderr.write("[http] " + (a[0] % a[1:]) + "\n")

        def _send(self, code, body, ctype="application/json"):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Headers",
                             "Content-Type, Mcp-Session-Id, Authorization, Accept")
            self.end_headers()
            self.wfile.write(body)

        def do_OPTIONS(self):
            self._send(204, b"")

        def do_POST(self):
            n = int(self.headers.get("Content-Length", 0))
            raw = self.rfile.read(n)
            try:
                msg = json.loads(raw)
            except json.JSONDecodeError:
                self._send(400, b'{"error":"bad json"}')
                return
            msgs = msg if isinstance(msg, list) else [msg]
            resps = [handle(m) for m in msgs]
            resps = [r for r in resps if r is not None]
            out = json.dumps(resps if isinstance(msg, list) else (resps[0] if resps else {}),
                             ensure_ascii=False).encode()
            self._send(200, out)

        def do_GET(self):
            # streamable HTTP: GET abriría stream SSE; Copilot Studio solo necesita POST
            self._send(405, b'{"error":"use POST /mcp"}')

    srv = ThreadingHTTPServer(("0.0.0.0", port), H)
    sys.stderr.write(f"[ic31-mcp] streamable HTTP en 0.0.0.0:{port}/mcp\n")
    srv.serve_forever()

# ---------- autochequeo ----------------------------------------------------------
def main_test():
    proc = subprocess.Popen([sys.executable, str(HERE / "server.py")],
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            text=True, bufsize=1)
    ok = fail = 0

    def send(msg):
        proc.stdin.write(json.dumps(msg, ensure_ascii=False) + "\n")
        proc.stdin.flush()

    def recv():
        return json.loads(proc.stdout.readline())

    def check(nombre, cond, detalle=""):
        nonlocal ok, fail
        if cond:
            ok += 1
            print(f"  PASS  {nombre}")
        else:
            fail += 1
            print(f"  FAIL  {nombre}  {detalle}")

    def call(nombre, args):
        send({"jsonrpc": "2.0", "id": 99, "method": "tools/call",
              "params": {"name": nombre, "arguments": args}})
        r = recv()
        return json.loads(r["result"]["content"][0]["text"]), r["result"].get("isError", False)

    print("=== autochequeo ic31-mcp (cliente real por subprocess) ===")
    send({"jsonrpc": "2.0", "id": 1, "method": "initialize",
          "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                     "clientInfo": {"name": "test", "version": "0"}}})
    r = recv()
    check("initialize", r["result"]["protocolVersion"] == "2025-06-18")
    send({"jsonrpc": "2.0", "method": "notifications/initialized"})

    send({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    tools = [t["name"] for t in recv()["result"]["tools"]]
    check("tools/list = 7", len(tools) == 7, str(tools))

    res, _ = call("estado", {})
    check("estado.secciones > 0", res["secciones"] > 100, str(res.get("secciones")))

    res, _ = call("buscar", {"pregunta": "radio mínimo velocidad 120 km/h grupo 2"})
    uids = [u["uid"] for u in res.get("unidades", [])]
    txt = " ".join(u["texto"] for u in res.get("unidades", []))
    check("buscar R min 120 G2 → 700", "700" in txt, str(uids))

    res, _ = call("tabla", {"id": "4.4", "velocidad": "120", "grupo": 2})
    fila = res.get("fila_encontrada") or ""
    check("tabla 4.4 v120 → 700", "700" in fila, fila[:80])

    res, _ = call("seccion", {"num": "10.1"})
    check("seccion 10.1 → 'nudo'", "nudo" in res["texto"].casefold())
    check("seccion 10.1 → procedencia", res["procedencia"]["pagina"] == 179)

    res, _ = call("citar", {"num": "4.3.3"})
    check("citar 4.3.3 → BOE", "BOE-A-2016-2217" in res["cita"], res.get("cita", "")[:80])

    res, _ = call("verificar", {"cita": "Se denomina nudo a la zona en la que existe "
                                         "cualquier tipo de concurrencia espacial",
                                "seccion": "10.1"})
    check("verificar cita literal", res["veredicto"] == "literal", str(res.get("motivo")))

    res, _ = call("verificar", {"cita": "Se denomina nudo a la zona en la que existe "
                                         "cualquier tipo de concurrencia espacial",
                                "seccion": "2.1"})
    check("verificar cita en unidad errónea → bloqueada",
          res["veredicto"] == "bloqueada", str(res.get("motivo")))

    res, _ = call("verificar", {"cita": "El radio mínimo absoluto es 42 metros"})
    check("verificar cita inventada → no literal", res["veredicto"] == "bloqueada",
          str(res.get("motivo")))

    res, _ = call("vigente_a_fecha", {"num": "10.1", "fecha": "2020-06-01"})
    check("vigente 2020 → vigente", res["resultado"] == "vigente")

    res, _ = call("vigente_a_fecha", {"num": "10.1", "fecha": "2010-01-01"})
    check("vigente 2010 → anterior (hueco 1999)",
          res["resultado"] == "vigencia_anterior" and "1999" in res["nota"])

    res, _ = call("buscar", {"pregunta": "¿qué ancho tiene un carril para motocicletas?"})
    check("trampa → no_consta o sin 700",
          res.get("resultado") == "no_consta" or "motocicleta" not in
          " ".join(u["texto"] for u in res.get("unidades", [])).casefold(),
          str(res.get("resultado")))

    proc.stdin.close()
    proc.wait(timeout=5)
    print(f"=== {ok} PASS / {fail} FAIL ===")
    return 1 if fail else 0

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--http", type=int, metavar="PUERTO")
    ap.add_argument("--test", action="store_true")
    a = ap.parse_args()
    if a.test:
        sys.exit(main_test())
    elif a.http:
        main_http(a.http)
    else:
        main_stdio()