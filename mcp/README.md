# ic31-mcp — el MCP de la Norma 3.1-IC «Trazado»

Servidor MCP de **solo lectura** sobre la 3.1-IC (Instrucción de Carreteras),
con **procedencia incrustada**: cada herramienta devuelve `{texto, unidad, cita,
capítulo, página, versión, fuente}`. El dato nunca vive en el modelo — el corpus
versionado es la fuente; el LLM solo encamina la pregunta y redacta.

## Uso

```bash
python3 mcp/server.py                  # stdio (NDJSON, stdout = protocolo)
python3 mcp/server.py --http 8765      # streamable HTTP en :8765/mcp
python3 mcp/server.py --test           # autochequeo: 14 checks como cliente real
python3 scripts/mcp_build_corpus.py    # reconstruye corpus/mcp_corpus.json
python3 scripts/mcp_harness.py         # 60 preguntas del banco por el servidor
```

## Las 7 herramientas

| Herramienta | Para qué |
|---|---|
| `estado()` | Versión, recuentos, capítulos, vigencia. **Paso 0** — nunca citar versión de memoria. |
| `buscar(pregunta, max)` | Toda la norma (secciones + tablas) por cualquier materia. Devuelve unidades con procedencia. Sin umbral → «no_consta». |
| `tabla(id, velocidad, grupo)` | Tabla como filas de datos. Las dos orientaciones (Vp en fila o en columna). |
| `seccion(num)` | Texto literal completo de una sección. |
| `citar(num)` | Cita canónica: norma, capítulo, sección, página, versión, base legal. |
| `verificar(cita, seccion?, tabla?)` | El gate: ¿aparece literal? Motivos: sin_cita_literal, parafasis, cita_no_literal. |
| `vigente_a_fecha(num, fecha)` | Bitemporal: qué regía ese día (huecos 1999/1964 declarados). |

## El gate (dentro, no en el modelo)

3 asserts: unidad existe · bloque existe · **cita literal** (NFC, sin quitar
tildes). Un fallo degrada a «no consta» — nunca se reescribe. El modelo solo
puede citar lo que la herramienta devolvió.

## Copilot Studio

- Transporte: **streamable HTTP** (`--http`), endpoint HTTPS público.
- **Orquestación generativa obligada** (sin ella, MCP no funciona).
- 5 créditos por acción; **cero-coste** con licencia M365 Copilot.
- System prompt: el mapa de los 10 capítulos + «cita solo lo que devolvió la
  herramienta; *no consta* es respuesta; modo extractivo».

## Cliente (Claude Desktop / VS Code / ChatGPT)

```json
{"mcpServers": {"ic31": {"command": "python3",
  "args": ["/home/nan/Projects/ic31/mcp/server.py"]}}}
```

## Corpus

`corpus/mcp_corpus.json`: 126 secciones + 42 tablas (29 con caption), 10
capítulos, procedencia por unidad. Fuente: PDF ministerio 2020 (pymupdf),
cotejado contra BOE PDF (30/32) y MITMA (32/32). Orden FOM/273/2016,
BOE-A-2016-2217, vigente desde 04/03/2016.

## Medido (harness 60 preguntas, cliente real)

- **hit@5: 50/54** · **gate: 52/54** · **trampas: 6/6 abstención** · **test: 14/14**
- 4 fallos restantes (T03, T17, T18, S04): ranking léxico sin semántica →
  capa vectorial (RRF) en fase 2.
- Trampas con keyword incidental (drenaje…): pasan cobertura 0,67 → las juzga
  el modelo; el vectorial las corta semánticamente.

## Huecos declarados

- Tabla 2.2 «Tipo de relieve» (caption sin tabla física).
- 3.1-IC 1999 y 1964 no ingeridas (bitemporal avisa del hueco).
- Embeddings: fase 2 (LiteLLM caído al medir).