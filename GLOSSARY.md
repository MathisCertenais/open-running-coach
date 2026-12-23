# open-running-coach

A local-first running analysis and coaching application. This glossary fixes the
vocabulary used across the code, the API payloads, the UI copy and the issue
tracker. Definitions state **what a term is**, not how it is implemented.

Formulas and their sources live in `docs/research/` and in the code that
implements them, not here.

## Language

### Recording and measurement

**Activity**:
One recorded run, read from one file. It owns its points, segments and markers.
_Avoid_: Session (reserved for a planned unit), workout, run file.

**Track Point**:
A single timestamped GPS sample inside an activity.
_Avoid_: Sample, fix, location.

**Segment**:
A contiguous run of track points inside one activity, delimited by a manual
start/stop. Segments are what the app calls laps.
_Avoid_: Track, lap, interval (an interval is a training intent, not a recording).

**Lap**:
The user-facing name for a segment.
_Avoid_: Split.

**Split**:
A fixed-distance slice of an activity, usually one kilometre, computed after the
fact. Independent of how the athlete segmented the recording.
_Avoid_: Lap.

**Marker**:
A waypoint the athlete dropped during the activity, with an optional name and
note.
_Avoid_: Point, flag, waypoint.

**Moving Time**:
Elapsed time during which the athlete was actually travelling, excluding pauses,
IDLE samples and implausibly long gaps between points.
_Avoid_: Active time, elapsed time.

**Elapsed Time**:
Wall-clock duration from first to last track point, pauses included. Never
confused with moving time.
_Avoid_: Total time.

**Best Effort**:
The fastest time an activity contains over one of the reference distances
(400 m, 1 km, 1 mile, 5 km, 10 km, half marathon, marathon), regardless of where
in the activity it occurs. Measured in moving time.
_Avoid_: Record, PR.

**Matched Run**:
Another activity covering the same route, detected by route similarity rather
than by name.
_Avoid_: Duplicate, repeat.

### Intensity

**Pace Zone**:
One of six pace bands, from recovery (Z1) to sprint (Z6), used to classify time
spent at a given intensity without heart rate.
_Avoid_: Intensity zone, HR zone, effort level.

**Heart-Rate Zone**:
One of five bands of percentage of maximal heart rate, from very easy (Z1) to
maximal (Z5), used to classify time spent at a given intensity when an activity
carries heart-rate samples.
_Avoid_: Pace zone, effort level.

**Zone Group**:
The three-way collapse of the pace zones used for intensity distribution: Easy
(Z1–Z2), Moderate (Z3), Hard (Z4–Z6).
_Avoid_: Category, bucket.

**GAP (Grade-Adjusted Pace)**:
A pace recalculated to the equivalent flat-ground effort, so a hilly run can be
compared with a flat one.
_Avoid_: Adjusted pace, normalised pace.

**Intensity Distribution**:
The split of training **time** across the zone groups, compared with the
polarised target of 80% easy / 10% moderate / 10% hard.
_Avoid_: Training mix, zone breakdown.

### Load and form

**Training Load (TL)**:
A single number for one day expressing how much training stress that day
contains, comparable across days and weeks.
_Avoid_: Load score, stress, points.

**Pace-Based Load**:
Training load derived automatically from the time spent in each pace zone,
weighted so that faster zones count more. Used when no RPE is logged and no
usable heart-rate samples exist.
_Avoid_: Zone load, TRIMP.

**Heart-Rate-Based Load**:
Training load derived automatically from the time spent in each heart-rate
zone, weighted so that harder zones count more. Used when no RPE is logged and
the activity carries usable heart-rate samples.
_Avoid_: Zone load, TRIMP, HR score.

**Session-RPE Load**:
Training load derived from the athlete's rating of perceived exertion multiplied
by the session duration, expressed in pace-load units. Used whenever an RPE is
logged, and preferred over pace-based load for that activity.
_Avoid_: RPE score, perceived load.

**RPE–Pace Calibration**:
The per-athlete conversion that expresses session-RPE load in pace-load units.
Once at least eight runs carry both values, the median of RPE load ÷ pace load
is the factor; before that a fixed ratio of 2.2 applies, so logging one RPE does
not jump the load curve.
_Avoid_: RPE factor, scale, multiplier.

**RPE (Rating of Perceived Exertion)**:
The athlete's 0–10 judgement of how hard a session felt, on the modified CR-10 (Foster) scale, where 0 is rest.
_Avoid_: Effort, intensity rating.

**CTL (Chronic Training Load) / Fitness**:
A slow-moving average of daily training load, representing the fitness an
athlete has built. Rises slowly, decays slowly.
_Avoid_: Fitness score, form.

**ATL (Acute Training Load) / Fatigue**:
A fast-moving average of daily training load, representing recent fatigue. Rises
and falls quickly.
_Avoid_: Fatigue score, load.

**TSB (Training Stress Balance) / Form**:
The gap between chronic and acute load. Positive means fresher than usual,
negative means more fatigued than usual. It is a consequence of training, not a
target to train for.
_Avoid_: Readiness, freshness score.

**Calibrating**:
The state of the chronic/acute averages while they are still dominated by the
cold start rather than by the athlete's history. No form band is shown until
calibration is over.
_Avoid_: Warming up, provisional.

**Load Change (acute:chronic ratio)**:
Recent load (7 days) compared with the 28 days before it. It says how fast
training is changing. It is not a risk score. French UI: **Évolution de la
charge**.
_Avoid_: Injury risk, ACWR risk, danger score.

**Ramping Down / Steady / Ramping Up / Sharp Increase**:
The four load-change bands. They describe the direction of the change, not the
athlete's condition.
_Avoid_: Undertraining, sweet spot, caution, high risk.

**After a Break**:
The state of the load-change metric once more than a week has passed without a
recorded activity. The ratio is withheld rather than shown as a decrease.
_Avoid_: Detraining, undertraining.

**Load Status** (FR: **Statut de charge**):
The plain-language label and next action derived from the latest load-change
band, shown under the rings on Today and on Coaching's Load change tab: for
example *Charge stable (1.0× ta base)*, *Charge en baisse*, *Charge en hausse*,
*Charge en forte hausse*, or *Après une pause* / *Pas encore assez de recul*.
It carries the factor against the athlete's baseline, never a percentage.
_Avoid_: Injury risk, risk level, probability, score.

**Pre-race Block** (FR: **Bloc pré-course**):
The block shown on Today and Plan when a race plan's date is within 14 days:
the distance and countdown (for example *Semi-marathon · J-7*), the load status
with race-context advice, and the form band (*jambes fraîches* above TSB +5,
*neutre* between +5 and −10, *encore fatigué* below −10; constants
`TSB_FRESH_ABOVE` and `TSB_TIRED_BELOW`).
_Avoid_: Readiness score, risk forecast.

### Sharing with a coach

**Coach Grant** (FR: **partage avec un coach**):
An athlete's explicit, recorded permission for a named coach email address to
read an allow-listed summary of their training. It records the consent version
and can be revoked at any moment; a revoked grant is kept with its revocation
date and never re-enabled — a new one is created, with consent again.
_Avoid_: Permission, access code, invitation.

**Coach Roster** (FR: **espace coach**):
The read-only list a coach sees of the athletes who granted them access, with
each athlete's summary and flags. It is computed from the athlete's workspace
on every request; nothing is copied into the coach's workspace.
_Avoid_: Client list, team, squad.

**Allow-Listed Projection** (FR: **projection autorisée**):
The exact set of fields a coach can read through a grant: name, dates, CTL /
ATL / TSB, ACWR and band, rolling easy share, 7-day runs and distance, flags,
and — when the athlete opted in — a boolean pain flag with a 14-day count;
plus the last ten activities as date, distance, moving time, average pace and
RPE. Never the GPS track, notes, weight, nutrition, pain details or verdicts.
_Avoid_: Shared data, export, raw data.

**Access Log** (FR: **journal des consultations**):
One row per grant and UTC day recording the first read, the last read and the
number of reads. The athlete sees the last-read date and the count in their
profile.
_Avoid_: Audit trail, tracker.

**Revocation** (FR: **révocation**):
The athlete's act of ending a grant. Access stops on the coach's next request,
without deleting the athlete's account and without deleting the grant row.
_Avoid_: Delete, unshare.

### Screens

The five main screens carry one name, the same in the phone tab bar, the
computer menu, the page title, the help texts and both languages.

**Today** (FR: **Aujourd'hui**):
The home screen: training state, the next session and recent activities.
_Avoid_: Home, Accueil, Dashboard.

**Activities** (FR: **Activités**):
The list and the detail of recorded activities.
_Avoid_: Race history, Historique des courses, Runs.

**Coaching** (FR: **Coaching**):
The analysis screen: load and fitness, load change, intensity, VO2max and race,
training plans, race day and the optional coach. In hosted server mode the
Coach tab is hidden.
_Avoid_: Analytics, Stats, Analytics tab.

**Plan** (FR: **Plan**):
The current training plan's week: sessions, week number and plan name.
Creating and listing plans happens in Coaching's **Training plans** tab
(FR: **Plans d'entraînement**), which keeps that name.
_Avoid_: Schedule, Planning, Planner, Planificateur.

**More** (FR: **Plus**):
The phone hub for secondary views and settings: Add runs (Import), Fuel
(FR: **Nutrition**), Stats, Records, Heatmap, Goals, Coach roster (hosted) and
Profile.
_Avoid_: Menu, Settings, Hamburger.

### Performance

**Effective VO2max**:
An estimate of aerobic capacity inferred from the athlete's recorded best
efforts rather than measured in a laboratory.
_Avoid_: Real VO2max, lab VO2max.

**VDOT**:
Daniels' single-number running ability score, derived from a race performance
and used to compare and predict performances.
_Avoid_: VO2max (they are related but not the same).

**Race Prediction**:
An estimated finish time over a target distance, extrapolated from a recent
performance.
_Avoid_: Forecast, projection.

### Planning

**Plan**:
A saved, dated sequence of weeks and sessions built to reach one goal.
_Avoid_: Programme, schedule.

**Session**:
One planned training unit inside a plan, with a workout type, a duration or
distance, and target zones.
_Avoid_: Workout (reserved for imported strength sessions), activity.

**Workout Type**:
The intent of a session: recovery, easy, long run, tempo, or intervals.
_Avoid_: Session type, category.

**Periodisation**:
The arrangement of training volume and intensity across weeks so that fitness
builds and fatigue is released before the goal.
_Avoid_: Progression, planning.

**Deload**:
A planned week of reduced volume, repeated on a fixed cycle, that lets
adaptation catch up with the load.
_Avoid_: Rest week, recovery week.

**Weekly Progression**:
The increase in volume from one week to the next during a build block.
_Avoid_: Ramp, increase.
