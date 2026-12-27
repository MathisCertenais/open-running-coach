# Hosted AI coach: one local model, allow-list, deterministic guard

Amends ADR-0010 ("Disabled in server mode"). The hosted app keeps the model
registry and the wger pull closed, but may offer the conversational coach from a
single local model configured by the administrator, to the addresses the
administrator allows.

## Context

The pilot has three invited runners on `coach.mathiscertenais.com`. They want to
try the AI coach. Three constraints shape the answer:

- **No third party.** ADR-0010 closed the coach in server mode because it needed
  per-user secrets, outbound calls to third parties and a consent story. A model
  running on the mini removes the third party and the keys; the consent story is
  the privacy notice plus an explicit administrator allow-list.
- **The benchmark rules out the models we measured.** In sweep `full-4`
  (`docs/AI_BENCHMARK.md`) all four models had at least one blocker answer;
  Qwen2.5 7B Instruct — the small model registered for local Ollama — blocked
  four of five prompts in every repeat on the red-flag athlete and produced no
  judged usable answer. The best candidate, Gemma 4 31B, needs ~20 GB and cannot
  run on the mini. The honest conclusion was "none deployable as-is".
- **The host cannot serve a safe model quickly.** 2014 Mac mini, 4 vCPU Haswell,
  no GPU, 7.6 GiB RAM, HDD (ADR-0012). Only a ~4B quantised model fits. Cloudflare
  (tunnel included) answers 524 after ~125 s without response bytes, while the
  current chat returns one JSON at the end and may take up to four model rounds.

## Decision

### One admin model, local only

- A compose service `ollama` (`ollama/ollama`, pinned tag) joins the `internal`
  network. It publishes its port on **loopback only** (`127.0.0.1:11434`) so the
  benchmark harness and latency measurements run from the mini host; nothing on
  the LAN or the internet reaches it. One model loaded, one parallel request.
- `models.json` carries one `serverOnly` entry, `ollama-mini`
  (`gemma3:4b`, `http://ollama:11434/v1`, no key, `tools: 3`, `maxTokens: 900`,
  `temperature: 0.4`, per-model `timeout_s: 300`). It is hidden from the local
  mode selector and resolvable by the benchmark so its parameters are the
  production ones. The benchmark roster names it as `gemma-3-4b` and overrides
  its endpoint to loopback when run on the mini.
- In server mode `coach_llm` offers that entry only and ignores
  `models.local.json`. The model registry routes and wger stay 404 for everyone:
  they write `.env` or accept per-user secrets.

### Allow-list, owner first

- `COACH_LLM_EMAILS` (comma-separated) lives in the host `.env` (mode 600) and
  reaches the app container through compose. It is checked against the tunnel
  identity in the middleware, before the workspace is opened. Empty or unset
  closes the coach exactly as before. Allowed identities also receive
  `data-coach="on"` on `/`, which re-enables the Coach tab and the home chat.
- Rollout: the owner's address first; the three contributors are added only after
  a benchmark sweep of `gemma-3-4b` on the mini, and are shown its result.

### Deterministic guard before the model

- The chat and review endpoints refuse to call the model and return
  `{"blocked": [reason codes]}` when the snapshot has an active pain episode
  (`injuries.episodes[].active`) or a sharp load increase
  (`load_change.band == "sharp_increase"`). The UI renders the reasons from
  `i18n.js` (EN/FR) and points to the deterministic cards.
- The guard applies in both modes, to every identity, from the first deployment.

### Latency is measured before it is engineered

- Measure one production-path call on the mini first. If the total exceeds
  ~100 s, stream the reply (SSE) so the connection stays under Cloudflare's
  proxy read timeout; do not add streaming speculatively.

## Consequences

- No activity data or prompt leaves the mini for the coach; the privacy notice
  (`docs/privacy/NOTICE.fr.md`, `site/` FR/EN pages) and `DATA-FLOW.md` change in
  the same delivery, and `docs/ROADMAP.md` no longer lists a server-mode coach as
  out of scope.
- A small local model is still expected to fail the benchmark's zero-blocker bar.
  The guard removes the red-flag situations where the measured models failed
  most; the contributors see the numbers, and no model is crowned safe.
- CPU inference competes with the app and tunnel on 4 vCPU. Only an allow-listed
  identity can start a request, sequential requests queue at the model, and a
  running request can be long.
- `COACH_LLM_EMAILS` is the kill switch: clearing it and recreating the app
  container disables the hosted coach without a code change or rebuild.
- The `timeout_s` per-model field now reaches the HTTP call; other entries keep
  the global `COACH_LLM_TIMEOUT_S` default.
