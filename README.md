# ic31-mcp — la Norma 3.1-IC «Trazado» como MCP

Servidor **MCP de solo lectura** sobre la **Norma 3.1-IC «Trazado»** de la
*Instrucción de Carreteras* (España), con **procedencia incrustada**: cada
respuesta nombra la norma, el capítulo, la sección o tabla, la fila, la página,
la edición y la base legal de la que sale **cada valor**.

**El dato nunca vive en el modelo.** El corpus versionado es la fuente; el LLM
solo encamina la pregunta y redacta. El gate vive dentro del servidor: un valor
cuya cita no aparece literal en ese bloque → «no consta».

## Qué problema resuelve

Subir el PDF de 235 páginas a Copilot/ChatGPT y preguntar *¿cuál es el radio
mínimo a 120 km/h?* funciona un 60 % de las veces. El resto: la tabla equivocada,
un valor del grupo equivocado, una cita que no existe, y ninguna manera de
notarlo. Este servidor devuelve el valor **como dato** (fila, columna, página,
edición) y la cita queda **verificada literalmente** antes de salir.

## Medido (banco de 60 preguntas, cliente real)

- **hit@5: 50/54** · **gate: 52/54** · **trampas: 6/6 abstención** · **autochequeo: 14/14**
- Corpus: 126 secciones + 42 tablas, 10 capítulos, 390.495 caracteres.
- Cotejado contra **dos impresiones independientes**: BOE PDF (30/32) y MITMA (32/32).

## Instalación

**Sin dependencias** — Python 3.10+ (solo stdlib: `json`, `sqlite3`, `re`).

```bash
git clone https://github.com/Ntizar/ic31-mcp.git
cd ic31-mcp
python3 mcp/server.py --test        # autochequeo: 14 checks
```

## Uso

### stdio (Claude Desktop, VS Code, ChatGPT de escritorio)

```json
{"mcpServers": {"ic31": {"command": "python3",
  "args": ["/ruta/absoluta/a/ic31-mcp/mcp/server.py"]}}}
```

### HTTP (Copilot Studio, cualquier cliente MCP)

```bash
python3 mcp/server.py --http 8765
# → streamable HTTP en http://localhost:8765/mcp
```

## Las 7 herramientas

| Herramienta | Para qué |
|---|---|
| `estado()` | Versión, recuentos, capítulos, vigencia. **Paso 0** — nunca citar versión de memoria. |
| `buscar(pregunta, max)` | Toda la norma por cualquier materia. Devuelve unidades con procedencia. «no_consta» incluido. |
| `tabla(id, velocidad, grupo)` | Tabla como filas de datos. Las dos orientaciones (Vp en fila o en columna). |
| `seccion(num)` | Texto literal completo de una sección. |
| `citar(num)` | Cita canónica: norma, capítulo, sección, página, versión, base legal. |
| `verificar(cita, seccion?, tabla?)` | El gate: ¿aparece literal? Motivos de bloqueo. |
| `vigente_a_fecha(num, fecha)` | Bitemporal: qué regía ese día (huecos 1999/1964 declarados). |

## Procedencia: cada valor nombra su fuente

```json
{
  "valor": "700",
  "procedencia": {
    "norma": "3.1-IC «Trazado» de la Instrucción de Carreteras",
    "capitulo": "4 — Trazado en planta",
    "tabla": "TABLA 4.4 — RELACIÓN VELOCIDAD DE PROYECTO - RADIO MÍNIMO - PERALTE MÁXIMO",
    "pagina": 42,
    "version": "ed. 2020 · NIPO 796-20-013-7",
    "base_legal": "Orden FOM/273/2016 · BOE-A-2016-2217 · vigente desde 04/03/2016",
    "fuente": "PDF ministerio 2020 (pymupdf) · cotejado: BOE PDF 30/32 · MITMA 32/32"
  }
}
```

## El gate

Tres asserts: la unidad existe · el bloque existe · **la cita es literal**
(NFC, sin quitar tildes). Un fallo degrada a «no consta» — nunca se reescribe.
Motivos: `sin_cita_literal`, `parafasis_no_literal`, `cita_no_literal`,
`unidad_inexistente`.

## Copilot Studio

- Transporte **streamable HTTP** (`--http`) + endpoint HTTPS público.
- **Orquestación generativa obligada.**
- 5 créditos por acción; **cero-coste** con licencia M365 Copilot.
- System prompt: mapa de los 10 capítulos + «cita solo lo que devolvió la
  herramienta; *no consta* es respuesta; modo extractivo».

## Corpus

| Fichero | Qué es |
|---|---|
| `corpus/mcp_corpus.json` | 126 secciones + 42 tablas **con procedencia**. |
| `corpus/texto_completo.txt` | Texto crudo del PDF (390.495 chars). |
| `corpus/banco.jsonl` | Banco de 60 preguntas (32 tablas + 22 secciones + 6 trampas). |
| `corpus/informe_m5.md` | Informe: M0–M3 + veredicto por pregunta. |

**Fuente:** PDF del Ministerio (ed. 2020, NIPO 796-20-013-7), extraído con pymupdf.
**Base legal:** Orden FOM/273/2016, BOE-A-2016-2217, vigente desde 04/03/2016.
**Cotejo:** BOE PDF (237 págs.) 30/32 · MITMA PDF 32/32.

## Scripts

```bash
python3 scripts/mcp_build_corpus.py   # reconstruye corpus/mcp_corpus.json
python3 scripts/mcp_harness.py        # 60 preguntas por el servidor
python3 scripts/m5_metodos.py         # comparación M0–M3
```

## Huecos declarados

- Tabla 2.2 «Tipo de relieve» (caption sin tabla física).
- 3.1-IC 1999 y 1964 no ingeridas (la herramienta bitemporal avisa del hueco).
- 4 fallos de 54 (ranking léxico sin semántica) → capa vectorial RRF, fase 2.

## Licencia

- **Código:** MIT (ver `LICENSE`).
- **Corpus:** derivado de la 3.1-IC «Trazado» (norma de administración pública
  española, Orden FOM/273/2016, BOE-A-2016-2217) y de la edición 2020 del
  Ministerio. Norma de dominio público; la extracción, la estructuración y la
  procedencia son de este repo.