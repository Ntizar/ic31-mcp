#!/usr/bin/env python3
"""M4-prep — corpus navegable: secciones con texto + tablas con caption.

Sacas de texto_completo.txt / tablas_raw.json / captions.json:
  - corpus/secciones.jsonl : {num, titulo, pagina, texto} una fila por seccion
  - corpus/tablas.jsonl    : {id, titulo, pagina, filas} tablas con caption emparejada
  - digest_tablas.txt      : lectura humana para escribir el banco
"""
import json
import pathlib
import re

CORP = pathlib.Path("/home/nan/Projects/ic31/corpus")
txt = (CORP / "texto_completo.txt").read_text(encoding="utf-8")

parts = re.split(r"<<<PAG (\d+)>>>", txt)
paginas = {int(parts[i]): parts[i + 1] for i in range(1, len(parts), 2)}

pat_sec = re.compile(
    r"^(\d+(?:\.\d+)+)\s+([A-ZÁÉÍÓÚÑ0-9º,;:«»'()/.\- ]{4,})\s*$", re.M
)
# solo cuerpo (pags >= 14): el front matter (portada/prologo/indice) no es seccion.
# cada num se queda con la aparicion de texto mas largo (la real, no una referencia).
matches = []  # (num, titulo, pagina, start, end)
for p in sorted(paginas):
    if p < 14:
        continue
    t = paginas[p]
    for m in pat_sec.finditer(t):
        matches.append((m.group(1), m.group(2).strip(), p, m.start(), m.end()))

best = {}  # num -> (texto, titulo, pagina)
for i, (num, tit, p, s, e) in enumerate(matches):
    if i + 1 < len(matches):
        nnum, _, np_, ns, _ = matches[i + 1]
        end = ns if np_ == p else len(paginas[p])
    else:
        end = len(paginas[p])
    texto = re.sub(r"\n{3,}", "\n\n", paginas[p][e:end]).strip()
    if num not in best or len(texto) > len(best[num][0]):
        best[num] = (texto, tit, p)

sections = []
for num, (texto, tit, p) in sorted(best.items(), key=lambda kv: [int(x) for x in kv[0].split(".")]):
    if re.fullmatch(r"\d+\.\d{3}", num):  # separador de miles
        continue
    sections.append({"num": num, "titulo": tit, "pagina": p, "texto": texto})

with open(CORP / "secciones.jsonl", "w", encoding="utf-8") as f:
    for s in sections:
        f.write(json.dumps(s, ensure_ascii=False) + "\n")

# --- tablas con caption ----------------------------------------------------
tablas = json.loads((CORP / "tablas_raw.json").read_text())
caps = json.loads((CORP / "captions.json").read_text())
cap_by_pag = {}
for c in caps:
    cap_by_pag.setdefault(c["pagina"], []).append(c)

tablas_out = []
for t in tablas:
    p = t["pagina"]
    cap = None
    for cp in (p, p + 1):
        if cp in cap_by_pag:
            cap = cap_by_pag[cp][0]
            break
    tablas_out.append({
        "id": cap["id"] if cap else None,
        "titulo": cap["titulo"] if cap else None,
        "pagina": p,
        "n_filas": t["n_filas"],
        "filas": t["filas"],
    })

with open(CORP / "tablas.jsonl", "w", encoding="utf-8") as f:
    for t in tablas_out:
        f.write(json.dumps(t, ensure_ascii=False) + "\n")

# --- digest legible ---------------------------------------------------------
lines = []
for t in tablas_out:
    cab = f"### TABLA {t['id'] or '(sin caption)'} — {t['titulo'] or '?'} (pag {t['pagina']}, {t['n_filas']} filas)"
    lines.append(cab)
    for fila in t["filas"][:6]:
        lines.append("  | " + " | ".join((c or "")[:28] for c in fila))
    if len(t["filas"]) > 6:
        lines.append(f"  | ... ({len(t['filas']) - 6} filas mas)")
    lines.append("")
(CORP / "digest_tablas.txt").write_text("\n".join(lines), encoding="utf-8")

con_id = sum(1 for t in tablas_out if t["id"])
print(f"secciones: {len(sections)} | tablas: {len(tablas_out)} (con caption: {con_id})")
print("chars secciones:", sum(len(s['texto']) for s in sections))