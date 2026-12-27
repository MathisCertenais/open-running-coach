# Deployment — installable local app for non-developers

The goal: a beta tester downloads one file, double-clicks, and the app opens in
their browser — no Python, no terminal.

## Recommended: PyInstaller standalone app

PyInstaller bundles Python, FastAPI/Uvicorn and the static frontend into a
self-contained folder (plus `CoachRunning.app` on macOS). It does **not**
cross-compile: build on the OS you want to ship.

### Already prepared in this repo

- `run_app.py` — picks a free port, opens the default browser, runs Uvicorn.
- `app/config.py` — when frozen, user data lives in `~/CoachRunning/`
  (`data/`, `coach.db`, `.env`) and static assets come from the bundle.
- Data folders are created automatically on first run.
- `open-running-coach.spec` — PyInstaller spec (bundles `app/static` as `static`).

### Build (macOS)

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt pyinstaller
.venv/bin/pyinstaller open-running-coach.spec
open dist/CoachRunning.app          # or: dist/CoachRunning/CoachRunning
```

### Build (Windows)

```powershell
py -m venv .venv
.venv\Scripts\pip install -r requirements.txt pyinstaller
.venv\Scripts\pyinstaller open-running-coach.spec
dist\CoachRunning\CoachRunning.exe
```

### Build (Linux)

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt pyinstaller
.venv/bin/pyinstaller open-running-coach.spec
./dist/CoachRunning/CoachRunning
```

## Distribution

- **macOS**: zip `CoachRunning.app`. For a private beta, the tester can
  right-click → **Open** to bypass Gatekeeper. For public distribution, sign
  and notarize the app.
- **Windows**: zip the `dist/CoachRunning/` folder. SmartScreen shows
  "More info → Run anyway" until the binary is code-signed.
- **Linux**: tar.gz the folder.

## First run

1. The app creates `~/CoachRunning/data/{running,workout,nutrition}` and
   `coach.db`.
2. The browser opens automatically (a free port, e.g. 51234).
3. The onboarding asks for a name, and optionally birth date and height (used
   for heart-rate zones and BMI) — once, stored locally.

## Optional AI coach

The app works fully offline. To enable the conversational coach, put a `.env`
in `~/CoachRunning/`:

```env
COACH_LLM_BASE_URL=http://127.0.0.1:11434/v1
COACH_LLM_MODEL=qwen2.5:7b-instruct
```

with Ollama running locally. Leave it unset to stay offline (insight cards still
work).

## Hosted deployment (multi-user)

The hosted stack is the same app in `COACH_MODE=server`, packaged by `Dockerfile`
and `compose.yaml`:

- `app` runs as a non-root user on a read-only root filesystem, with a named volume
  on `/data`; it publishes **no port**.
- The active coach backend is the remote `gemma-4-31b` on ragarenn
  (`GEMMA_API_KEY` in the host `.env`, passed to the app container). The local
  `ollama` service (`gemma3:4b`, CPU, `http://ollama:11434/v1`, port published
  on **loopback only** `127.0.0.1:11434`, weights in `coach-ollama`) is
  dormant behind the `local-model` profile: the 2014 mini measured ~4 min per
  call, so it is only started for tests on the next host (ADR-0015).
- `tunnel` (`cloudflare/cloudflared`, `http2` transport) is the only ingress:
  Cloudflare routes `coach.mathiscertenais.com` to `http://app:8000` on the
  private compose network.
- `TUNNEL_TOKEN` lives in a `.env` next to the compose file (mode 600), never in
  git or the image. Rotate it in the tunnel dashboard, write the new value, then
  recreate the `tunnel` service. Never print or paste the token.
- Cloudflare Access (self-hosted public hostname, One-time PIN, Allow policy on the
  invited emails, 24 h session) supplies `Cf-Access-Authenticated-User-Email`; each
  email gets its own workspace.
- The coach (ADR-0015): server mode offers **one** admin-configured model
  (`COACH_LLM_SERVER_MODEL`, default `gemma-4-31b`) and opens the chat routes
  only to the addresses listed in `COACH_LLM_EMAILS` in the host `.env`
  (comma-separated; empty or unset = coach closed). The model registry and the
  wger pull stay disabled for everyone. A deterministic guard refuses to call
  the model when the workspace has an active pain episode or a sharp load
  increase.
- `/privacy` serves `docs/privacy/NOTICE.fr.md`; the Dockerfile copies only that
  file into the image (`.dockerignore` re-includes it), and the notice is
  reachable in both modes.
- The public vitrine (`site/`) is deployed separately with Cloudflare Pages (see
  the command below).

### Current host (23 Dec 2026)

- **Machine**: 2014 Mac mini (`Macmini7,1`, Intel amd64), Ubuntu Server 24.04.5
  (kernel 6.8.0-139-generic), hostname `breizh`, user `profile`, 4 vCPU,
  7.6 GiB RAM, 1 TB HDD. Docker CE 29.10.2, Compose v5.8.1.
- **Disk**: LUKS-encrypted internal 1 TB HDD (LVM group `ubuntu-vg`), passphrase
  typed at boot — a reboot needs a keyboard and screen on the mini; no remote
  unlock yet. **No encrypted backups yet.**
- **Network**: the mini reaches the box over Wi-Fi (`wlp2s0`, Broadcom BCM4360
  via `broadcom-sta-dkms`); its Ethernet port shows no link. SSH is used on the
  LAN; `<lan-ip>` below is the mini's LAN address (`ssh profile@<lan-ip>`).
- **Stack**: repo cloned in `~/open-running-coach`, `.env` mode 600 with
  `TUNNEL_TOKEN`, `COACH_LLM_EMAILS` and `GEMMA_API_KEY`; compose services `app`
  + `tunnel` (`restart: unless-stopped`, no published port); the `ollama`
  service is dormant behind the `local-model` profile (weights kept in
  `coach-ollama`); volumes `coach_coach-data` and `coach-ollama`; per-user data
  in `data/users/<sha256(email)>`; `COACH_TIMEZONE` defaults to `Europe/Paris`.
  The service is up as long as the mini, the box and power are.

### Deploy

App:

```bash
ssh profile@<lan-ip> 'cd ~/open-running-coach && git pull --ff-only && docker compose up -d --build'
```

Local model (dormant, for tests on a stronger host only):

```bash
ssh profile@<lan-ip> 'cd ~/open-running-coach && docker compose --profile local-model up -d ollama && docker compose exec -T ollama ollama pull gemma3:4b'
```

`ollama pull` is idempotent. Switching the hosted coach to the local model also
needs `COACH_LLM_SERVER_MODEL=ollama-mini` in the host `.env` and a recreate of
the `app` service.

Vitrine (from a local clone):

```bash
WRANGLER_HIDE_BANNER=true npx --yes wrangler pages deploy site --project-name=coach-running --branch=main --commit-dirty=true
```

### Cloudflare settings that matter

- Zone `mathiscertenais.com`; Pages project `coach-running` serves
  `running.mathiscertenais.com`; `coach.mathiscertenais.com` is the Tunnel target
  behind Access (email allow-list, one-time PIN, 24 h session).
- **Do not put `running.mathiscertenais.com` behind an Access application.** An
  Access app created for the `coach-running.pages.dev` Pages hostname also
  covered the custom domain in practice, blocking the public site and sitemap; it
  was removed and `site/_worker.js` now 301s `coach-running.pages.dev` and preview
  hosts to the canonical domain instead.
- Set **Browser Cache TTL** to "Respect Existing Headers" so the app's
  `no-cache` on `/`, `/static/*.js|css` and `/sw.js` survives at the edge.
- The showcase site is plain HTML/CSS with no browser JavaScript except JSON-LD.
  If pages change, run `python3 site/tools/build_llms.py` and check with
  `python3 site/tools/build_llms.py --check`.

Decisions: ADR-0010 (workspaces and identity), ADR-0011 (bilingual UI), ADR-0012
(Cloudflare DNS, Pages, Tunnel, Access, Mac mini host) and ADR-0014 (coach
roster). Data flows, retention and the French user notice: `docs/privacy/`.
What is shipped, next or out of scope: `docs/ROADMAP.md`.

## Alternatives considered

| Option | Verdict |
|---|---|
| **PyInstaller** | ✅ Recommended: no runtime for the user, native-ish, simple. |
| **Docker** | Requires Docker Desktop; not suitable for non-developers. |
| **Briefcase / Tauri / Electron** | More work; Tauri/Electron add a JS toolchain. Good later if you want a real window and auto-update. |
| **`.command` / `.bat` + Python** | Requires the user to install Python; not "double-click" friendly. |

## Pilot validation checklist

- [ ] Build the macOS app and run it on a clean Mac (no Python).
- [ ] First-run profile: name required, birth date and height optional, and the
      app explains what they are used for.
- [ ] Import GPX, FIT and a Strava ZIP; check the report counts and skipped
      files.
- [ ] Install the PWA on a phone and share a GPX/FIT file to it (Android share
      target).
- [ ] Open the hosted URL behind Cloudflare Access with the invited email and
      the one-time code.
- [ ] Open the privacy notice from onboarding/Profile (`/privacy`).
- [ ] Coach grant and revoke: the roster shows the athlete while granted and
      stops on the next request after revoke.
- [ ] Load status and pre-race block render in both languages.
- [ ] First week of use: Fuel check-in, Plan sessions and the Plan week view.
- [ ] Export the report (Markdown or print/PDF).
- [ ] Backups: decide and record the backup story; the host currently has no
      encrypted backups.

## Release process

1. Make sure `main` is green: `pytest`, `ruff check .`,
   `ruff format --check .`, `python3 site/tools/build_llms.py --check`.
2. Update `docs/ROADMAP.md` and the release notes with the user-facing changes.
3. Tag the release commit and push both:
   ```bash
   git tag vX.Y.Z
   git push origin vX.Y.Z
   ```
4. Create the GitHub release:
   ```bash
   gh release create vX.Y.Z --title "vX.Y.Z — short title" --notes-file notes.md
   ```

Never move or delete a published tag; fix forward with a new patch tag.
