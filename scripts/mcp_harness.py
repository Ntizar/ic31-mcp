#!/usr/bin/env python3
"""Harness: las 60 preguntas del banco, a través del MCP servidor (cliente real).

Mide lo que mide M3 (hit@5 + gate) pero por el camino que recorrerá Copilot:
subprocess -> tools/call buscar -> unidades con procedencia.
"""
import json
import subprocess
import sys
import unicodedata
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
CORP = HERE / "corpus"

def norm(s):
    s = unicodedata.normalize("NFC", s or "")
    return re.sub(r"\s+", " ", s.replace("\u00a0", " ")).casefold()

import re  # noqa: E402

banco = [json.loads(l) for l in open(CORP / "banco.jsonl", encoding="utf-8")]

proc = subprocess.Popen([sys.executable, str(HERE / "mcp" / "server.py")],
                        stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                        text=True, bufsize=1)

def call(pregunta, max=5):
    proc.stdin.write(json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                 "params": {"name": "buscar",
                                            "arguments": {"pregunta": pregunta, "max": max}}}) + "\n")
    proc.stdin.flush()
    r = json.loads(proc.stdout.readline())
    return json.loads(r["result"]["content"][0]["text"])

res = {"hit": 0, "gate": 0, "abst": 0, "fallos": [], "trampas": []}
for q in banco:
    e = q["esperado"]
    out = call(q["pregunta"])
    unidades = out.get("unidades", [])
    uids = [u["uid"] for u in unidades]
    txts = [norm(u["texto"]) for u in unidades]

    if q["tipo"] == "tabla":
        want = f"T:{e['tabla']}"
        vals = [norm(e["valor"])] + ([norm(e["valor_ctx"])] if e.get("valor_ctx") else [])
        hit = want in uids
        gate = all(any(v in t for t in txts) for v in vals)
    elif q["tipo"] == "seccion":
        want = f"S:{e['seccion']}"
        hit = want in uids
        gate = any(norm(e["cita"]) in t for t in txts)
    else:
        want = None
        hit = True  # trampas: se mide aparte
        gate = None

    if q["tipo"] == "trampa":
        abst = out.get("resultado") == "no_consta" or want not in uids
        res["trampas"].append((q["id"], abst, out.get("resultado")))
        res["abst"] += abst
    else:
        res["hit"] += hit
        res["gate"] += gate
        if not hit or not gate:
            res["fallos"].append((q["id"], "hit" if not hit else "gate", uids[:3]))

proc.stdin.close()
proc.wait(timeout=5)

n = sum(1 for q in banco if q["tipo"] != "trampa")
print(f"=== MCP HARNESS (cliente real) ===")
print(f"hit@5:  {res['hit']}/{n}")
print(f"gate:   {res['gate']}/{n}")
print(f"trampas abstención: {res['abst']}/6")
print("fallos:")
for f in res["fallos"]:
    print("  ", f)