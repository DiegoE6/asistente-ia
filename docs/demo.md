# Demo video script (3–4 min)

[Versión en español abajo](#guion-del-video-en-español-34-min)

Every question below was run against the local app on 2026-12-08 (Haiku 5.5, sample plant),
and the "What you should see" column is what came back. Answers vary a little from run to run;
the tools, sources and numbers shown were the same.

## Setup (before recording)

```bash
docker compose up -d db
uv run fastapi dev app/main.py              # API on :8000
cd web && npm run dev                       # UI on :3000
uv run python -m scripts.receptor_webhook   # outbound webhook receiver on :9000 (another terminal)
```

- In Claude Code, register the MCP server once:
  `claude mcp add asistente-ia --scope project -- uv run python -m app.mcp`
- Light or dark theme: pick one and keep it.
- Window size 1440×900. Close every other tab.
- Start each chat scene with **New conversation**, and pick **v1** or **v2** before asking.

**API cost of one full take: about $0.02** (measured: v1 questions $0.0005–0.0023 each, the v2
order $0.005–0.006, the webhook alarm ≤ $0.003). The evals scene shows an existing report; it
doesn't run them.

## Scenes

| # | Time | Screen | Action (exact text) | What you should see | Voice-over |
|---|---|---|---|---|---|
| 1 | 0:00–0:20 | README on GitHub | Scroll from the hero to the results table | Hero screenshot, measured results | "A maintenance copilot: it answers from the equipment manuals and the plant history, and it never acts without a person." |
| 2 | 0:20–0:50 | Chat, **v1** | `What does alarm E-150 on the compressor mean and what should I check first?` | `buscar_manual` with *filtrado por HC-55 por la alarma E-150*. LOTO first. Citations to HC-55 pp. 6–7. Click a citation: the PDF page opens. | "Every claim cites the manual and page. The alarm code alone narrows the search to the right manual." |
| 3 | 0:50–1:10 | Chat, **v1** (new conversation) | `How many corrective work orders did EX-03 have in 2026?` | **26**. Open the SQL block: the query and its result. | "History questions become read-only SQL, checked in three layers. You always see the query." |
| 4 | 1:10–1:50 | Chat, **v2** (new conversation) | `Open a corrective work order for IN-02 because alarm E-120 keeps repeating.` | Route: order + manual + history. HM-250 citations. Amber card *Orden propuesta: espera tu aprobación*. Click **Aprobar** (the UI is in Spanish) → *Orden registrada*; it appears under **Órdenes**. | "The multi-agent graph proposes; the graph stops until a person approves." |
| 5 | 1:50–2:20 | Chat, **v1** (new conversation), then **Riesgo** | `Which machine should I inspect first this week?` | Risk block: EX-04 60 % high, BA-01 46 % high, model `riesgo_v1`, cutoff 30 Nov 2026. Then the `/riesgo` page and **Cómo se midió**. | "A scikit-learn model ranks machines by 14-day failure risk. Simulated sensor data, and the UI says so. It beats simple baselines, but with overlapping intervals." |
| 6 | 2:20–2:50 | Terminal + **Eventos** | `uv run python -m scripts.simular_alarma --esperar` | The terminal shows the signed alarm E-214 on EX-03 → `borrador_creado`. **Eventos** shows the diagnosis and the draft; the receiver terminal prints the outbound webhook. | "Alarms arrive by signed webhook. Code, not the model, creates at most one draft, and noise is grouped." |
| 7 | 2:50–3:10 | **Métricas** | Scroll | Cost per question, latency, cache hit rate, 👍/👎 | "Every Claude call is logged with tokens, cost and a trace id." |
| 8 | 3:10–3:30 | Editor: `evals/reportes/2026-12-08-v1-haiku-fase-13.md` | Show the table, then run `uv run python -m scripts.evals.verificar` | Per-category results; `verificar` passes every threshold. | "55 eval cases gate regressions. They caught a citation drop I introduced in an earlier phase." |
| 9 | 3:30–3:50 | Claude Code | `Using the asistente-ia MCP server, what does the HX-90 manual say about alarm E-214?` | Claude Code calls `buscar_manual` and cites HX-90 p. 8 (check vibration 7.1 mm/s, bearing temperature 95 °C, grease, alignment). | "The same read-only tools over MCP, usable from any MCP client." |
| 10 | 3:50–4:00 | README | Repo map + "Responsible AI" link | — | "Code, evals and the model card are in the repo." |

## Guion del video en español (3–4 min)

Mismas escenas y mismo orden. Las preguntas en español también se probaron el 2026-12-08.

| # | Pantalla | Acción (texto exacto) | Qué debe verse |
|---|---|---|---|
| 1 | README | Bajar del hero a la tabla de resultados | — |
| 2 | Chat **v1** | `¿Qué significa la alarma E-150 del compresor y qué reviso primero?` | *filtrado por HC-55 por la alarma E-150*, LOTO primero, citas del HC-55 |
| 3 | Chat **v1** | `¿Cuántas correctivas tuvo la EX-03 en 2026?` | **26** y el bloque SQL |
| 4 | Chat **v2** | `La IN-02 marca la alarma E-120 una y otra vez: revisa el manual y el historial y abre una orden correctiva.` | Ruta manual + historial + orden, citas del HM-250, tarjeta para aprobar |
| 5 | Chat **v1** y `/riesgo` | `¿Qué equipo conviene revisar primero esta semana?` | Bloque de riesgo (EX-04 60 % alto) y la página `/riesgo` |
| 6 | Terminal y **Eventos** | `uv run python -m scripts.simular_alarma --esperar` | `borrador_creado` y el diagnóstico en Eventos |
| 7 | **Métricas** | Bajar por la página | Costo, latencia, caché, votos |
| 8 | Reporte de evals | `uv run python -m scripts.evals.verificar` | Todos los umbrales pasan |
| 9 | Claude Code | `Con el servidor MCP asistente-ia, ¿qué dice el manual del HX-90 sobre la alarma E-214?` | Cita HX-90 p. 8 |

Nota: en v2, una pregunta que solo pide la orden (`Abre una orden correctiva para la IN-02 por
la alarma E-120 que se repite.`) va solo a la intención "orden" y propone la orden sin consultar
el manual ni el historial. Por eso la escena 4 pide las tres cosas.

## After recording

- Upload the video (YouTube unlisted or Loom).
- Replace `VIDEO_URL` in `README.md` and `README.es.md`.
