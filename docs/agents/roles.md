# Sub-agents: roster, routing and evidence

Sub-agent definitions live in `~/.config/opencode/agents/*.md`, outside this
repository. This file says which one to use here and what a report must contain
before the orchestrator accepts it. The orchestrator owns integration and the
final check.

## Roster

| Role | Use it for | Required evidence |
| --- | --- | --- |
| `architect` | Module boundaries, hosted topology, workspace/tenant seams, data model; ADRs before cross-cutting work | Decision, alternatives rejected, consequences, ADR path when a decision is recorded |
| `developer` | `app/` backend, API, persistence, parsers, connectors and formulas | Files changed; `pytest -q` output; `ruff check .` and `ruff format --check .` clean; new tests named. There is no Node build or JS test runner here (`node` is not part of the checks); the frontend is vanilla JS |
| `ui` | `app/static/` app UI and `site/` pages: layout, accessibility, visual polish, browser QA | Headless Chrome at **360, 390 and 1440 px** widths, **dark and light**, in FR and EN where copy changed; screenshots read back (not just generated); keyboard/focus and contrast check; `tests/test_site_seo.py` when `site/` changed |
| `scientist` | Formula, threshold or metric meaning changes | Cites the matching note in `docs/research/` by file and section; states what the metric cannot tell a user; pins the behaviour with a test that fails without the change |
| `quality` | Independent verification before push, release or a PR | Re-runs the project checks itself and pastes real output; reads the diff; reports gaps against the acceptance criteria |
| `security` | Secrets handling, threat model, personal/health data, GDPR, licence and dependency risk | Reviewed paths and threats; data flow or retention impact; no secret printed; flags anything needing owner approval |
| `writer` | `README.md`, `docs/`, manual, getting started, release notes, changelog, in-product copy | Files changed; every claim checked against code, tests or a command; gaps told to the orchestrator, not invented |
| `marketing` | Positioning and sales proposals | Claims limited to shipped features; explicitly names what is not built; no prices or caps invented |

## Rules

- Give each sub-agent a brief with the goal, acceptance criteria, files it owns
  and the report format expected. A confident report is not proof: read it and
  check the evidence.
- In parallel, give sub-agents **disjoint file ownership**; no two edit the
  same file. The orchestrator reconciles vocabulary and integration.
- Nothing is pushed, tagged, released or deployed without owner approval,
  except work under the owner's standing approval for the current section.
- **Owner-only actions**: Cloudflare dashboard (DNS, Pages, Access, tunnel
  token rotation), the LUKS passphrase, physical access to the Mac mini, and
  phone-only tests (PWA install, Android share target).
- Report disagreements instead of silently choosing one position; the
  orchestrator decides.
