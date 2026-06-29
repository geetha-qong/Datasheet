# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Read order at the start of every session (do NOT skip)

1. **`SESSION_STATE.md`** — what the previous session did, where it stopped, next concrete step, what's blocked, gotchas the previous session learned. Short on purpose; the journal lives in FEATURES.md.
2. **`FEATURES.md`** — append-only history of every meaningful decision, model swap, threshold change, architecture choice. Read the most recent 5–10 entries.
3. **This file (`CLAUDE.md`)** — repo conventions, branch policy, environment, security rules.
4. **The user's current message** — what they want done now.

## Must do during every session

- When implementing a feature, behavior change, model swap, or architecture decision: **append one entry to `FEATURES.md`**. Never edit past entries — mark superseded with `SUPERSEDED BY #NN`. Recording the *reasoning* matters more than the choice. Format inside FEATURES.md.
- For long discussions, link out to `docs/decisions/NN-title.md` from the FEATURES.md entry.

## Must do at the end of every session

- **Overwrite `SESSION_STATE.md` in full** with: what happened this session, where you stopped (file paths, commit hashes), next concrete step, what's blocked, what the next session should know (gotchas, lessons). Don't accumulate — overwrite. The journal accumulates in FEATURES.md, not here.

## Project Goal

Extract a **Valve List** from scanned P&ID drawings (PDFs) and output a structured CSV today.
Evolving into a **human-in-the-loop digital twin platform** (multi-page graph + new deliverables: valve list, instrument index, datasheets, BOM, loop trace, equipment list) over the next 6-9 months. See FEATURES.md #01 and the plan at `/Users/maahedev/.claude/plans/async-soaring-puppy.md` for the full trajectory.

Headline metric long-term: graph isomorphism (`networkx.is_isomorphic`) — measures topological correctness of the extracted graph vs human ground truth. Short-term (existing product): ≥90% recall on valve identification.

**Current status:** Production webapp live at https://dev.qongsystems.com. v1-11 YOLO ONNX (23 classes, mAP50 0.805) deployed 2026-06-15 — FEATURES #42. Spec A complete; `canonical_entities` DB index + `/admin/entities` live. Graph-extraction v0 shipped (directed edges + failure overlay). **Per-instrument-type datasheets live (all 11 types, FEATURES #59/#60)** — `webapp/deliverables/ids_schema.py` is the single source of truth for the datasheet API + XLSX export; vendor-portal DB build reference at `docs/instrument-fields-manifest.md`. **Self-learning loop Phase 1 shipped (FEATURES #61–#63):** correction-rate surface at `/admin/learning`, training-set builder (`python -m webapp.scripts.build_training_set`), and "label in Studio → train on GPU" wired end-to-end. All 56 jobs now have YOLO detection overlays (legacy backfill #63, `webapp/scripts/backfill_gpu_detections.py`).
**Graph fixed end-to-end 2026-06-24 (FEATURES #65/#66):** #65 (deployed) — re-process now clears+re-infers stale old-model `gpu_detections` (`_detections_are_stale`) and the OpenCV tracer downscales >`max_trace_dim`=4000 (OOM fix). #66 (PR #6 → `dev`) — chunked structured-output LLM edge fallback (one call per 3×3 tile) + `dedupe_nodes_by_entity`. Job 43: 7→128 nodes, 4→155 edges, 92% connected.
**Hardening + tooling shipped 2026-06-27 (FEATURES #121–#124, all live on dev):** #121 — `web` runs **multiple uvicorn workers** (dev `UVICORN_WORKERS=3`) with a Redis `SET NX` **startup leader-lock** (`webapp/startup.py`) so import-time side-effects (watchdog/LS-reconcile) run once; migrations stay per-worker. #122 — **`detections-tagged` OCR is now a background RQ job** on the cpu-worker; the GET returns `ocr_status` `ready`/`empty`/`pending` instantly and the SPA polls. #123 — **graph-only backfill** `python -m webapp.scripts.backfill_graph --job-id N` (rebuilds the graph via the #66 pipeline, no deliverable re-run, no re-inference; refuses stale detections). Job 38: 202/11→91/20 — dedup fixed but still sparse → needs cross-tile stitching. #124 — **vendor-match dropdown** now goes through a server-side proxy `POST /api/v1/vendor-match` (key stays in env, never in the browser).
**Next we work on (in order):** (1) **cross-tile pipe stitching + a frozen, hand-corrected ground-truth graph anchor** so topology is *measured* (use the new scoring harness `webapp/graph/scoring.py` / `python -m webapp.scripts.score_graph --job-id N`, GT at `tests/graph_ground_truth/`); job 38's sparse 20 edges is the motivating case. (2) Self-learning loop **Phase 2 — gated retrain** (design: `docs/superpowers/specs/2026-06-17-self-learning-loop-design.md`): AWS-burst retrain on the built dataset → eval candidate vs prod on a FROZEN holdout (recall ≥90% + graph isomorphism) → promote only if not worse, with rollback. **NEVER auto-promote without the eval gate.** See `SESSION_STATE.md` for the live handoff. All work on `dev`/`main` (the old `dt/*` track is retired — see below).

## Detail Index (read on demand)

- [`docs/claude/pipeline.md`](docs/claude/pipeline.md) — P&ID format, CSV schema, architecture, key files, corrections, ground truth, instruments, datasheets, non-standard tags, offline detector recall
- [`docs/claude/webapp.md`](docs/claude/webapp.md) — Webapp & SaaS features, DB schema, admin/password reset, modules, testing
- [`docs/claude/deployment.md`](docs/claude/deployment.md) — GCP VM, docker services, server security, multi-cloud migration
- [`docs/claude/training_and_gpu.md`](docs/claude/training_and_gpu.md) — Annotation, training lessons, offline detector, Label Studio sync, GPU worker (Tailscale/Windows/CUDA/EasyOCR)
- [`docs/claude/deliverables.md`](docs/claude/deliverables.md) — Deliverables subsystem (Valve List / Instrument Index / Equipment List / Datasheet generators + per-customer templates)

## Branches

**Current production-track layout (clean baseline established 2026-06-03 at `0f4f3c4`):**

- `dev` — active development; auto-deploys to `dev.qongsystems.com` on every push via `.github/workflows/deploy-dev.yml`.
- `qa` — QA release candidate; deploys to `qa.qongsystems.com` via **manual** `workflow_dispatch` on `.github/workflows/deploy-qa.yml`. **Workflow default ref is `dev`, not `qa`** — to deploy the `qa` branch, pass `ref: qa` on dispatch (or change `default: 'dev'` in the workflow file). Branched from `dev` 2026-06-03.
- `main` — reserved for future production at `app.qongsystems.com`. No `deploy-main.yml` exists yet (task D in `SESSION_STATE.md`). Do not push until prod infra is provisioned.

**Feature-branch policy:** branch off `dev`, merge back via PR with **2 approvals** (team convention — rulesets are NOT enforced because the repo is private on the Free plan; don't click Merge until 2 teammates approve). `dev` is the review gate; `dev → qa → main` are fast-forward promotions. **No direct pushes to `dev`/`qa`/`main`.** Full workflow + repo safeguards in **`CONTRIBUTING.md`**. Stale branches `feature/digital-twin`, `feature/observability-job-runs`, `feature/instrument-index-improvements` were deleted locally on 2026-06-03; their `origin/*` refs are retained on GitHub for now but are reference-only — do **not** branch from them. `feature/multi-cloud-saas` was superseded by `dev` (all phases A1-A3, B1-B5 merged in).

## Experimental track (`dt/*` branches) — RETIRED 2026-06-17

**There are no `dt/*` branches anymore. All work happens on `main`/`dev`** via the
normal feature-branch policy (branch off `dev`, PR back). Ignore any older
reference to `dt/main` / `dt/<topic>` / "merge at handover" / `[DT]` FEATURES
prefixes — that parallel-track model is no longer used.

- The graph-extraction / digital-twin code that was prototyped in
  `experiments/digital_twin/` is folded into the normal codebase; new graph work
  lands on `dev` (then `main`) like any other feature, with a standard FEATURES.md
  entry (no `[DT]` prefix).
- SESSION_STATE.md no longer needs a "team / experimental" track label.

## Docker-First Rule

**NEVER install any service or tool directly on the local Mac.** All services (nginx, databases, annotation tools, etc.) must be added as Docker containers in `docker-compose.yml`. This ensures the compose file can be pushed to production as-is.

## Quick Start (local dev)

```bash
docker compose up -d                                           # start all services
docker compose logs -f web                                     # tail webapp logs
docker compose exec web python3 -m pytest tests/unit/ -v      # run unit tests
```

- Webapp: http://localhost:8000
- Label Studio (direct): http://localhost:9001
- Label Studio (via nginx): http://localhost:9000/ls/

## VM access (production troubleshooting)

- SSH via IAP (plain port 22 is firewalled): `gcloud compute ssh qong-dev-server --zone=asia-southeast1-c --tunnel-through-iap --command="..."` — works because gcloud is authed as `theqongglobal@gmail.com`. Same `--tunnel-through-iap` flag on `gcloud compute scp`.
- **GCP VMs (dev/intake) stopped 2026-06-02** post-AWS-cutover (FEATURES #21). To restart for rollback: `gcloud compute instances start qong-dev-server --zone=asia-southeast1-c` (new ephemeral IP) + flip Cloudflare A-record. Disks + daily snapshots + GCS retained until Phase 4 (7-day soak).
- **Don't use `gcloud compute scp --tunnel-through-iap` for files > ~50 MB** — IAP throttles to ~0.3 MB/s and stalls. Route via GCS instead (`gcloud storage cp` from VM hits ~128 MB/s), then pull GCS → local at ~16 MB/s.
- **EC2 access is SSM Session Manager only** (no public 22, no key pair). `aws ssm start-session --target i-xxx --region ap-south-1 --profile tnbqong`, or `aws ssm send-command` for non-interactive scripts. Both EC2s share IAM `may26-ec2-ssm-role`.
- **EC2 deploy-key remote URL must use the `qong-product` SSH alias**, not bare `git@github.com:`. If `git pull` fails silently with "Permission denied (publickey)" on a freshly-provisioned EC2: `git remote set-url origin git@qong-product:Qong-Systems/qong_product.git`. One-time fix per VM.
- **SSM RunCommand runs as root** but `/opt/qong` is ubuntu-owned, so `git` aborts ("dubious ownership"). Fix once: `sudo git config --system --add safe.directory /opt/qong`.
- **`aws ssm get-command-invocation` truncates stdout at ~24 KB.** For long bootstraps (docker build + restore + start), split into multiple commands, or run separate state-probe queries after the fact.
- **EC2 can't reach its own public IP** (no hairpin NAT). Inside-VM smoke checks use 127.0.0.1 with `-H "Host: dev.qongsystems.com"`.
- Query production DB from VM: `psql -U postgres` fails (role doesn't exist). Use the ORM via the web container: `sudo docker compose exec -T web python3 -c "from webapp.database import SessionLocal; from webapp.models import Job; s=SessionLocal(); print(s.get(Job, 41).output_csv_path)"`. Avoid f-strings inside `-c` (quoting hell — use `print(label, value)` with `,` separator).
- **To measure an endpoint's true server time from inside the EC2, hit uvicorn directly, NOT nginx.** Curling `https://127.0.0.1` (even with the right `Host:` header) returns **403 in ~5ms** — nginx's Cloudflare-IP allowlist rejects non-CF source IPs before the app sees it. Instead `sudo docker exec qong-web-1 curl -s http://127.0.0.1:8000/...` (auth via a `POST /login` form to get the cookie). This separates real server time (job-detail endpoints are 6–25 ms) from network/TLS (~340 ms handshake + region RTT) — useful when a user reports "slow" and you need to prove where the time goes.
- Job artifact paths: jobs ≥ 40 use org-scoped `/app/job_outputs/{org_id}/{job_id}/`; jobs ≤ 39 use flat `/app/job_outputs/{job_id}/`. Always read the exact path from `Job.output_csv_path` / `output_annotated_pdf_path` in the DB rather than guessing.
- **Deploy `Created`-container 502:** if after a deploy `/` returns 502 but `/healthz` (served by nginx) returns 200, the web/cpu-worker containers are stuck in **`Created`** (hash-prefixed names like `7e47…_qong-web-1`) — a name-collision on `up -d`. Recover: `sudo docker compose -f docker-compose.yml -f docker-compose.override.dev.yml --env-file .env.dev -p qong up -d --force-recreate --remove-orphans web cpu-worker`.
- **Don't push to `dev` while a cpu-worker job is processing** — the deploy recreates the cpu-worker container and kills the running job (it then fails with `"No heartbeat for >90s"`). Wait for the job to reach a terminal state first.
- **Every push to `dev` triggers a full deploy** (`deploy-dev.yml` fires on *every* push), including docs-only `CLAUDE.md`/`FEATURES.md`/`SESSION_STATE.md` pushes — they still rebuild the image + recreate containers → a brief `/` 502 during the swap. Batch commits into one push when you can; don't push docs separately while still verifying a previous deploy.
- **`web` runs multiple uvicorn workers (FEATURES #121).** Count = `UVICORN_WORKERS` env (default 1; dev=3 via `docker-compose.override.dev.yml`). The Dockerfile CMD is shell-form `exec uvicorn … --workers ${UVICORN_WORKERS:-1}`. Import-time startup side-effects (watchdog, LS reconcile, stale-reset) are gated by a Redis `SET NX` leader-lock in `webapp/startup.py` so they run in exactly ONE worker; `run_migrations()` deliberately stays per-worker (race-safe, must finish before that worker serves). Consequence: **never put a blocking synchronous call in an `async def` endpoint** — it freezes that worker's event loop (this is what caused the 50s page loads; `detections-tagged` was the offender, FEATURES #120/#122). Make such handlers plain `def` (→ threadpool) or move the work to the cpu-worker.
- **`.env.dev` is a STATIC file at `/opt/qong/.env.dev` on the dev EC2** — the deploy (`deploy-dev.yml`) does NOT regenerate it from SSM; it just runs `docker compose --env-file .env.dev`. To add/change a dev env var: edit that file (ubuntu-owned; SSM RunCommand is root, edit in place to keep ownership) AND, by convention, store the canonical value in SSM `/may26aws/qong-dev/*`. The next `up -d` (deploy or manual) picks it up. Compose passes the var through only if it's listed in the service `environment:` block.
- **Watch a deploy by polling the SPA bundle hash on `/`** (`curl -s https://dev.qongsystems.com/ | grep -oE 'index-[A-Za-z0-9_-]+\.js'`) until it changes — `gh run list` 404s for Qong-Systems (gh is authed as tarunhere/Winn-Projects only). The web build runs on the EC2, so a brief `/` 502 mid-swap is normal.
- **Backend-only deploys don't change the SPA bundle hash** — verify via the running container's `.Created` time + a code marker (`sudo docker exec qong-web-1 grep -c <new-symbol> /app/webapp/...`). Also: `deploy-dev.yml`'s GH-Action waits only 10 min, **shorter than the model-bake + docker build**, so the Action can report failure while the build is still running fine. Confirm via the container, and finish with a manual detached build (replicate the workflow's SSM commands) if the auto one stalled.
- **Run ad-hoc Python in the running container via SSM:** `docker cp /tmp/x.py qong-web-1:/tmp/ && sudo docker exec -e PYTHONPATH=/app -w /app qong-web-1 python3 /tmp/x.py`. Use plain `docker exec` (not `compose exec`) from SSM; `PYTHONPATH=/app` + `-w /app` are required or `from webapp import …` fails (a script file puts *its own* dir on `sys.path`, not cwd — unlike `python3 -c`).
- **Long-running work over SSM (graph build, multi-job heal, deploy build) MUST run detached** — `sudo docker exec -d ... bash -c "python3 /tmp/x.py > /tmp/x.log 2>&1"` (or `setsid ... &` on the host), then poll the log via separate cheap reads. A synchronous SSM RunCommand serializes (one at a time), caps stdout at ~24 KB, and times out at ~10 min, so it kills/abandons anything slower.
- **A detached script's stdout (`> /tmp/x.log`) is BLOCK-BUFFERED** — it flushes only at process exit, so the log looks empty mid-run (stderr is unbuffered, so warnings still show). For live progress, poll DB/job state (e.g. `graph_edges` count, `Job.status`), not the stdout log.
- **Dev compose project is `-p qong`** → containers are `qong-web-1` / `qong-cpu-worker-1`. (`qong_product-dev-*` is a LOCAL-dev name only — don't use it on the EC2.)
- **Slim containers lack `ps`/`pgrep`** — inspect processes with `docker top <container>` from the host (e.g. `docker top qong-web-1 | grep -c uvicorn` to confirm worker count).

## AWS inventory (as of 2026-06-02 — see FEATURES #21)

- **Account:** 449901518037 (`tnbqong` profile). All resources in `ap-south-1`.
- **QA:** EC2 `i-04be6af1fb7929a0c`, data EBS `vol-06bdf1fab12bd2971`. URL https://qa.qongsystems.com. **STOPPED 2026-06-02** to save ~$30/mo. No EIP — restart auto-assigns a fresh public IP, so the CF A-record needs updating on restart (~5 min). Restart: `aws ec2 start-instances --instance-ids i-04be6af1fb7929a0c --region ap-south-1 --profile tnbqong`. If QA will cycle frequently, allocate an EIP first (~$3.65/mo idle, stable IP).
- **Dev:** EC2 `i-0e7b89bd91b67a291` at EIP `13.204.52.248`, data EBS `vol-00152abd9fa8f1bf8` at `/mnt/qong-data`. URL https://dev.qongsystems.com. EIP is free while attached.
- **SSM secrets:** `/may26aws/qong-qa/*` (7 params), `/may26aws/qong-dev/*` (7 params + `vendor-match-url` / `vendor-match-key`, added 2026-06-27 — FEATURES #124), `/may26aws/hermes-agent/openrouter/key` (sibling workload). Always ap-south-1, never us-east-1.
- **S3:** `qong-pid-archive-2026-06-02` (~1 GB, AES256, versioned) — pre-migration PID backup. Bucket policy grants read to `may26-ec2-ssm-role`.
- **IAM role:** `may26-ec2-ssm-role` (shared by both EC2s). Has SSM + KMS; per-bucket S3 grants via bucket policy.
- **nginx config on each host:** `/etc/nginx/sites-available/qong-{qa,dev}` + cert at `/etc/ssl/qong-{qa,dev}/origin.{crt,key}` + CF IP allowlist `/etc/nginx/cloudflare-ips.conf`. Default_server returns 301 to canonical hostname (not the prior 444 drop).
- **Label Studio on dev** lives at https://ls-dev.qongsystems.com (subdomain hosting, FEATURES #23). Separate nginx vhost at `/etc/nginx/sites-available/qong-dev-ls` proxies to the LS container on `127.0.0.1:8080`. LS data (6 users, 28 projects, 819 tasks, 826 annotations) preserved via the postgres `label_studio` DB restored from GCP's pg_dumpall. Existing GCP LS users log in with their original passwords — no fresh admin account. **QA does NOT host LS publicly** by design.
- **`LABEL_STUDIO_HOST` env var** must match the host LS is reached on, or LS generates redirects to wrong paths (e.g. `/ls/user/login` → 404). Override per env in `docker-compose.override.{env}.yml` `label-studio.environment.LABEL_STUDIO_HOST`. Base compose has the path-based local-dev value; AWS envs override to subdomain.
- **Tile endpoint CORS** for LS canvas access: `webapp/routers/jobs.py:serve_tile` returns `Access-Control-Allow-Origin: *` + `Vary: Origin` (FEATURES #24). LS at `ls-dev.qongsystems.com` loads tile PNGs from `dev.qongsystems.com` cross-origin; without CORS the browser canvas-taint check blocks LS's labeling tools. The handler in `webapp/main.py` is dead — see "Duplicate-route shadow" gotcha above.

## CRITICAL: Two-Mode Architecture — Do NOT Mix

**Production (end users)** → API-based pipeline only (`extractor.py`):
- `pipeline.py` MUST import from `extractor`, NOT `detector`
- Both valve list CSV and instrumentation index CSV are generated via OpenRouter Vision API
- This is what customers see — 93% recall, battle-tested

**Internal/training (team only)** → Offline model (`detector.py`):
- Used for annotation review, YOLO training, accuracy benchmarking
- Run `detector.py` manually or in a separate script — never wire it into the production pipeline
- Goal: get offline recall to ≥93% before considering a switch

**Rule**: `pipeline.py` line 15 must always read `from extractor import ...` — never `from detector import ...`
If someone changes this by mistake, revert it immediately. The offline detector is NOT production-ready yet (73% recall vs 93% API).

**Exception:** YOLO inference is permitted in the webapp for bbox-surfacing only (canvas overlay via `Job.gpu_detections`). The CSV/deliverable pipeline still uses `extractor.py` (OpenRouter API). Do not import `detector.py` into `pipeline.py`. The new `webapp/inference.py` is the supported path for in-process inference (FEATURES #28).

**Third path — the process graph is YOLO-derived, NOT API-derived.** Graph nodes come from `Job.gpu_detections` (YOLO) via `webapp/graph/`; the valve-list/instrument-index/datasheets come from `extractor.py` (API). So a sparse/wrong graph ≠ bad detection, and retraining YOLO won't change the deliverables. (FEATURES #65.)

## Canonical entity storage — file-first, DB as read-index (FEATURES #34)

**Source of truth for canonical entities is the on-disk `canonical.json`** in each job's output directory. Deliverable generators read it + merge `entity_overrides` at request time. This contract is intentional (no schema migrations on canonical evolution; easy debug).

**The `canonical_entities` DB table is a denormalised read-index** for cross-job queries (admin dashboards, audits, duplicate-tag detection, "all valves of size 8 across customer X's jobs"). Never edit through this table — `entity_overrides` is still the canonical edit store. Mutate via:

- **Online dual-write:** `pipeline_runner.py` calls `webapp.deliverables.canonical_db_index.sync_canonical_to_db(canonical, db)` after every `write_canonical_for_job`. Non-fatal — DB sync failure logs but doesn't roll back job "done" state.
- **Backfill (idempotent):** `python -m webapp.scripts.index_canonical_to_db [--from-db|--dry-run|--job-id N]` populates from on-disk canonical.json for legacy jobs. Safe to re-run.
- **Legacy canonical.json backfill:** `python -m webapp.scripts.backfill_canonical [--from-db]` re-emits canonical.json from CSVs for jobs predating the 2026-05-28 emitter — pair with the index script when a brand-new env is seeded from old data.

Cross-job query surface: `/api/v1/admin/entities` (filter+paginate) and `/api/v1/admin/entities/aggregates` (totals + top-N sub_classes + top-N jobs + duplicate tags). Both `require_super_admin`. UI at `/admin/entities`.

## Environment

- Python 3.12 server (Ubuntu 24.04), Python 3.9 local dev
- Use `Optional[X]` not `X | None`, use `python3` not `python`
- OpenRouter API: `OPENROUTER_API_KEY` env var required (not Anthropic directly)
- Default model: `google/gemini-2.0-flash-001` (fast); override via `OPENROUTER_MODEL`
- Temp files → `tmp/` per job in `job_outputs/{org_id}/{job_id}/tmp/` (jobs ≥ 40) or `job_outputs/{job_id}/tmp/` (jobs ≤ 39); never commit. Also never commit `webapp.db`, `uploads/`, `job_outputs/`.
- **Generated secrets must not contain `$`** (use `openssl rand -hex N` — alphanumeric only). Docker Compose treats `$wrv` inside a `.env` value as `${wrv}` and silently substitutes empty, truncating the secret. If a `$`-containing SSM value gets rendered into `.env.*`, escape `$ → $$` (Compose decodes `$$` as literal `$`). Real bug we hit on QA — FEATURES #19.
- **Root-level `*.png` is gitignored** (`/*.png` line in `.gitignore`). Save Playwright / QA screenshots to `themes/screenshots/` (also gitignored), a job-output path, or `tmp/` — never the repo root. Nested PNGs under `design/`, `docs/`, `webapp/` track normally.
- **Local `web`/`cpu-worker` mount `./webapp` + `./tests`** (via `docker-compose.override.yml`), plus `uploads/`/`job_outputs/`/`webapp_db`. So host edits to **backend `.py` under `webapp/` and tests ARE live in-container** — run `docker compose exec -T web python3 -m pytest tests/unit/<f> -v` against host edits with **no rebuild** (verified 2026-06-28). uvicorn runs `--workers 1` with **no `--reload`**, so a *running-server* code change (e.g. a route handler) needs `docker compose restart web` to take effect; pytest spawns fresh so it doesn't. **Only repo-ROOT `*.py`** (NOT under `webapp/` — `parser.py`, `pdf_to_tiles.py`, `extractor.py`) are unmounted → need `docker compose build`. (Frontend `dist` shadowing is separate — host `npx vite build` then it's served; see the local-frontend gotcha.) Verify a file's mount status with `git check-ignore` / a marker grep in the container.
- **The re-run endpoint is prefix-less: `POST /jobs/{id}/rerun`** (the `jobs.py` router has no prefix), returns a **303** redirect — NOT under `/api/v1`. Frontend callers must use the bare path + handle the redirect (`redirect:"manual"`, treat opaqueredirect as success).
- **SPA `index.html` is served `Cache-Control: no-cache`** (FEATURES #41, `webapp/main.py:spa_fallback`) so browsers always fetch the current asset hash; deploys also auto-purge Cloudflare when SSM `/may26aws/qong-shared/cloudflare-{purge-token,zone-id}` are set. When verifying a *fresh* deploy in a browser, cache-bust the URL (`?cb=...`) — CF/browser can still serve a stale SPA shell.
- **Datetime convention: UTC on the wire, `Z`-suffixed.** Backend → use `utc_iso(dt)` from `webapp/datetime_utils.py`, never bare `dt.isoformat()` (FEATURES #27 — naive isoformat creates a 5:30h display bug on IST browsers because `new Date(iso)` parses it as local). Frontend → use `formatDateTime/formatDate/formatRelative` + `useUserTimezone()` from `webapp/frontend/src/util/datetime.ts`, never bare `toLocaleString()`. Display TZ comes from `User.timezone` (settable in Account page) with browser `Intl.DateTimeFormat` fallback.
- **Do not re-add `TZ=` env on `web` / `cpu-worker` containers.** They run in UTC by design. `TZ=Asia/Kolkata` only changes `datetime.now()` output, not `datetime.utcnow()`, silently mixing IST and UTC writes into the same DB columns.
- **No Alembic.** Schema changes live in `webapp/database.py:run_migrations()`, called once on startup. **ADD COLUMN:** append a tuple to the `new_columns` list (race-safe via the existence probe). **ALTER TYPE / other DDL:** follow the `timestamptz_columns` pattern — Postgres-only, with column-state probe + visible logging on failure (don't silently swallow ALTERs).
- **Vendor-match: key stays server-side (FEATURES #124).** The external vendor catalog API needs an `X-API-KEY`. NEVER call it from the frontend / hardcode the URL or key in the SPA (the old code hardcoded an expired ngrok URL + the live `qong_8653…` key — a leak; it's still in `line_list` git history, ROTATE it). The Studio "Select Vendor" dropdown hits the same-origin proxy `POST /api/v1/vendor-match` (`webapp/routers/vendor.py`), which calls the vendor API server-side using `VENDOR_MATCH_API_URL` + `VENDOR_MATCH_API_KEY` from env. Both are env-only → changing the endpoint per environment is a one-line `.env.<env>` edit, no code change. Dev values: SSM `/may26aws/qong-dev/vendor-match-{url,key}` + `/opt/qong/.env.dev`. The vendor API is POST `{base}/api/qong-instrument` with `{instType}`; its returned `datasheet_url` PDF is public (no key).
- **Backend host `pytest` needs `SECRET_KEY` ≥32 chars** or `webapp/config.py` `sys.exit(1)`s before any test runs (`SECRET_KEY=test` is too short). Use `SECRET_KEY=$(python3 -c "import secrets;print(secrets.token_hex(32))") python3 -m pytest tests/unit/...`. Pure-stdlib modules (e.g. `ids_schema.py`) import without it.
- **Frontend type-check: use `npx tsc --noEmit` from `webapp/frontend/`, not `npm run lint`.** The packaged `lint` script runs `tsc -b` which fails on `tsconfig.node.json` having `noEmit: true` (TS6310). Bare `tsc --noEmit` gives same coverage with a clean exit. Use `npx vitest run` for the SPA test suite (21 tests as of FEATURES #27).
- **Studio canvas route is `/jobs/:jobId/review`** (`ReviewCanvas`), not `/studio/:id`; `/jobs/:jobId` is `JobDetail`. The canvas (`PidCanvas.tsx`) is **SVG-based, not Konva** — each detection is a nested `<svg>` glyph, so `document.querySelectorAll('svg svg').length` in the browser console = rendered detection count (0 = overlay not rendering; see the cached-image gotcha below).
- **To test a transient Studio loading state, intercept the network with Playwright `page.route`, not a `window.fetch` override** — the SPA api layer + `cachedFetch` (`queryCache.ts`, in-memory; warm SPA navs serve instantly, only hard reloads are cold) bypass a JS fetch monkeypatch. Use `browser_run_code_unsafe` with `page.route('**/api/v1/jobs/*/sheets*', …)`; in that context use `page.waitForTimeout` (no `setTimeout`), and call `page.unrouteAll({behavior:'ignoreErrors'})` before re-routing to avoid "Route is already handled". The browser also loses its login cookie after `browser_close`, so re-login each session.
- **Never gate canvas/overlay rendering on state set ONLY in `<img onLoad>`** (FEATURES #125). A cached image — and the page-full render is served `Cache-Control: immutable` — is often already `complete` before React attaches `onLoad`, so the handler never fires and any `imgLoaded`/`natural` state stays unset → the gated overlay renders blank ("job not loading" — page image shows, but 0 detections). Always pair `onLoad` with a post-commit `useEffect` that reads `imgRef.current.complete && naturalWidth > 0` and syncs the same state (idempotent guard so it can't loop). Both `PidCanvas.tsx` overlay components do this now.
- **LS Auto-tile webhook** (FEATURES #30): when a user uploads a PDF via LS's Import UI, LS fires TASKS_CREATED → `POST /api/v1/webhooks/label-studio/tasks-created` → enqueues `webapp.auto_tile.auto_tile_ls_task_rq` on the cpu-worker → downloads PDF, runs `pdf_to_tiles.py`, multipart-uploads 9 PNGs via `/api/projects/<id>/import`, deletes original PDF task. Auth: `LS_WEBHOOK_SECRET` env (SSM `/may26aws/qong-{dev,qa}/ls-webhook-secret`), sent by LS as `X-LS-Webhook-Secret` header, verified with `hmac.compare_digest`. **LS 1.23 Community has no org-level webhooks** — register per-project (33 projects on dev currently registered).
- **Label Studio 1.23 auth: JWT only, refresh-flow required.** The legacy 40-char hex `Token <key>` format returns 401. `LS_API_KEY` env must be a JWT refresh token (3 dot-separated base64 segments starting with `eyJ`) — mint via LS UI → Account → Personal Access Token → Create New Token. `webapp/label_studio_client.py:_headers()` detects JWT shape and auto-refreshes via POST `/api/token/refresh/` (cached until 60s before `exp`). Don't paste the legacy format into SSM; it'll silently break the webapp → LS API path.
- **v1-9.onnx Docker build recipe** (FEATURES #28, fixed 2026-06-05): the RUN step has 3 non-obvious requirements — (1) `curl` must be in apt-install (not in `python:3.11-slim` base); (2) use the GitHub **API** endpoint `https://api.github.com/repos/{R}/releases/assets/{id}` with `Authorization: Bearer <pat>` + `Accept: application/octet-stream` — the public `releases/download/<tag>/<name>` URL redirects to S3 and S3 rejects the forwarded auth header, yielding a sha-mismatched error page; (3) `json.loads(..., strict=False)` for the GitHub API response (release notes contain unescaped control chars that break strict JSON). PAT comes from `.github_pat` file (gitignored, empty placeholder for local; pointed at `/tmp/qong-github-pat.$$` by `deploy-dev.yml` via SSM `/may26aws/qong-shared/github-pat-model-release`). **This SSM PAT is fine-grained and EXPIRES — when it does, the model-bake RUN fails with `401 Bad credentials` / `no asset`, the image never rebuilds, and every dev deploy silently keeps serving the OLD container.** Diagnose via `aws ssm list-commands` (deploy Status=Failed) + `StandardErrorContent`; the running container stays old (`docker inspect ... .Created`) and the served bundle hash on `/` doesn't change. Fix: rotate the PAT (`aws ssm put-parameter --name … --type SecureString --overwrite --value file://<f>`), validate `curl -H "Authorization: Bearer <pat>" .../releases/tags/model-v1-11` → 200, redeploy.
- **Local LS webhooks must use `http://host.docker.internal:8000`** to reach the webapp container. Django's URLValidator (LS uses it for webhook URL field) rejects single-word hostnames like `http://web:8000` ("Enter a valid URL"). On Docker Desktop, `host.docker.internal` resolves to the host where the webapp's `127.0.0.1:8000` is mapped. On dev/qa: use the public `https://dev.qongsystems.com/...` — same reachability, fewer moving parts.
- **Ubuntu 24.04 dropped `awscli` from apt.** Install via the AWS CLI v2 zip: `curl -sS https://awscli.amazonaws.com/awscli-exe-linux-x86_64.zip -o /tmp/a.zip && unzip -q /tmp/a.zip -d /tmp/ && sudo /tmp/aws/install`.
- **EBS `/dev/sdf` shows up as `/dev/nvme1n1` on Nitro instances.** Don't parse `lsblk` columns (empty MOUNTPOINT trips up awk); hardcode the device path and verify with `blockdev --getsize64`.
- **AWS Security Group descriptions reject non-ASCII** (em-dash, smart quotes). ASCII only or the API returns `InvalidParameterValue`.
- **`may26-ec2-ssm-role` has SSM + KMS perms but NOT S3 by default.** New buckets need a bucket policy granting `s3:GetObject` + `s3:ListBucket` to `arn:aws:iam::449901518037:role/may26-ec2-ssm-role`. Identity policy is shared with other workloads; prefer bucket policy.
- **`pg_dumpall` includes `ALTER ROLE … WITH PASSWORD`** that overwrites the target's role password to the source value. After restoring into a fresh env with different SSM-generated creds, run `ALTER ROLE <user> WITH PASSWORD '<.env value>'` to re-sync, or webapp can't auth.
- **`qongsystems.com` Cloudflare zone is "Full (Strict)" SSL mode.** Any new origin MUST present a valid TLS cert on 443 or CF returns 521. Copy the CF Origin Cert (`*.qongsystems.com` SAN) + key from QA via SSM; cert lives at `/etc/ssl/qong-{env}/origin.{crt,key}` on each host.
- **`call<T>` in `webapp/frontend/src/studio/api.ts` throws `HttpError` (not plain `Error`) for any non-2xx** since FEATURES #33. So `if (e instanceof HttpError && e.status === 404)` branches work for GETs too — don't add new GET callers that catch the old plain `Error("HTTP NNN")` shape. `HttpError extends Error` so `err.message` consumers stay compatible.
- **Polling a deploy: check Content-Type, not just HTTP status.** The SPA catch-all at `/` returns 200 even when the new API route isn't yet registered — the `text/html` response wins over a JSON 404. Use `application/json` (or another distinguishing signal) when waiting for a freshly-pushed route to land. Cost ~75s of confusion once (2026-06-10).
- **Bbox click reliability on PidCanvas at default zoom:** detection rects are ~10×6 px on screen at 100% zoom, even when `pointer-events: auto` + onClick are wired correctly. Playwright itself fails to land the click reliably — had to dispatch `MouseEvent` via DOM during E2E verification. UX implication: consider an invisible padded hit-rect overlay or auto-zoom into the active tile if user friction surfaces.
- **Studio node corrections (#129) — `entity_id` is the cross-store spine.** Add a graph node = create a `UserAnnotation` (`POST /annotations`, Mark Symbol); it appears in `GET /jobs/{id}/graph` as a `source:"user"` node (the read-merge in `webapp/routers/graph.py` merges annotation rows + flags `rejected` + omits rejected edges, mirroring the user-edge merge). Remove a node = soft reject via `EntityOverride field_name="__rejected__"` (idempotent `POST`/`DELETE /jobs/{id}/nodes/{entity_id}/reject`); `webapp/deliverables/overrides.py` drops `__rejected__` entities so removal hits graph + valve list / instrument index / datasheets from **one** function. No new tables. A persistent "Removed (N)" section in `PropertiesPanel` restores soft-rejected nodes.
- **Connecting nodes by clicking them: GraphLayer nodes `stopPropagation` on `onClick`**, so the svg-level edge handler never sees node clicks. In draw-edge mode a graph-node click is routed into the edge builder via `PidCanvas.handleGraphNodeClick` → a real entity-to-entity directed edge. (The raw svg `onCanvasClickForEdge` path still produces `freepoint:x,y` endpoints — NOT node connections — so don't rely on it for topology.)
- **Playwright on PidCanvas — click ELEMENTS, not computed coordinates.** Reliable: `[data-node-source]` (graph nodes), `.element-row` (sidebar selection → sets `selectedId`=entity_id), `[data-testid="palette-item-valve-BV"]` (arm Mark Symbol). UNRELIABLE: computing screen coords from `svg.getBoundingClientRect()` + `page.mouse.click` — bad rect math lands clicks in the header and navigates to `/dashboard`. Most robust verification: drive the backend contract via `page.evaluate(fetch('/api/v1/...', {credentials:'include'}))` after login, and **always clean up test data** (delete added annotations/edges, un-reject nodes) on local AND dev.
- **Duplicate-route shadow:** if you're editing a route in `webapp/main.py` and changes don't take effect, **grep `webapp/routers/*.py` for the same path first.** Router-includes register before `@app.get()` decorators in main, so a duplicate router-side route wins and main.py's version is silently shadowed. Cost ≥3 commits to find this once (FEATURES #24 tile-CORS bug — patches landed on the wrong handler). Drop a comment in main.py pointing at the canonical location instead of leaving a parallel definition.
- **Datasheet type resolution keys on the canonical `sub_class`, which in real data is the DESCRIPTIVE name ("FLOW TRANSMITTER", "PRESSURE GAUGE"), not the ISA code (`ft`/`pt`).** `ids_schema.normalize_subclass` handles both (exact alias table + `_match_descriptive` keyword classifier). `test_ids_schema.py` historically used code-form fixtures, which hid that every real instrument fell back to Common-only — **when touching datasheet type-matching, verify against a real job's canonical.json, not just code-form tests.** Shared sectioned-datasheet UI lives in `webapp/frontend/src/studio/datasheet/sectioned.tsx` (used by both DatasheetDrawer and the Bulk Review `DatasheetPanel`).
- **`FileResponse(..., headers=…)` silently drops custom headers for `image/*` media types.** Starlette quirk — `set_stat_headers` runs after `init_headers` and our custom headers don't land on the wire. Set headers post-construction via `resp.headers[k] = v` (which goes through `MutableHeaders` and updates `raw_headers` properly). `JSONResponse(..., headers=…)` is unaffected.
- **`Vary: Origin` on CORS responses or CF caches the wrong thing.** Without it, the first non-CORS request locks a CORS-less response in CF cache for the whole TTL; subsequent LS requests inherit it. Always pair `Access-Control-Allow-Origin` with `Vary: Origin` on cacheable responses.
- **CF over-rides origin `Cache-Control`** at the zone level (Browser Cache TTL — default 4 hours on Free plan). Set "Respect Existing Headers" if origin needs shorter TTL. To recover from a wrong-cached response: dashboard → Caching → Configuration → Purge By URL (paste each URL on Free plan; wildcard on Enterprise).
- **`LABEL_STUDIO_CSRF_TRUSTED_ORIGINS`** (LS-prefixed env var) takes precedence over Django's standard `CSRF_TRUSTED_ORIGINS`. When LS sits behind a new hostname, override the LS-prefixed one or POST forms return `403 CSRF verification failed`. Base compose ships an old `https://dev.qongsystems.com` value.
- **`git pull` aborts on the EC2** when the repo has uncommitted local changes (e.g. files that bootstrap wrote into the working tree before being version-controlled — `docker-compose.override.dev.yml` was the offender). Recovery: `git fetch origin <branch> && git reset --hard origin/<branch>` from `sudo -u ubuntu`. Risk: discards any genuinely-local changes — verify with `git status` first.
- **SSM RunCommand parameter strings reject inline `$()`** — single-letter shell substitutions fail with "Syntax error: \"(\" unexpected". Wrap any non-trivial bash in a base64-encoded heredoc: write script to `/tmp/x.sh` locally, `B64=$(base64 -i /tmp/x.sh | tr -d '\n')`, send as `commands=["echo $B64 | base64 -d | bash"]`. The base64-heredoc pattern is throughout this repo's SSM scripts.

## Repo

- **Repo**: `Qong-Systems/qong_product` (migrated from `Winn-Projects/qong_poc` in Apr 2026)
- SSH alias for Qong-Systems GitHub (local): `qongsystems`
- SSH alias for Qong-Systems GitHub (GCP VM deploy key): `qong-product` (key: `~/.ssh/id_ed25519_qong_product` on VM)
- SSH alias for Winn-Projects GitHub (legacy, local only): `winn-projects`

## GitHub — Org Separation

- **`gh` CLI is authenticated as `tarunhere`** — admin of `Winn-Projects` only; cannot create repos in `Qong-Systems`
- **`git push` to Qong-Systems** works via SSH alias `qongsystems` (key: `~/.ssh/id_qongsystems`)
- **To create a new Qong-Systems repo**: ask user to create it manually on GitHub, then push: `git remote add origin git@qongsystems:Qong-Systems/<repo>.git && git push -u origin main`
- **Open a PR in Qong-Systems** (since `gh` is `tarunhere`-only and 404s the org): POST the GitHub API with the SSM model-release PAT — `PAT=$(aws ssm get-parameter --region ap-south-1 --profile tnbqong --name /may26aws/qong-shared/github-pat-model-release --with-decryption --query Parameter.Value --output text)` then `curl -X POST -H "Authorization: Bearer $PAT" .../repos/Qong-Systems/qong_product/pulls -d '{title,head,base,body}'`. It has enough scope (created PR #6 this way, 2026-06-24).
- **Merge** a Qong-Systems PR via API: `PUT .../repos/Qong-Systems/qong_product/pulls/N/merge` with `{"merge_method":"merge"}` and the same SSM PAT. Stacking PRs off `dev`: expect a top-of-file `FEATURES.md` / `SESSION_STATE.md` conflict on the 2nd+ — `git merge origin/dev` into the branch, resolve (keep the newest entry on top), push, then merge.
- **NEVER create a Qong-Systems repo under Winn-Projects** — completely different org/domain
