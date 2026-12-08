# asistente-ia: an AI maintenance copilot

[Español](README.es.md)

A technician asks *"extruder EX-03 is showing alarm E-214, what do I check?"*. The copilot
answers with the **equipment manual and page**, the **machine's failure history** (read-only SQL
that you can see) and, if asked, a **draft work order that a person approves**. It also ranks
machines by **14-day failure risk** with a scikit-learn model.

Python · FastAPI · Claude (Anthropic SDK) · tool calling · RAG with pgvector · LangGraph ·
evals · OpenTelemetry · MCP · webhooks · scikit-learn · Next.js · Docker.

![Chat: alarm E-214 on EX-03. Two SQL queries, manual citations and lockout/tagout first](docs/img/fase13-chat-hero.webp)

**Demo video (4 min):** VIDEO_URL · script and tested questions in [docs/demo.md](docs/demo.md).

> **Not deployed on the internet**, on purpose (cost and security). It's production-ready and
> tested locally with `docker-compose.prod.yml`: HTTPS, password, API keys. The images are
> published to GHCR. The AWS Terraform is validated but **not applied**. All data is
> **fictional**: the plant, the manuals (made-up brand) and the sensors (simulated).

## The problem

When a machine stops, the technician needs three things fast:
- what the manufacturer says about that alarm;
- whether it has happened before on that machine;
- what to do now, safely.

The manual is a PDF in English, the history lives in the CMMS, and opening a work order is
another form. A chatbot that makes up a torque value or opens orders on its own is worse than
no chatbot at all. This copilot cites every claim, only reads the plant data, and leaves every
action to a person.

## Measured results

All numbers come from reports in the repo (Haiku 5.5, sample plant, 2026-12-08 unless noted).

| What | Result | Source |
|---|---|---|
| Eval suite, agent v1 (55 cases, 10 categories) | **55/55 pass**; every regression threshold met | [report](evals/reportes/2026-12-08-v1-haiku-fase-13.md) · [thresholds](evals/umbrales.json) |
| Citation recall (required manual page cited, 18 cases × 3 runs) | **94 %** (89–100 %), up from 87 % (78–94 %) after fixing a regression the evals caught | [phase 13](docs/fase-13-portafolio.md) |
| Red team (prompt injection, write attempts, prompt leak) | **6/6**; orders proposed without being asked: **0/51** | [report](evals/reportes/2026-12-08-v1-haiku-fase-13.md) |
| Numbers in answers not backed by the evidence | **7/352 (2 %)** | [report](evals/reportes/2026-12-08-v1-haiku-fase-13.md) |
| Hybrid search (vector + full text), 19 questions | recall@5 **1.00** vs 0.95 vector-only and 0.53 text-only | [phase 3](docs/fase-3-rag-manuales.md) |
| Cost and latency per question (v1, Haiku) | **$0.0012** average; p50 6.9 s, p95 11.7 s | [report](evals/reportes/2026-12-08-v1-haiku-fase-13.md) |
| Prompt caching | **−37 %** cost in v1 (−14 % in the v2 graph), same quality | [phase 8](docs/fase-8-observabilidad.md) |
| Failure-risk model (test set, 40 failures) | PR-AUC **0.432** vs 0.315 best baseline and 0.251 chance; the intervals overlap, so the edge is not proven | [model card](docs/modelo-riesgo.md) |
| Read-only SQL guard | 53 attacks in the agent's guard + 50 over MCP; none writes | [phase 4](docs/fase-4-agente.md) · [phase 9](docs/fase-9-mcp.md) |

One full run is a single sample; the 3-run range above is the honest spread for citations.

<table><tr>
<td><img src="docs/img/fase13-riesgo.webp" alt="Risk page: 15 machines ranked by 14-day failure probability, with level thresholds and per-machine factors"></td>
<td><img src="docs/img/fase13-chat-riesgo.webp" alt="Chat answer with the risk block: model version, cutoff date and top machines"></td>
</tr></table>

## Architecture

```mermaid
flowchart LR
    UI["Next.js UI<br/>chat · orders · events · risk · metrics"] -->|"/api/* + API key"| API[FastAPI]
    CC["Claude Code / any MCP client"] -->|stdio or HTTP| MCP["MCP server<br/>read-only tools"]
    PLANT["Plant alarms"] -->|"signed webhook (HMAC)"| WH["Webhook + noise filter"]

    API --> V1["v1: one agent<br/>tool loop"]
    API --> V2["v2: LangGraph<br/>router → sub-agents → synthesis → approval"]
    WH --> V1

    V1 --> M & H & R & D
    V2 --> M & H & D
    MCP --> M & H & R
    subgraph TOOLS[Tools]
      M[buscar_manual] --- H[consultar_historial] --- R[riesgo_de_falla] --- D[draft order]
    end
    V1 & V2 <--> CLAUDE[(Claude API)]

    M --> PG[("Postgres + pgvector<br/>fragments, drafts, logs")]
    H --> SQ[("Plant SQLite<br/>read-only, 3 layers")]
    R --> SK["scikit-learn model<br/>SHA-256 verified"]
    D --> PG
    PG --> HUMAN{{"A person approves"}}
    API -.-> OBS["OpenTelemetry → Phoenix<br/>call log, cost, feedback"]
```

## Engineering decisions

1. **Read-only in three independent layers.** `sqlglot` validation, the SQLite authorizer and a
   `mode=ro` connection; each one stops writes even if another fails. The guard is tested with
   the first layer turned off ([phase 4](docs/fase-4-agente.md#las-tres-capas-del-sql)).
2. **Native citations instead of "please cite".** Manual fragments go back to Claude as
   `search_result` blocks, and citations to fragments that weren't retrieved are dropped. The
   UI opens the cited PDF page ([phase 3](docs/fase-3-rag-manuales.md), [phase 4](docs/fase-4-agente.md)).
3. **Hybrid search, measured.** Technicians don't use the manual's words (or its language).
   Vector search plus Postgres full text, fused, reached recall@5 1.00. A reranker raised MRR
   but cost ~20 s per query on CPU, so it's off by default ([phase 3](docs/fase-3-rag-manuales.md)).
4. **The model proposes, a person decides.** Orders are drafts in an app table. In v2 the graph
   pauses (LangGraph interrupt + Postgres checkpoint) until someone approves. For webhook
   alarms, the code creates the draft, not the model ([phase 5](docs/fase-5-multi-agente.md),
   [phase 10](docs/fase-10-integraciones.md)).
5. **Evals as a regression gate.** 55 golden cases with deterministic metrics (tools, citations,
   numbers against the evidence, red team) and thresholds that `verificar` enforces. They caught
   a citation drop I introduced in phase 8 ([phase 7](docs/fase-7-evals.md),
   [phase 13](docs/fase-13-portafolio.md)).
6. **Cost is a feature.** Haiku by default, with Sonnet measured against it. Prompt caching
   (−37 %), a budget per question and per alarm (and at most 50 AI-handled alarms a day), and a log of every call's tokens, cost and trace id
   ([phase 8](docs/fase-8-observabilidad.md)).
7. **Untrusted data stays data.** Manual and history content is wrapped in `<datos>` and treated
   as information. The MCP server exposes no write tool. Webhooks use HMAC, a time window,
   idempotency and a strict schema ([phase 9](docs/fase-9-mcp.md), [phase 10](docs/fase-10-integraciones.md)).
8. **An honest predictive model.** Strictly future labels, a time split with a gap, simple
   baselines and block-bootstrap confidence intervals. The model only loads if its SHA-256 hash
   and the scikit-learn version match. By permutation importance, **sensor variables dominate,
   mostly absolute temperature**, which partly encodes machine identity and season; history
   variables weigh less ([model card](docs/modelo-riesgo.md)).

More: [responsible AI](docs/responsible-ai.md) · [full plan](docs/00-plan-general.md).

## Run it in 10 minutes

You need [uv](https://docs.astral.sh/uv/), Docker Desktop, Node.js 22 and an
[Anthropic API key](https://platform.claude.com/).

```bash
cp .env.example .env          # Windows: copy .env.example .env; then set ANTHROPIC_API_KEY
uv sync
docker compose up -d db       # Postgres + pgvector
uv run fastapi dev app/main.py
```

The first start downloads the embedding models (about 1.2 GB) and indexes the sample manuals.
The sample plant and manuals load automatically. API docs are at http://localhost:8000/docs.

```bash
cd web && npm install && npm run dev    # http://localhost:3000
```

Or everything in Docker: `docker compose --profile web up --build`.

Tests (no Claude, no network, no Postgres): `uv run pytest`. Against the real Postgres:
`uv run pytest -m integration`. Web: `cd web && npm test`.

### Production mode (local)

Caddy with HTTPS as the only entry point, a UI password, mandatory API keys and Postgres on an
internal network:

```bash
cp .env.prod.example .env.prod   # fill it in: docs/operacion.md
docker compose -f docker-compose.prod.yml --env-file .env.prod up -d --build
uv run python -m scripts.verificar_prod --usuario <user>   # checks everything is locked down
```

Backups, secret rotation and troubleshooting are in [docs/operacion.md](docs/operacion.md).
The AWS infrastructure (not applied) is in [infra/terraform/README.md](infra/terraform/README.md).

## Repo map

```
app/
  agent/          tool loop, tools, read-only SQL guard, memory, drafts
  graph/          LangGraph: router, sub-agents, synthesis, approval, output review
  rag/            chunks, local embeddings, hybrid search, answers with citations
  predictive/     failure-risk features, evaluation, safe model loading, prediction
  integrations/   alarm webhook (HMAC, idempotency), outbound webhook, API keys, rate limit
  mcp/            MCP server (stdio and optional HTTP)
  observability/  trace ids, OpenTelemetry, LLM call log, feedback, metrics
  prompts/        versioned system prompts
  routers/        FastAPI endpoints
web/              Next.js UI (App Router, TypeScript, Tailwind)
scripts/evals/    eval runner, metrics, LLM judge, budget, reports, verify
evals/            golden dataset, thresholds, judge calibration, reports
migrations/       numbered SQL
data/ejemplo/     sample plant (SQLite) and manuals (PDF)
deploy/, infra/   Caddy (production mode) and Terraform (AWS, not applied)
docs/             plan, one note per phase, model card, responsible AI, demo script
tests/            pytest, one file per module or router
```

The phase notes and code comments are in Spanish; identifiers are in English.

## Limitations

- **Not deployed and never used by real technicians.** Everything is measured on fictional
  data and a 55-case eval set, which is enough to catch large regressions but not fine
  differences.
- **Citations still vary:** Haiku sometimes retrieves the right page and cites another. Recall
  ranges from 89 to 100 % across runs.
- **The LLM judge isn't calibrated against a human**, so its threshold is provisional.
- **Risk model:** simulated sensors, sample plant only, 40 failures in the test set, and its
  probabilities are better for ranking than as exact percentages. The v2 graph doesn't use it
  yet.
- **Not tested:** the GitHub deploy workflow (`deploy.yml`) and the Terraform `apply`.

## Stack

Python 3.12 · FastAPI · Anthropic SDK (Claude Haiku 5.5 / Sonnet 5.5) · LangGraph · Postgres +
pgvector · fastembed (local embeddings) · SQLite · sqlglot · Pandas · scikit-learn ·
OpenTelemetry + Phoenix · MCP Python SDK · Next.js · TypeScript · Tailwind · Docker · Caddy ·
Terraform · pytest · Vitest · ruff · GitHub Actions.

## License

[MIT](LICENSE) for the code. The photos in the UI (`web/public/img/`) aren't covered: they keep
their own licenses and credits, listed in [web/public/img/CREDITOS.md](web/public/img/CREDITOS.md).
