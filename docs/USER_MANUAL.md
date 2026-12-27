# Coach Running — User Manual

A local-first running and training dashboard. Two modes run the same app:

- **Local** — on your computer. Everything stays on your machine: `coach.db` and
  `data/` live in the app folder (or `~/CoachRunning/` for the packaged app) and
  the app is served on `127.0.0.1`.
- **Hosted pilot** — on invitation, at <https://coach.mathiscertenais.com>. Your
  data lives on the administrator's LUKS-encrypted Mac mini, in a workspace
  isolated per verified email. The privacy notice is served at `/privacy`, and
  **Profile → Sign out** ends your Cloudflare Access session. The AI coach is
  disabled in this mode.

## 1. First launch

1. Start the app (see **Deployment** for the packaged app, or run
   `.venv/bin/python run_app.py` in development).
2. Your browser opens on the app.
3. **Create your athlete profile.** Your name is required; **birth date and
   height are optional** and are only used for heart-rate zones and BMI. It is
   stored locally in `coach.db` (or in your private workspace in hosted mode) and
   only asked once. Hosted mode links the privacy notice at `/privacy` from the
   onboarding.

## 2. Your data folders

The app reads three folders. Drop files in and press the **↻** button (top
right) to import them.

```
data/
├── running/     # KMZ / GPX / TCX / FIT, .gz and ZIP archives
├── workout/     # strength / mobility / cross-training exports
└── nutrition/   # nutrition exports (macros, weight, steps)
```

Imports are **idempotent**: an unchanged file is never imported twice. A Strava
"Download my data" ZIP can be dropped in `data/running/` as it is: plain and
gzip-compressed activities (`.gpx.gz`, `.tcx.gz`, `.fit.gz`) are read, photos
and other files are ignored, and the Import view reports counts.

## 3. Activities (your runs)

- The list shows all runs. Tap or click one to open it.
- The map is coloured by speed; the legend is bottom-right.
- **Stats**: distance, moving time, pace, elevation, max speed.
- **Tabs**: Splits · Laps · Pace zones · GAP · Feedback.
- **Notes**: free text, saved per run.
- **Shoe**: assign a pair from the picker.
- **Delete or exclude**: **Delete this run** asks for confirmation and removes
  the source file and its stored data; if the source file contains several
  activities it is refused and you are told to exclude instead. **Exclude from
  statistics** (*Exclure des statistiques*) greys the run out with an *Excluded*
  badge and leaves it out of every running total; the file stays on disk, and
  unticking it brings the run back into the statistics.

### Shoes

In **More → Profile → Shoes** (desktop: sidebar **Profile → Shoes**) add a pair
with its retirement threshold and **kilometres already run** (*Kilomètres déjà
courus*), the mileage before the app started tracking it. Edit a pair
(*Modifier*), retire it (*Mettre à la retraite*) or restore it (*Remettre en
service*). The list shows assigned runs and total kilometres: starting
kilometres plus assigned runs.

### Default shoe

In **Profile → Shoes → New runs** you can choose a default pair and tick
"Assign it automatically to runs that have no shoe". This is opt-in: the app
never attributes mileage to a pair you did not choose, and an explicit
assignment on an activity always wins. Turning it on applies to the runs
already on disk that have no shoe, so a fresh import is attributed in one go.

## 4. Plan (strength, mobility, rest)

- Open **Plan** to see the week: runs from your files + support sessions.
- **＋ Log session** opens the form above the week. A new session defaults to
  today when today is in the displayed week, otherwise to that week's Monday;
  today or a future date starts on *Planned* and a past date on *Completed*, and
  the status follows the date until you pick one yourself. RPE is empty unless
  you enter it.
- **Done / Skip / Edit / ✕** on each session.
- Generated training plans automatically add ~2 strength + 2 mobility + 1 rest
  per week (less strength during the taper). They appear here and can be edited.
- Deleting a plan asks for confirmation and also removes its planned sessions.
- When a race plan's date is within 14 days, the pre-race block appears at the
  top of Plan (see §7).

### Exercises

A session can record what you actually did, one exercise per line:

```
Leg press | 3x10 @ 80 kg
Leg extension | 3x12 @ 30 kg
Hip flexor stretch | 2 min
Bulgarian split squat
```

The part before `|` is the exercise name and is the only required bit. The
detail accepts `sets x reps`, a `kg` weight, or a duration in `min`/`s`.
Exercises are shown under the session in the Plan, with the muscle groups
the app inferred from the name.

This is what makes the **Injury watch** panel in Profile work: a hard session
(RPE ≥ 7) in the 48 hours before a pain report is matched against the muscles
that pain location involves. The link names the exercises that fired, so you can
judge whether it is plausible — it is a correlation, not a diagnosis.

## 5. Fuel (nutrition, steps, supplements)

Open **Fuel**:

- **Daily check-in**: hydration, energy, appetite, **steps**, fueling
  before/during/after, notes.
- **Supplements**: add name, dose, frequency, and tick what you took.
- **Recent days**: shows steps, macros (kcal/P/C/F), hydration, supplements.
- **Steps** are manual for now. Low daily steps trigger a **sedentary** warning,
  because low daily movement is associated with higher injury risk.

> The manual check-in and imported data coexist: an import only fills the
> macros/steps, it never erases what you typed.

## 6. Importing from other apps

### Drag and drop (easiest)

Open **Import** in the navigation and drop your files into the matching zone:

| Zone | Accepts | Written to |
| --- | --- | --- |
| Running activities | `.kmz`, `.gpx`, `.gpx.gz`, `.tcx`, `.tcx.gz`, `.fit`, `.fit.gz`, `.zip` | `data/running/` |
| Nutrition, weight & steps | `.csv`, `.json`, `.zip` | `data/nutrition/` |
| Strength & mobility | `.csv`, `.json` | `data/workout/` |

A zone refuses anything its importer cannot read, and each file is parsed
before it is stored, so a broken export is reported instead of sitting in
`data/` doing nothing. Dropping a file with the same name as an existing one
replaces it. Every zone is keyboard operable: focus it and press
<kbd>Enter</kbd> to choose files instead of dragging. An upload is capped at
50 MB per file; an archive may expand to 4× that.

### Strava archives

Export your history from Strava, drop the ZIP in the Import view as it is (or
copy it to `data/running/` and press **↻**). The importer reads the activity
members — `.gpx`, `.tcx`, `.kmz`, `.fit` and gzip-compressed `.gpx.gz`,
`.tcx.gz`, `.fit.gz` — and ignores photos and other non-activity files. The
report tells you how many activities were imported, were duplicates, had no GPS
or could not be read. An unreadable member is skipped and counted; the rest of
the archive still imports. If the file is too large, the app asks you to unzip
it and import only the `activities` folder, split across several ZIPs.

Moving files into `data/` by hand still works exactly as before; the Import
view is only a shortcut.

### Nutrition — Waistline (F-Droid) or a generic CSV

- **Waistline** → *Settings → Import/Export → Export Diary to CSV*.
- Drop the CSV in the Import view, or put it in `data/nutrition/` and press **↻**.
- The importer accepts `,` or `;`, English or French headers, ISO or
  `DD/MM/YYYY` dates, decimal comma, and optional units
  (`Calories (kcal)`, `Protéines (g)`, `Pas`).

### Nutrition — OpenNutriTracker

- *Settings → Export / Import App Data → Export* (JSON or CSV bundle).
- Drop the `.zip` in the Import view, or put it in `data/nutrition/` and press **↻**.
- Reads daily kcal/protein/carbs/fat and weight history.

### Workout — wger or a generic JSON/CSV

- Drop a JSON like `{"workouts": [{"name": "...", "sessions": [...]}]}` or a CSV
  in the Import view, or put it in `data/workout/` and press **↻**.
  `exercises` are summarized into the notes.

### wger over its REST API (optional)

No export needed: the app can read a wger account directly. In the Import view,
press **Connect to wger**. Weight, daily nutrition and logged strength sessions
arrive in one go, and the status line says how many of each.

Requirements, in `.env`:

- `WGER_TOKEN` — **User settings → API key** on your wger instance (shown once).
- `WGER_BASE_URL` — only for a self-hosted instance; `https://wger.de` by default.

It reads only and writes the same `data/` files a manual export would, so pulling
twice replaces the previous rows instead of duplicating them. Nothing is fetched
until you press the button; the app is otherwise offline. wger has no GPS data,
so running files still come from OpenTracks, Strava or Garmin. Full details:
[`WGER.md`](WGER.md).

### Samples

Two sample files are included so you can see the result immediately:
`examples/nutrition/waistline-sample.csv` and
`examples/workout/wger-sample.json` — drag them into the Import view, or copy
them into the matching `data/` folder. Delete them when you switch to real
data; remove the imported rows with the **✕** buttons in Fuel / Plan /
Profile.

## 7. Coaching

Open **Coaching**:

- **Load & fitness** — daily load, CTL/ATL/TSB (fitness, fatigue, form).
- **Load change** — ACWR (7-day vs 28-day load) with bands and the plain status
  line. It describes how fast load is changing; it is not an injury risk.
- **Intensity (80/20)** — easy / moderate / hard time vs the polarised ideal
  (80% easy, 10% moderate, 10% hard).
- **VO2max & race** — effective VO2max and predicted race times.
- **Training plans** — periodized plan generator (race or weekly volume).
- **Race day** — enter a target time and import the course GPX to get
  per-kilometre splits at constant effort.
- **Coach** — rule-based insights + optional AI chat. In hosted server mode
  (pilot) this tab is disabled and hidden.

Every metric has a **"How is this computed?"** section.

### Load status and pre-race block

Under the rings on **Today**, and on **Coaching → Load change**, the app shows
one plain-language line for the latest load-change band with the factor against
your baseline and a short action: *Load steady* / *Load rising* / *Load falling*
/ *Load rising sharply* (FR: *Charge stable / en hausse / en baisse / en forte
hausse*). It shows *After a break* (*Après une pause*) once more than a week
passes without a recorded run, and *Not enough history yet* (*Pas encore assez
de recul*) when there is no ratio to read. It never shows a percentage or an
injury-risk score.

When a race plan's date is within 14 days, **Today** and **Plan** show a
**pre-race block** with the distance and countdown (for example *Half-marathon ·
7 days to go*), the same load status with race-context advice, and the form band:
*fresh legs* when TSB is above +5, *neutral* between +5 and −10, *still tired*
below −10. No readiness score is computed.

## 8. Sharing with a coach (server mode only)

The hosted instance lets an athlete give a named coach read-only access to an
allow-listed summary of their training.

- **As an athlete**: open **More → Profile → Share with a coach**, enter the
  coach's email address, tick the consent box (and optionally the separate
  **pain indicator** box), then **Share with this coach**. The list below shows
  each grant, its state, and the last time the coach read it. **Revoke** cuts
  access immediately; a revoked grant stays in the list with its revocation date.
  The coach never sees the GPS track, notes, weight, nutrition or pain detail.
- **As a coach**: your email address must be the one the athlete added, and you
  sign in with that same address. Open **More → Coach roster**: the list shows each
  athlete's summary and flags; open an athlete for the summary and their last 10
  activities (date, distance, moving time, average pace, RPE). The view is
  read-only; if the athlete revokes, the athlete and the detail are no longer
  accessible on your next action.

The full wording is in `docs/privacy/NOTICE.fr.md`, section « Si tu partages
avec un coach ».

## 9. AI coach (optional)

Add a `.env` file at the project root (see `.env.example`) with a local Ollama
or an OpenAI-compatible endpoint, then restart. Without it, the insight cards
still work offline. In hosted server mode (pilot) the AI coach uses a remote
model (Gemma 4 31B on ragarenn) and only opens to the accounts the administrator
lists in `COACH_LLM_EMAILS`; other accounts see no Coach tab. It stays silent
and points to the deterministic cards when you have an active pain episode or a
sharp load increase.

## 10. Backup

- The database is `coach.db` (in the app folder, or `~/CoachRunning/` for the
  packaged app).
- Your activity files are in `data/`.
- Copy both to back up everything.
- **Hosted mode**: **More → Profile → Your data** offers **Download all my
  data**, a ZIP of your workspace (including coaching grants and their access
  log), built for your profile. The same panel has **Delete my data** (type your
  email address to confirm; immediate and self-service). There are no encrypted
  backups on the server yet.

## 11. Troubleshooting

- **A file is not imported**: check the extension and the folder; press **↻**.
- **A run appears twice**: the same run in two sources is deduplicated
  automatically; if not, remove one file.
- **A FIT file is refused**: the header or CRC check failed, so the file is
  corrupt or truncated; re-export it from the watch or service.
- **A run cannot be deleted**: its source file contains several activities;
  exclude the run from statistics instead.
- **A Strava ZIP is refused as too large**: unzip it and import only the
  `activities` folder in several ZIPs.
- **The AI coach says "not configured"**: check `.env` and restart. In hosted
  mode the coach is only open to the addresses in `COACH_LLM_EMAILS`.
- **The page does not open**: the app prints the URL; open it manually.

> Coach Running is a training tool, not a medical device.
