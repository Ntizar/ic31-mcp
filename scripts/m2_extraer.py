#!/usr/bin/env python3
"""M2+M3 — IC31 (Norma 3.1-IC Trazado, ed. 2020).

Fuente: PDF ministerial (235 pag.) via pymupdf (el BOE solo tiene imagenes).
Pasos: texto completo con marcadores de pagina -> indice del PDF ->
secciones del cuerpo -> capitulos -> tablas (find_tables) -> captions.
Salida: corpus/ + informe_m2.json (criterios 1 y 2 del contrato).
"""
import json
import pathlib
import re

import pymupdf

SCRATCH = "/home/nan/.hermes/profiles/virgo/cache/scratch"
PROY = pathlib.Path("/home/nan/Projects/ic31")
CORP = PROY / "corpus"
CORP.mkdir(parents=True, exist_ok=True)

d = pymupdf.open(f"{SCRATCH}/ic31.pdf")
paginas = [p.get_text() for p in d]

# --- 1. texto completo con marcadores de pagina -------------------------
with open(CORP / "texto_completo.txt", "w", encoding="utf-8") as f:
    for i, t in enumerate(paginas):
        f.write(f"\n<<<PAG {i+1}>>>\n{t}")

# --- 2. indice del PDF (front matter; unir lineas y sacar entradas) -----
idx_texto = " ".join(paginas[3:14])
pat_idx = re.compile(
    r"(\d+(?:\.\d+)*)\s+"
    r"([A-ZÁÉÍÓÚÑ0-9º,;:«»'()/.\- ]+?)\s*"
    r"\.{3,}\s*(\d{1,3})(?=\s|$)"
)
indice = {}
for m in pat_idx.finditer(idx_texto):
    num = m.group(1)
    if num not in indice:
        indice[num] = {
            "titulo": re.sub(r"\s+", " ", m.group(2)).strip(),
            "pagina": int(m.group(3)),
        }

# --- 3. secciones del cuerpo (cabeceras NUM + TITULO MAYUSCULA) ---------
pat_sec = re.compile(
    r"^(\d+(?:\.\d+)+)\s+([A-ZÁÉÍÓÚÑ0-9º,;:«»'()/.\- ]{4,})\s*$", re.M
)
cuerpo = {}
for i, t in enumerate(paginas):
    for m in pat_sec.finditer(t):
        num = m.group(1)
        if num not in cuerpo:
            cuerpo[num] = {"titulo": m.group(2).strip(), "pagina": i + 1}

# --- 4. capitulos ---------------------------------------------------------
pat_cap = re.compile(r"^Cap[ií]tulo\s+(\d+)\.?\s+(.+)$", re.M)
caps = {}
for i, t in enumerate(paginas):
    for m in pat_cap.finditer(t):
        caps[int(m.group(1))] = {"titulo": m.group(2).strip(), "pagina": i + 1}

# --- 5. tablas (find_tables) y captions -----------------------------------
tablas = []
for i, page in enumerate(d):
    try:
        tf = page.find_tables()
    except Exception:
        continue
    for tb in tf.tables:
        filas = tb.extract()
        filas = [[(c or "").strip() for c in fila] for fila in filas]
        tablas.append({"pagina": i + 1, "n_filas": len(filas), "filas": filas})

cap_pat = re.compile(r"(?:TABLA|Cuadro)\s+(\d+(?:\.\d+)*)", re.I)
captions = []
for i, t in enumerate(paginas):
    for m in cap_pat.finditer(t):
        captions.append({"pagina": i + 1, "id": m.group(1)})

# --- informe ---------------------------------------------------------------
rep = {
    "paginas": d.page_count,
    "chars_totales": sum(len(t) for t in paginas),
    "capitulos": len(caps),
    "capitulos_detalle": {str(k): v for k, v in sorted(caps.items())},
    "secciones_cuerpo": len(cuerpo),
    "secciones_indice": len(indice),
    "indice_en_cuerpo": len(set(indice) & set(cuerpo)),
    "solo_indice": sorted(set(indice) - set(cuerpo)),
    "solo_cuerpo": sorted(set(cuerpo) - set(indice)),
    "tablas_find_tables": len(tablas),
    "captions_tabla_cuadro": len(captions),
    "captions_ids": sorted({c["id"] for c in captions}),
}
json.dump(rep, open(CORP / "informe_m2.json", "w"), ensure_ascii=False, indent=1)
json.dump(tablas, open(CORP / "tablas_raw.json", "w"), ensure_ascii=False)
json.dump(indice, open(CORP / "indice.json", "w"), ensure_ascii=False, indent=1)
json.dump(cuerpo, open(CORP / "secciones.json", "w"), ensure_ascii=False, indent=1)

print(json.dumps(rep, ensure_ascii=False, indent=1))