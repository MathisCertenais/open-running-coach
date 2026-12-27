# Coach Running — Getting started

A quick guide for beta testers. You can use the app in two ways:

- **Local** — on your own computer; everything stays on your machine.
- **Hosted pilot** — on invitation, at <https://coach.mathiscertenais.com>; your
  data is kept in a private workspace on the administrator's LUKS-encrypted
  Mac mini.

## 1. Open the app

- **Local**: double-click the app (or run the launcher). Your browser opens
  automatically. If it does not, open the URL printed in the launcher window.
- **Hosted**: open <https://coach.mathiscertenais.com>, enter the email address
  you were invited with, and use the one-time code Cloudflare emails you.

## 2. Create your profile (once)

Enter your **name**. **Birth date and height are optional**: they are only used
for heart-rate zones and BMI. The profile is stored locally (or in your private
workspace when hosted) and only asked once. On the hosted instance the
onboarding links the privacy notice at `/privacy`.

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

The phone layout has five bottom tabs:

1. **Today** — your key numbers, the next session and recent runs; a plain load
   status line sits under the rings.
2. **Activities** — your runs and their detail.
3. **Coaching** — training load, fitness, load change, intensity, VO2max, plans
   and race day.
4. **Plan** — this week's sessions.
5. **More** — Add runs (Import), Fuel, Stats, Records, Heatmap, Goals, Profile
   and settings.

When a race plan's date is within 14 days, **Today** and **Plan** show a
**pre-race block**: distance, countdown, race-context load advice and form band.

## 5. Log your day (Fuel)

Open **Fuel** (or **More → Fuel**) to record **steps**, hydration, energy,
appetite and supplements. Low daily steps trigger a **sedentary** warning,
because low daily movement is associated with poorer recovery.

## 6. Import nutrition and workouts (optional)

- **Waistline** → *Export Diary to CSV* → `data/nutrition/`.
- **wger** → JSON (`{"workouts": [...]}`) → `data/workout/`, or let the app pull
  the account itself with **Import → Connect to wger** (see `docs/WGER.md`).
- Press **↻**.

## 7. AI coach (optional)

The app works fully offline. For the conversational coach, add a `.env` with a
local Ollama or an OpenAI-compatible endpoint (see `docs/DEPLOYMENT.md`). In the
hosted pilot mode it uses a remote model (Gemma 4 31B on ragarenn), only for
accounts the administrator allows (ADR-0015); the insight cards always work.

## Where your data lives

- **Packaged app**: `~/CoachRunning/` (back up that folder: it contains
  `coach.db` and `data/`).
- **Development**: the project folder.
- **Hosted pilot**: an isolated workspace per verified email on the
  administrator's LUKS-encrypted Mac mini. **More → Profile → Your data** offers
  **Download all my data** (a ZIP export) and **Delete my data**; **Sign out**
  in Profile ends your session. There are no encrypted backups on the server yet.

## Need more detail?

See `docs/USER_MANUAL.md`.

> Coach Running is a training tool, not a medical device.
