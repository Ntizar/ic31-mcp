#!/usr/bin/env python3
"""Enriquece secciones + tablas con procedencia -> corpus/mcp_corpus.json.

La procedencia NO se añade al responder: es una columna del corpus.
"""
import json
import pathlib

CORP = pathlib.Path("/home/nan/Projects/ic31/corpus")

CHAPTERS = {
    1: "Introducción y objeto de la norma",
    2: "Carreteras: Generalidades",
    3: "Datos Básicos para el Estudio del Trazado",
    4: "Trazado en planta",
    5: "Trazado en Alzado",
    6: "Coordinación de Trazado en planta y Alzado",
    7: "Sección Transversal",
    8: "Carriles Adicionales y otros Elementos de Trazado",
    9: "Conexiones y Accesos a las Carreteras",
    10: "Nudos",
}

VERSION = "ed. 2020 · NIPO 796-20-013-7"
BASE_LEGAL = ("Orden FOM/273/2016, de 19 de febrero · BOE-A-2016-2217 · "
              "vigente desde 04/03/2016")
FUENTE = ("PDF ministerio 2020 (pymupdf) · cotejado: BOE PDF 30/32 · MITMA 32/32")

secs = [json.loads(l) for l in open(CORP / "secciones.jsonl", encoding="utf-8")]
tablas = [json.loads(l) for l in open(CORP / "tablas.jsonl", encoding="utf-8")]

pag_sec = sorted([(s["pagina"], s["num"]) for s in secs])

def sec_de(p):
    r = [n for pp, n in pag_sec if pp <= p]
    return r[-1] if r else None

def cap_de(num):
    return int(num.split(".")[0])

out_secs = []
for s in secs:
    d = cap_de(s["num"])
    out_secs.append({**s, "capitulo": d, "capitulo_titulo": CHAPTERS.get(d, "?")})

out_tabs = []
# dedupe por id: puede haber dos tablas con el mismo id (una con filas-string)
best = {}
sin_id = []
for t in tablas:
    tid = t.get("id")
    if not tid:
        sin_id.append(t)
        continue
    if tid not in best or len(t.get("filas", [])) > len(best[tid].get("filas", [])):
        best[tid] = t
for tid, t in best.items():
    sec = sec_de(t["pagina"])
    d = cap_de(sec) if sec else None
    out_tabs.append({**t, "seccion": sec, "capitulo": d,
                     "capitulo_titulo": CHAPTERS.get(d, "?") if d else "?"})
out_tabs.extend(sin_id)

estado = {
    "norma": "3.1-IC «Trazado» de la Instrucción de Carreteras",
    "version": VERSION,
    "base_legal": BASE_LEGAL,
    "fuente": FUENTE,
    "secciones": len(out_secs),
    "tablas": len(out_tabs),
    "tablas_con_caption": sum(1 for t in out_tabs if t.get("id")),
    "capitulos": len(CHAPTERS),
    "banco_preguntas": 60,
    "vigencia_desde": "2016-03-04",
    "antecedente": "3.1-IC 1999 (Orden de 27/12/1999, BOE 02/02/2000) — no ingerida, hueco declarado",
}

out = {"estado": estado, "secciones": out_secs, "tablas": out_tabs}
(CORP / "mcp_corpus.json").write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
print(f"mcp_corpus.json: {len(out_secs)} secciones, {len(out_tabs)} tablas "
      f"({estado['tablas_con_caption']} con caption), {len(CHAPTERS)} capítulos")