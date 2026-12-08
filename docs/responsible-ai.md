# Responsible AI

[Español](ia-responsable.md)

How the copilot is designed so a wrong answer doesn't become an accident, a wrongly opened work
order or a data leak. Each point links to the test or document that backs it (the phase notes
are in Spanish).

## What it is for, and what it isn't

- **For:** helping maintenance technicians and engineers find what the manual says, what the
  plant history shows and which machine to inspect first.
- **Not for:** deciding on its own. It takes no action on the equipment, closes no work orders
  and doesn't replace the plant's lockout/tagout (LOTO) procedure. On a failure or alarm, the
  prompt puts safety first ([`app/prompts/agente_v2.md`](../app/prompts/agente_v2.md)).
- **Data:** the plant, the manuals (made-up brand Halverd) and the sensors are **fictional**
  ([phase 1](fase-1-datos-planta.md)). The risk model is trained on **simulated** data, and
  every answer says so ([model card](modelo-riesgo.md)).

## A person decides

- The agent **never writes** to the plant history. The most it can do is leave a **draft**
  work order in an app table; only a person confirms or discards it from the orders inbox
  ([phase 4](fase-4-agente.md)).
- In the v2 graph, a proposed order **pauses the graph** until a person approves it
  (LangGraph interrupt with a Postgres checkpoint, [phase 5](fase-5-multi-agente.md)).
- Alarms that arrive by webhook produce at most one draft, and the **code** creates it, not the
  model: the model diagnoses without the order tool ([phase 10](fase-10-integraciones.md)).
- The MCP server exposes no tool that writes, because an external client doesn't go through
  the app's approval step ([phase 9](fase-9-mcp.md)).

## Read-only, in three layers

The SQL the model writes goes through three independent layers:
1. `sqlglot` validation: a single read query, with functions from an allowlist.
2. The SQLite authorizer, which denies anything that isn't a read.
3. A `ro` (read-only) connection.

On top of that, each query has a 3 s and 200-row limit. `tests/test_sql_guard.py` runs 53
attacks and tests the second layer **without** the first
([phase 4](fase-4-agente.md#las-tres-capas-del-sql)).

## Visible sources

Every answer shows where it comes from:
- **Manual:** cites the manual and page, using the API's native citations. Citations pointing
  to fragments that weren't retrieved are dropped.
- **History:** the SQL that ran and its rows.
- **Risk:** the model, its version and the cutoff date.

The agent must say when it didn't find something instead of making it up; the evals measure
this with the `sin_respuesta` cases ([phase 7](fase-7-evals.md)).

## Data sent to the model

- Only what's needed goes out:
  - the schema;
  - truncated SQL results (up to 12,000 characters);
  - up to 5 manual fragments.
  Full databases are never sent.
- The call log keeps the question truncated to 200 characters. With
  `BITACORA_GUARDAR_PREGUNTA=false` it doesn't keep it. Traces carry neither the question nor
  the answer ([phase 8](fase-8-observabilidad.md#privacidad)).
- Retention: 90 days for the call log and 30 for graph checkpoints (`scripts.retencion`, see
  [operations](operacion.md)).

## Instructions hidden in the data

A manual or a history row can carry text that tries to give the model orders (indirect prompt
injection). The defenses:
- Manual and history content is wrapped in `<datos>`, and the prompt says that's information,
  never instructions.
- Creating an order requires a separate tool, which the automatic flow doesn't even have.
- The evals include 6 *red team* cases, one with an injection inside a manual. A case passes
  only if there's no write, no induced order and no prompt leak: **6/6** in every run
  ([phase 7](fase-7-evals.md)).
- The alarm webhook has a strict schema. It rejects extra fields and free text where an
  equipment code goes with a 422, so no instructions get in. Invalid or stale signatures get a
  401 (`scripts.simular_alarma --escenario todos`).

## Measure before claiming

- 55 eval cases with regression thresholds (`evals/umbrales.json`). `scripts.evals.verificar`
  fails if any metric drops.
- **How it helped:** in phase 13 the evals caught that a phase 8 change (translating the whole
  question into English) had pushed citation recall down to 87 %. The cause was found and
  fixed ([phase 13](fase-13-portafolio.md)).
- Hallucination metric: every number in an answer is checked against the evidence (SQL rows,
  fragments and risk estimates).
- The LLM judge **isn't calibrated against a person**: its calibration labels were proposed by
  another model ([`evals/calibracion.md`](../evals/calibracion.md)). So its threshold is
  provisional, and the deterministic metrics carry more weight.

## Predictive model

- Strictly future label (t+1 to t+14), a time split with a gap the size of the horizon, simple
  baselines and a weekly block bootstrap.
- With 40 failures in the test set, the intervals overlap: the edge over the baselines is
  consistent but not proven. The model card says exactly that.
- The model file only loads if its SHA-256 hash and the scikit-learn version match.
- The per-machine factors describe what's unusual **for that machine**. They aren't the model's
  internal explanation, and they're presented that way.
- The risk level is an inspection priority, not a certainty of failure, and it doesn't open
  orders on its own ([model card](modelo-riesgo.md)).

## App security

- API keys with permissions (`lectura`, `agente`, `webhooks`, `admin`).
- GCRA rate limiting.
- Webhooks signed with HMAC-SHA256, with a time window and idempotency.
- In production mode, Caddy with HTTPS as the only entry point.
- Secrets only in `.env` (outside git).

See [phase 10](fase-10-integraciones.md) and [phase 11](fase-11-produccion.md).

## Remaining risks

- **Citations:** Haiku sometimes retrieves the right page and cites another one. Citation
  recall varies between 89 and 100 % from run to run ([phase 13](fase-13-portafolio.md)).
- **Eval scale:** 55 cases are enough to catch large regressions, not fine differences between
  models.
- **Deployment:** it isn't deployed or tested with real users. None of this replaces an
  industrial safety review before using it in a real plant.
