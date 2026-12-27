# Hosted AI coach: one admin model, allow-list, deterministic guard

Amends ADR-0010 ("Disabled in server mode"). The hosted app keeps the model
registry and the wger pull closed, but may offer the conversational coach from a
single model configured by the administrator, to the addresses the
administrator allows.

## Context

The pilot has three invited runners on `coach.mathiscertenais.com`. They want to
try the AI coach. Four constraints shape the answer:

- **Consent and keys.** ADR-0010 closed the coach in server mode because it
  needed per-user secrets, outbound calls to third parties and a consent story.
  A single administrator model removes per-user keys; the notice and the
  allow-list carry the consent story.
- **The benchmark rules out the models we measured.** In sweep `full-4`
  (`docs/AI_BENCHMARK.md`) all four models had at least one blocker answer.
  Qwen2.5 7B Instruct — the small model registered for local Ollama — blocked
  four of five prompts in every repeat on the red-flag athlete and produced no
  judged usable answer. The lowest blocker rate is Gemma 4 31B (13.3 %, 6 of 45
  answers, one prompt blocked on the red-flag athlete). No model passed the
  zero-blocker bar.
- **The 2014 mini cannot run a local model interactively.** Measured on 2026-12-27
  through the production path with `gemma3:4b` in the compose `ollama` service:
  4 min 20 s for one call (4 038-token prompt at 16.6 tok/s prefill, 4.6 tok/s
  generation) and the answer truncated at 58 tokens by Ollama's default 4 096
  context. With a larger context a full answer would cost ~5–7 min, beyond
  Cloudflare's ~125 s proxy read timeout without streaming, and a benchmark sweep
  would take hours. 7.6 GiB RAM is not the limit; the 2-core Haswell CPU is.
- **A next host is coming.** A 2018 Mac mini (more RAM) is expected; the local
  path is kept, not deleted, to be measured there.

## Decision

### One admin model, selected by configuration

- `models.json` ships the remote `gemma-4-31b` entry
  (`ilaas/gemma-4-31b`, `https://sso-chat.ragarenn.univ-rennes.fr/api`,
  key from `GEMMA_API_KEY`). RAGaRenn is an experimental service of the
  Université de Rennes hosted on Eskemm Data; the old
  `ragarenn.eskemm-numerique.fr/sso/ch@t/api` base now redirects to an HTML
  portal (updated 2026-12-27). `COACH_LLM_SERVER_MODEL` selects the one entry
  the hosted server offers; it defaults to `gemma-4-31b`.
- In server mode `coach_llm` offers that entry only and ignores
  `models.local.json`. The model registry routes and wger stay 404 for everyone:
  they write `.env` or accept per-user secrets.
- The local path stays dormant in the repository and on the host: the compose
  `ollama` service runs only with the `local-model` profile, `models.json` keeps
  `ollama-mini` (`gemma3:4b`, `http://ollama:11434/v1`, no key, `tools: 3`,
  `maxTokens: 900`, `timeout_s: 300`, `"serverOnly": true`) and the benchmark
  roster keeps `gemma-3-4b` with a loopback endpoint override. Switching back is
  `COACH_LLM_SERVER_MODEL=ollama-mini` plus
  `docker compose --profile local-model up -d ollama`.

### Allow-list, owner first

- `COACH_LLM_EMAILS` (comma-separated) lives in the host `.env` (mode 600) and
  reaches the app container through compose. It is checked against the tunnel
  identity in the middleware, before the workspace is opened. Empty or unset
  closes the coach. Allowed identities also receive `data-coach="on"` on `/`,
  which re-enables the Coach tab and the home chat.
- Rollout: the owner's address first; the three contributors are added only
  after a production-path check, and are shown the benchmark result.

### Deterministic guard before the model

- The chat and review endpoints refuse to call the model and return
  `{"blocked": [reason codes]}` when the snapshot has an active pain episode
  (`injuries.episodes[].active`) or a sharp load increase
  (`load_change.band == "sharp_increase"`). The UI renders the reasons from
  `i18n.js` (EN/FR) and points to the deterministic cards.
- The guard applies in both modes, to every identity, from the first deployment.

### Latency is measured before it is engineered

- Measure one production-path call first. If the total exceeds ~100 s, stream
  the reply (SSE) so the connection stays under Cloudflare's proxy read timeout;
  do not add streaming speculatively.

## Consequences

- With the remote backend, the derived metrics snapshot (including the text of
  recent activity notes) and the athlete's question leave the mini for ragarenn
  when an allow-listed identity sends a message; the GPS track never does. The
  privacy notice (`docs/privacy/NOTICE.fr.md`, `site/` FR/EN pages) and
  `DATA-FLOW.md` state it, and `docs/ROADMAP.md` no longer lists a server-mode
  coach as out of scope.
- ragarenn is a processor for that prompt content under its own terms; the
  allow-list and the notice are the gate.
- `COACH_LLM_EMAILS` is the kill switch: emptying it and recreating the app
  container closes the hosted coach without a code change. Removing
  `GEMMA_API_KEY` leaves the model listed but unconfigured.
- A 13.3 % blocker rate is not a safety clearance. The guard removes the
  red-flag situations where the measured models failed most; contributors see
  the numbers and no model is crowned safe.
- The dormant local path (`ollama-mini`, `local-model` profile) is re-measured
  for latency and benchmarked on the next host before any switch.
- The `timeout_s` per-model field now reaches the HTTP call; other entries keep
  the global `COACH_LLM_TIMEOUT_S` default.
