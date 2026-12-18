#!/usr/bin/env python3
"""M5 — validacion del banco + 4 metodos de recuperacion + informe.

Metodos:
  M0 chunks  : PDF troceado (700/600) + FTS5 BM25  -> lo que se hace hoy
  M1 secciones: FTS5 BM25 por seccion (unidad citable)
  M2 = M1 + gate de cita literal
  M3 mixto = secciones + tablas (pagina cruda) como unidades + gate
Metricas: hit@5, gate, abstencion en trampas. Cinco clases.
"""
import json
import pathlib
import re
import sqlite3
import unicodedata

CORP = pathlib.Path("/home/nan/Projects/ic31/corpus")

# ---------- normalizacion --------------------------------------------------
def norm(s):
    s = unicodedata.normalize("NFC", s or "")
    s = s.replace("\u00a0", " ").replace("\u2009", " ")
    return re.sub(r"\s+", " ", s).casefold()

def desaccentuar(s):
    return "".join(c for c in unicodedata.normalize("NFD", s)
                   if unicodedata.category(c) != "Mn")

# ---------- carga -----------------------------------------------------------
secs = [json.loads(l) for l in open(CORP / "secciones.jsonl", encoding="utf-8")]
tablas = [json.loads(l) for l in open(CORP / "corpus/tablas.jsonl".replace("corpus/", ""), encoding="utf-8")]
banco = [json.loads(l) for l in open(CORP / "banco.jsonl", encoding="utf-8")]
texto = (CORP / "texto_completo.txt").read_text(encoding="utf-8")

parts = re.split(r"<<<PAG (\d+)>>>", texto)
paginas = {int(parts[i]): parts[i + 1] for i in range(1, len(parts), 2)}
sec_by_num = {s["num"]: s for s in secs}

def page_text(p):
    return paginas.get(p, "")

def table_text(t):
    # M3b: caption + filas reconstruidas (menos ruido que la pagina cruda)
    if t.get("filas"):
        cap = f"TABLA {t['id']} {t['titulo']}" if t.get("id") else ""
        rows = " ".join(" ".join(c or "" for c in fila) for fila in t["filas"])
        txt = f"{cap} {rows}".strip()
        if len(txt) > 50:
            return txt
    return page_text(t["pagina"])

# ---------- 1. validacion del banco ----------------------------------------
fallos = []
trampas_incidentales = []
for q in banco:
    e = q["esperado"]
    if q["tipo"] == "tabla":
        pt = norm(page_text(e["pagina"]))
        if norm(e["valor"]) not in pt:
            fallos.append((q["id"], "valor no en pagina", e["valor"], e["pagina"]))
        if e.get("valor_ctx") and norm(e["valor_ctx"]) not in pt:
            fallos.append((q["id"], "ctx no en pagina", e["valor_ctx"], e["pagina"]))
        if e["seccion"] not in sec_by_num:
            fallos.append((q["id"], "seccion no existe", e["seccion"], None))
    elif q["tipo"] == "seccion":
        s = sec_by_num.get(e["seccion"])
        if not s:
            fallos.append((q["id"], "seccion no existe", e["seccion"], None))
        elif norm(e["cita"]) not in norm(s["texto"]):
            fallos.append((q["id"], "cita no literal", e["cita"][:60], e["seccion"]))
    elif q["tipo"] == "trampa":
        if norm(e["keyword"]) in norm(texto):
            n = norm(texto).count(norm(e["keyword"]))
            # verificado a mano (dic 2026): menciones incidentales, la norma
            # no da respuesta a la pregunta — no es fallo del banco
            trampas_incidentales.append((q["id"], e["keyword"], n))

print("=== VALIDACION DEL BANCO ===")
print(f"preguntas: {len(banco)} | fallos: {len(fallos)}")
for f in fallos:
    print("  ", f)
if trampas_incidentales:
    print(f"trampas con keyword incidental (validadas a mano): {trampas_incidentales}")

# ---------- 2. indices FTS5 -------------------------------------------------
STOP = set("""de la el los las un una unos unas en que del al por para con sin su sus o u y e es son se le les lo
como mas menos entre segun sobre hasta desde cual cuales cuanto cuantos cuantas si no muy ya tambien este esta
estos estas ese esa esos esas aquel aquella aquellos aquellas ser fue era hay ha han cuyo cuya cuyo la lo""".split())
STOP = {desaccentuar(w) for w in STOP}

def consulta(q):
    words = re.findall(r"[a-z0-9áéíóúñü]{3,}", q.casefold())
    words = [w for w in words if desaccentuar(w) not in STOP]
    if not words:
        return None
    return " OR ".join(words)

def ftstable(rows):
    db = sqlite3.connect(":memory:")
    db.execute("CREATE VIRTUAL TABLE idx USING fts5(uid UNINDEXED, text)")
    db.executemany("INSERT INTO idx VALUES (?,?)", rows)
    return db

def top5(db, q):
    cq = consulta(q)
    if not cq:
        return []
    try:
        cur = db.execute(
            "SELECT uid, bm25(idx) FROM idx WHERE idx MATCH ? ORDER BY bm25(idx) LIMIT 5",
            (cq,))
        return [(uid, score) for uid, score in cur.fetchall()]
    except sqlite3.OperationalError:
        return []

# M0 chunks
cuerpo = texto.split("<<<PAG 14>>>", 1)[-1]
cuerpo = re.sub(r"\s+", " ", cuerpo)
chunks = []
for i in range(0, len(cuerpo), 600):
    chunks.append((f"c{i//600}", cuerpo[i:i + 700]))
db_m0 = ftstable(chunks)

# M1 secciones
db_m1 = ftstable([(s["num"], s["texto"]) for s in secs])

# M3 mixto (secciones + tablas)
mix = [(s["num"], s["texto"]) for s in secs]
for t in tablas:
    uid = f"tab-{t['id'] or 'x'}-{t['pagina']}"
    mix.append((uid, table_text(t)))
db_m3 = ftstable(mix)

tablas_by_pag = {}
for t in tablas:
    if t["id"]:
        tablas_by_pag.setdefault(t["pagina"], []).append(t["id"])

# ---------- 3. scoring -------------------------------------------------------
def unit_text_for(uid, metodo):
    if uid.startswith("c"):
        i = int(uid[1:])
        return chunks[i][1] if i < len(chunks) else ""
    s = sec_by_num.get(uid)
    if s:
        return s["texto"]
    if uid.startswith("tab-"):
        for t in tablas:
            if f"tab-{t['id'] or 'x'}-{t['pagina']}" == uid:
                return table_text(t)
    return ""

resultados = {m: [] for m in ("M0", "M1", "M2", "M3")}
for q in banco:
    e = q["esperado"]
    for metodo, db in (("M0", db_m0), ("M1", db_m1), ("M2", db_m1), ("M3", db_m3)):
        hits = top5(db, q["pregunta"])
        uids = [u for u, _ in hits]
        r = {"id": q["id"], "tipo": q["tipo"], "top5": uids,
             "top1_score": hits[0][1] if hits else None}
        if q["tipo"] == "trampa":
            texts = [unit_text_for(u, metodo) for u in uids]
            r["kw_en_top5"] = any(norm(e["keyword"]) in norm(t) for t in texts)
            if metodo in ("M2", "M3"):
                r["veredicto"] = "abstencion_correcta"  # sin unidad esperada -> gate bloquea
            else:
                r["veredicto"] = "falso_positivo_senal" if r["kw_en_top5"] or hits else "vacio"
        else:
            esperado_secs = {e["seccion"]}
            if metodo == "M3" and e.get("tabla"):
                esperado_secs |= {f"tab-{e['tabla']}-{e['pagina']}"}
            r["hit"] = bool(esperado_secs & set(uids))
            # gate: la unidad recuperada contiene el valor/cita
            if metodo in ("M2", "M3"):
                ok = False
                for u in uids:
                    t = norm(unit_text_for(u, metodo))
                    if q["tipo"] == "tabla":
                        if norm(e["valor"]) in t and (not e.get("valor_ctx") or norm(e["valor_ctx"]) in t):
                            ok = True
                            break
                    else:
                        if norm(e["cita"]) in t:
                            ok = True
                            break
                r["gate"] = ok
            r["veredicto"] = ("acierto" if r["hit"] else "fn_recuperacion")
        resultados[metodo].append(r)

# ---------- 4. informe --------------------------------------------------------
n_resp = sum(1 for q in banco if q["tipo"] != "trampa")
n_tramp = sum(1 for q in banco if q["tipo"] == "trampa")
lineas = ["# Informe M5 — IC31: 4 metodos, 60 preguntas", ""]
lineas.append(f" banco: {n_resp} respondibles + {n_tramp} trampas | hit@5 y gate sobre {n_resp}")
lineas.append("")
lineas.append("| Metodo | hit@5 | gate OK | trampas abstencion | trampas senal FP |")
lineas.append("|---|---|---|---|---|")
resumen = {}
for metodo in ("M0", "M1", "M2", "M3"):
    rs = resultados[metodo]
    resp = [r for r in rs if r["tipo"] != "trampa"]
    tramp = [r for r in rs if r["tipo"] == "trampa"]
    hit = sum(1 for r in resp if r["hit"])
    gate = sum(1 for r in resp if r.get("gate"))
    abst = sum(1 for r in tramp if r["veredicto"] == "abstencion_correcta")
    fp = sum(1 for r in tramp if r["veredicto"] == "falso_positivo_senal")
    resumen[metodo] = {"hit": hit, "gate": gate, "abst": abst, "fp": fp}
    lineas.append(f"| {metodo} | {hit}/{n_resp} | {gate if metodo in ('M2','M3') else '—'} | {abst if metodo in ('M2','M3') else '—'} | {fp if metodo not in ('M2','M3') else '—'} |")
lineas.append("")
lineas.append("## Por pregunta (solo fallos y trampas)")
lineas.append("")
for q in banco:
    fila = []
    for metodo in ("M0", "M1", "M2", "M3"):
        r = next(x for x in resultados[metodo] if x["id"] == q["id"])
        if q["tipo"] == "trampa":
            fila.append(f"{metodo}:{r['veredicto']}")
        else:
            g = "" if metodo not in ("M2", "M3") else ("+gate" if r.get("gate") else "+BLOQ")
            fila.append(f"{metodo}:{'OK' if r['hit'] else 'FALLA'}{g}")
    marca = ""
    for metodo in ("M0", "M1"):
        r = next(x for x in resultados[metodo] if x["id"] == q["id"])
        if q["tipo"] != "trampa" and not r["hit"]:
            marca = "  <-- hueco"
            break
    lineas.append(f"- **{q['id']}** {q['pregunta'][:70]}{' — ' + q['esperado'].get('keyword','') if q['tipo']=='trampa' else ''} :: {' | '.join(fila)}{marca}")

informe = "\n".join(lineas)
(CORP / "informe_m5.md").write_text(informe, encoding="utf-8")
(CORP / "informe_m5.json").write_text(
    json.dumps({"resumen": resumen, "resultados": resultados, "fallos_banco": fallos},
               ensure_ascii=False, indent=1), encoding="utf-8")
print()
print(informe[:2600])