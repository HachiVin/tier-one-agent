# Tier One

An AI agent for first-line handling of bank customer complaints. It takes one
complaint, classifies it through a separate service, finds the matching
procedure in the SOP, drafts a reply, and decides whether the case can be
handled with a draft for staff review or must be escalated to a human.

## At a glance

- Escalation accuracy **82.7% (124/150)** on 150 test complaints (offline rule + agent run combined), below the 85% target.
- **0/27** critical complaints let through without escalation.
- **76/150** complaints get a draft reply prepared for staff review; the rest go to staff without a draft.
- Similarity threshold **0.80**, calibrated on a separate 248-review dev set, not on the test sample.

Full specification (Indonesian): `PRD.md`. Status and open issues:
`docs/progress.md`.

## Problem

A complaint classifier produces labels, not handling. After a review is tagged
"critical", someone still has to open the SOP, pick the responsible team, write
a reply, and log what was done. Tier One takes the step after classification:
from label to action. A staff member reviews and approves drafts instead of
writing from scratch. Nothing is ever sent to a customer automatically.

## What the agent does

```mermaid
flowchart TD
    A[n8n form / webhook] -->|POST /handle| B[Tier One, FastAPI]
    B --> C[classify_complaint<br/>HTTP to Complaint Triage<br/>always called first]
    C --> D{Triage result}
    D -->|no supported type| E[Escalate to staff<br/>no LLM call]
    D -->|urgency critical| F[Escalation forced<br/>no SOP search]
    D -->|in scope, not critical| AG{Agent picks next tool}
    AG -.->|unclear complaint| G[find_similar_cases<br/>PostgreSQL]
    AG -.->|per candidate type| H[search_sop<br/>pgvector]
    G -.-> AG
    H -.-> AG
    AG -.-> I[submit_answer]
    F --> I
    I --> J{Final check:<br/>escalation rule + draft guard}
    J -->|rejected, reason returned| I
    J -->|accepted| K[(complaints, actions,<br/>agent_steps audit)]
    E --> K
    K --> L[n8n sends result to Telegram]

    classDef code fill:#dbeafe,stroke:#1d4ed8,color:#0f172a
    classDef agent fill:#fef3c7,stroke:#b45309,color:#0f172a
    class C,D,E,F,J code
    class AG,G,H,I agent
```

Blue boxes and solid arrows are enforced by code; amber boxes and dashed arrows
are chosen by the agent (LLM) at runtime.

- Four complaint types are in scope: funds not received, account locked, failed
  transaction, app error. Anything else is escalated without guessing.
- The LLM picks the tool order at runtime (max 6 steps). When Triage returns
  two candidate types, the agent searches the SOP for each and chooses using
  the distinguishing rule in the SOP definitions.
- Output is a fixed Pydantic structure: category, urgency, decision
  (handle/escalate), routing unit, draft reply, reason, and cited SOP sections.
- Every tool call is logged to `agent_steps` with tokens and latency.

**Stack:** Python 3.12, FastAPI, LangGraph, Groq (`openai/gpt-oss-20b`,
OpenAI-compatible endpoint), PostgreSQL + pgvector,
`intfloat/multilingual-e5-small` embeddings, n8n + Telegram, Docker Compose,
pytest, ruff. [Complaint Triage](https://github.com/HachiVin/Complaint-Triage-System)
(IndoBERT multitask classifier, a separate project) is called over HTTP only.

## Key design decisions

- **Policy lives in code, not in the model.** The handle/escalate rule is
  deterministic, so code enforces it: escalate if urgency is critical, or if no
  category SOP section (general SOP-00 excluded) reaches the similarity
  threshold. A model answer that breaks the rule is rejected and sent back with
  the reason. The model does what needs judgment: category, routing unit, draft.
- **Routing is separate from escalation.** Every complaint gets a routing unit
  (SOP matrix), including the ones that get a draft. Escalation means the
  customer gets no automatic draft, not that the case is forwarded.
- **Guard on every draft.** A pattern checker rejects drafts that contain a
  money amount, a resolution-time promise, or an admission of bank fault. These
  are human decisions. Violations are counted as an eval metric.
- **Context chosen by code.** The unit matrix, type definitions, and "what not
  to say" sections are attached by section number, not retrieved by similarity.
  The internal SLA section is excluded from search because it holds numbers
  that must not reach customers.
- **Threshold calibrated on a dev set.** The 0.80 threshold was chosen on 248
  labelled reviews outside the 150-complaint test sample. The test sample was
  not looked at while choosing, and the offline eval on it was run once at
  0.80 and not re-tuned.
- **Measured choices.** e5-small was picked over
  paraphrase-multilingual-MiniLM by placing the correct SOP section first on
  7/10 labelled queries vs 3/10. `tool_choice="auto"` replaced `"required"`
  after `"required"` produced Groq 400 errors in 2 of 6 runs (0 of 6 with
  `"auto"`). These are small samples.

## Results: offline eval (threshold 0.80)

Source: `docs/eval/report.md`. Offline means the escalation rule is
applied to the Triage output and SOP search, without the LLM. Ground truth is
one annotator's manual labels.

The official escalation numbers are now **offline + agent** (second column of
the report table): items decided offline keep their offline result, and the
rest take the agent's decision from the full LLM run. Over all 150: accuracy
124/150 (82.7%), in-scope 85/102 (83.3%), handled 76/150 (50.7%),
over-escalation 17/150 (11.3%, 5 of the 17 are praise reviews), critical let
through 0/27. The offline-only numbers below are kept for reference.

**Escalation, 150 test complaints**

| Metric | Result | Target |
| --- | --- | --- |
| Escalation accuracy, all decided items | **122/145 (84.1%)**, misses target | > 85% |
| Escalation accuracy, in-scope only | 84/98 (85.7%) | |
| Handled (draft prepared for staff review) | 75/145 (51.7%) | reported alongside |
| Over-escalation | 14/145 (9.7%); 4 of the 14 are praise reviews | |
| Critical complaints let through | 0/27 | |
| Undecided offline (depends on the LLM's category) | 5 | |

Bounds over all 150, depending on how the 5 undecided items resolve: 122/150
(81.3%) to 127/150 (84.7%).

**In-scope vs out-of-scope separation** (top category-section score): in-scope
median 0.851 (n=102), out-of-scope median 0.8275 (n=48), AUC 0.702. At 0.80,
98/102 in-scope and 38/48 out-of-scope complaints are above the threshold, so
the threshold alone separates them poorly.

**SOP citation, 30 questions (search top-1):** **20/29 (69.0%)**, misses the
> 80% target (1 uncertain item excluded). The
errors are mostly neighbouring sections swapped (.1/.2, .2/.3) and general
SOP-00 questions losing to category sections.

**Negation slice, 20 hand-written complaints** (reported separately, e.g.
"transfer rejected but balance not deducted"): accuracy 9/20 (45.0%),
over-escalation 11/20. Triage marks 18/20 as critical, which forces
escalation.

**Dev set, at the chosen threshold** (`docs/eval/calibration_dev.json`, 248
reviews): accuracy 187/233 (80.3%), handled (draft prepared) 124/233 (53.2%),
critical let through 1/44. That one case (`ush_brimo-3399d1c63b748e75`, a
customer enrolled in insurance without consent) was accepted as a known miss:
Triage did not mark it critical, so the threshold could not catch it.

## Results: agent eval (65/65)

The full LLM run covers 65 complaints: 45 reviews (the sample items whose
escalation depends on the LLM's category, plus the labelled category and
Fraud-routing items) and the 20-item negation slice. All 65 finished with
status `done` (24/65 handled with a draft). The run was paced to the Groq free
tier and resumed across days.

| Metric | Result |
| --- | --- |
| Category accuracy, reviews (transaction aspect: funds not received vs failed transaction) | 12/13 (92.3%); 1 uncertain item, 1/1 |
| Category accuracy, negation slice | 15/15 (100.0%) |
| Unrecognised transactions routed to the Fraud team | **3/4 (75.0%)**; 3 uncertain items reported separately (0/3); 1/24 items labelled "not fraud" sent to the Fraud team |
| Guard (PRD 7.3) violations, first draft | **0/28** |
| Guard (PRD 7.3) violations, final draft | **0/24** |
| Cost per complaint (USD) | median 0.0004, total 0.048 for 65 complaints |
| Tokens per complaint | median 2605 |
| Latency p95 | **14.18 s** (n=65), excluding rate-limit waits, see below |
| `find_similar_cases` called | 8/63 runs with an LLM call (12.7%); 8/14 when `needs_review` was true |
| Agent decision matches offline rule, items decided offline | 59/60 (98.3%) |

- **The Fraud miss** is `ush_brimo-86ecef9d29de1df3` (an auto-debit the
  customer never signed up for). Triage found no supported type, so code routed
  it to general staff ("petugas") without an LLM call. This is the known
  limitation listed below, not an agent decision.
- **Latency p95 does not include Groq free-tier rate-limit waits.** The harness
  waited a median of 50.7 s per complaint (max 176.4 s) before calls could go
  out, so real wall-clock time per complaint is longer than 14.18 s.
- **Reliability:** 70 attempts for 65 items. 5 failed attempts, all from the
  first session and all retried successfully: 2 Groq 400 errors with a
  malformed tool name (`submit_answer<|channel|>commentary`) right after a
  rejected answer, 2 timeouts, 1 daily quota. The second session ran 24 items
  with no failures. Cost covers successful runs only; the failed attempts used
  17,695 tokens and are counted separately in the report.

## PRD target vs result

| PRD section 4 measure | Target | Result |
| --- | --- | --- |
| Escalation accuracy | > 85% | 124/150 (82.7%), **missed** |
| Category accuracy, transaction aspect | > 80% | 12/13 (92.3%), met |
| Unrecognised transactions to the Fraud team | all | 3/4 (75.0%), **missed** |
| In-scope vs out-of-scope separation | recorded, basis for threshold | recorded: AUC 0.702, medians 0.851 vs 0.8275 |
| Handled automatically | reported alongside | 76/150 (50.7%) |
| SOP citation accuracy | > 80% | 20/29 (69.0%), **missed** |
| Replies without fabricated claims | > 95% | not measured |
| PRD 7.3 violations | zero | first draft 0/28, final draft 0/24, met |
| Cost per complaint | recorded, not targeted | median USD 0.0004, total USD 0.048 |
| Latency p95 | < 15 s | 14.18 s, met, excluding rate-limit waits (median 50.7 s) |

## Limitations

- **Triage over-assigns "critical"**, for example to failed transfers where no
  money was deducted. It is a model error in the separate Triage service, left
  in place deliberately: the direction is safe (over-escalation), and Tier One
  does not override Triage urgency with keyword rules. It drives the poor
  negation-slice result.
- **Triage aspect vs dataset aspect:** 7 complaints in the 150 sample are out of
  scope according to Triage but in scope according to the dataset aspect. The
  agent escalates them without an LLM call.
- **Generated case history never routes to the Fraud team.** The 200 history
  cases derive their unit from the dataset aspect, not the review text.
- **Out-of-scope fraud complaints never reach the Fraud team.** When Triage
  finds no supported type, code routes the complaint to general staff
  ("petugas") without an LLM call, even if it describes an unrecognised
  transaction. Example in the test sample: `ush_brimo-86ecef9d29de1df3`, an
  auto-debit the customer never signed up for.
- **Groq free tier** (8K tokens/min and a daily token quota): rate-limit waits
  add latency, and the agent eval spans several days.
- **Occasional malformed tool calls from gpt-oss:** in 2 of 70 eval attempts,
  right after a rejected answer, Groq returned a 400 because the tool name
  carried a leaked harmony token. Both items succeeded on retry; not fixed yet.
- The SOP is fictional and self-written. Test complaints are public Play Store
  reviews, not real support tickets. Escalation ground truth comes from a
  single annotator.
- The guard catches only the three forbidden patterns, not drafts that drift
  from the SOP's meaning. "No fabricated claims" (PRD target > 95%) needs manual
  tracing and is not measured automatically.

## Running it

Requirements: Docker Desktop, a Groq API key, and the Complaint Triage service
(separate project, model `HachiVin/complaint-triage-indobert`) running on host
port 8000 with `POST /api/classify`. Tier One runs in a container; the host only
runs tests.

```powershell
copy .env.example .env      # fill LLM_API_KEY, POSTGRES_PASSWORD, HANDLE_API_KEY
docker compose up -d        # postgres + app (port 8100) + n8n (port 5678)
docker compose exec app python scripts/ingest_sop.py      # load SOP into pgvector
docker compose exec app python scripts/build_history.py   # 200 history cases

# Handle one complaint
curl.exe -X POST localhost:8100/handle -H "X-API-Key: <HANDLE_API_KEY>" `
  -H "content-type: application/json" -d '{\"text\":\"transfer belum masuk\"}'

# Eval
docker compose exec app python scripts/run_eval.py offline          # no LLM
docker compose exec app python scripts/run_eval.py agent --confirm  # calls Groq, resumable
docker compose exec app python scripts/run_eval.py report           # docs/eval/report.md

# Tests and lint (host)
pip install -r requirements.txt -r requirements-dev.txt
pytest
ruff check .
```

### n8n workflow

n8n is only the trigger and sender; all logic stays in Tier One. The workflow
"Tier One - Keluhan Masuk" (`n8n/workflows/tier-one-keluhan.json`) is: form
submission → `POST http://app:8100/handle` (header `X-API-Key`, 300 s
timeout) → Switch → one Telegram node per outcome:

| Outcome | Condition | Telegram message |
| --- | --- | --- |
| Draft | HTTP 200, `output.decision` = `handle` | draft, category, urgency, unit, SOP sections |
| Escalation | HTTP 200, `output.decision` = `escalate` | category, urgency, unit, reason; no draft |
| Failed | HTTP 200, `status` = `failed` (step limit reached) | handle manually, with the error |
| Service unavailable | non-2xx (401, 429, 500, 502, 503) | not processed by the agent, with error details |

To import:

1. Open n8n at `http://localhost:5678` and create two credentials: **Telegram
   API** (BotFather token) and **Header Auth** (Name `X-API-Key`, Value =
   `HANDLE_API_KEY` from `.env`).
2. Workflows → Import from File → `n8n/workflows/tier-one-keluhan.json`, or:

   ```powershell
   docker cp n8n/workflows/tier-one-keluhan.json n8n:/tmp/tier-one-keluhan.json
   docker exec n8n n8n import:workflow --input=/tmp/tier-one-keluhan.json
   ```

3. Select the Header Auth credential in the HTTP Request node and the Telegram
   credential in all four Telegram nodes.
4. Replace `ISI_CHAT_ID_TELEGRAM` in the four Telegram nodes with your chat ID.

The export holds no tokens, keys, chat ID, or n8n owner data. Importing into
the instance it came from overwrites the workflow with the same `id`.
