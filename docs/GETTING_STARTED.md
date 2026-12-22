# Coach Running — Getting started

A quick guide for beta testers. Everything stays on your computer.

## 1. Open the app

- Double-click the app (or run the launcher). Your browser opens automatically.
- If it does not, open the URL printed in the launcher window.

## 2. Create your profile (once)

Enter your **name, birth date and height**. It is stored locally and only asked
once.

## 3. Add your runs

Put your activity files in `data/running/` and press **↻** (top right).

- **Garmin** → export FIT, TCX or GPX.
- **Coros, Wahoo, Polar** → export FIT.
- **OpenTracks** → KMZ.

### Exporting from Strava

Strava has **no automatic export**: do it again when you want to update your
runs. Open **strava.com** in a browser (not the mobile app):

- **One run**: open it, menu "…", then **Export GPX** (or **Export original**
  for a FIT file). Drop the file in the app.
- **Your whole history**: **Settings → My Account → "Download or Delete Your
  Account"**, then request the download. Strava emails you a link. The archive
  keeps each activity in its original format — `.gpx`, `.gpx.gz`, `.tcx.gz`,
  often `.fit.gz` — so drop the ZIP in the app as it is: it imports GPX, TCX,
  KMZ and FIT files and tells you what it skipped.

Help page:
<https://support.strava.com/en-us/articles/15401919-how-do-i-export-my-strava-data>

> Your own export contains your full track, including the start and finish
> Strava hides from others.

## 4. Your home dashboard

The **Today** page gives you the essentials in order:

1. **Today** — your key numbers and what to do next.
2. **Coaching** — training load, fitness, load change, intensity, VO2max and plans.
3. **Plan** — this week's sessions.
4. **Activities** — your runs and best efforts.

## 5. Log your day (Fuel)

Open **Fuel** to record **steps**, hydration, energy, appetite and supplements.
Low daily steps trigger a **sedentary** warning, because low movement raises
injury risk.

## 6. Import nutrition and workouts (optional)

- **Waistline** → *Export Diary to CSV* → `data/nutrition/`.
- **wger** → JSON (`{"workouts": [...]}`) → `data/workout/`, or let the app pull
  the account itself with **Import → Connect to wger** (see `docs/WGER.md`).
- Press **↻**.

## 7. AI coach (optional)

The app works fully offline. For the conversational coach, add a `.env` with a
local Ollama or an OpenAI-compatible endpoint (see `docs/DEPLOYMENT.md`).

## Where your data lives

- Packaged app: `~/CoachRunning/`.
- Development: the project folder.
- Back up that folder (it contains `coach.db` and `data/`).

## Need more detail?

See `docs/USER_MANUAL.md`.

> Coach Running is a training tool, not a medical device.
