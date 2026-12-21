# Heart-rate zones: %HRmax bands, Edwards weights and the HRmax reference

This note backs the third load source added under ADR-0006: heart-rate zones
implemented in `compute_hr_zones` (`app/coaching.py`) with the constants
`HR_ZONES`, `HR_ZONE_WEIGHTS` and the HRmax parameters in `app/config.py`.
The pace source is covered in `01-pace-zone-load.md`; session-RPE, which still
takes precedence, in `02-session-rpe.md`.

## 1. The zone model

The classifier uses the Edwards (1993) five-zone summated heart-rate model, the
same one Foster et al. (2001) used as the criterion for session-RPE. Each moving
step is placed in a band by its percentage of maximal heart rate:

| Zone | %HRmax | Weight |
| --- | --- | --- |
| Z1 Very easy | 50–60% | 1 |
| Z2 Easy | 60–70% | 2 |
| Z3 Moderate | 70–80% | 3 |
| Z4 Hard | 80–90% | 4 |
| Z5 Maximal | 90%+ | 5 |

Load is the same shape as the pace source: `Σ minutes_in_zone × weight`, with
weights 1–5. This keeps CTL/ATL and ACWR unit-comparable when an athlete's
activities switch between pace and HR sources.

Two deliberate departures from a naive implementation:

- **The top band is open-ended.** Age-predicted HRmax is an estimate with a
  standard deviation of roughly 10–12 bpm, and fit athletes routinely record
  values above the prediction. Closing the top band at 100% would silently drop
  the hardest minutes of a session.
- **The bottom of the model is not clamped.** Samples below 50% HRmax (walking,
  pauses, a sparse chest strap) contribute no load rather than being pulled into
  Z1. Samples outside the plausible sensor range (30–230 bpm) are treated as
  noise and ignored, like a GPS step slower than `MOVING_SPEED_THRESHOLD`.

A band is classified from the mean HR of a step's two endpoints, tolerating one
missing value. This mirrors how `compute_pace_zones` classifies a step from its
endpoint speeds.

## 2. Why %HRmax rather than %HRR (Karvonen / Banister)

A reserve-based model (`%HRR = (HR − HRrest) / (HRmax − HRrest)`) is the basis
of Banister TRIMP and needs a reliable resting heart rate. The app has no
resting-HR field and a resting measurement is noisy when taken casually at home.
Edwards' %HRmax bands need one reference value, so the model works with the
birth date the onboarding form already collects.

Banister's exponential weighting was also rejected here for the reason
`01-pace-zone-load.md` records: the existing pace source uses a linear 1–6
weighting, and ADR-0006 asks for a second classifier, not a new load model.

## 3. Maximal heart rate

Tanaka et al. (2001) fitted `HRmax = 208 − 0.7 × age` over ages 10–100 and found
it closer to measured HRmax, across both sexes, than the older `220 − age`.
The app computes it from the profile's `birth_date` when present.

Resolution order in `max_hr_for_profile`:

1. A plausible `max_hr` (bpm) in the profile overrides the prediction, for an
   athlete with a measured test.
2. Otherwise the Tanaka prediction from `birth_date`.
3. Otherwise `HR_MAX_DEFAULT_BPM = 185` (Tanaka at age 33), so an HR-bearing
   file still uses the HR source instead of silently reverting to pace. This is
   a coarse fallback, documented as such; it is not an individual estimate.

The introspecting profile API does not expose `max_hr` yet; the key is read if
present so a future profile field needs no change here.

## 4. What this model does not capture

- HR lags effort by seconds to tens of seconds, so short intervals are smeared
  across adjacent zones.
- Cardiac drift from heat or dehydration raises HR at constant pace; the model
  reads that as higher load, which is defensible for internal load but makes
  sessions less comparable across conditions.
- Age-predicted HRmax error shifts every zone boundary by up to a band. Treat
  the HR load as a trend line within one athlete, not a cross-athlete score.
- %HRmax and %HRR bands differ at the low end: a 50–60% HRmax recovery band
  maps to a higher %HRR for a fit athlete with a low resting HR.

## References

- Edwards S. *The Heart Rate Monitor Book.* Port Washington, NY: Polar Electro
  Oy; 1993. (Method as reproduced in Foster et al., 2001.)
- Foster C, Florhaug JA, Franklin J, Gottschall L, Hrovatin LA, Parker S,
  Doleshal P, Dodge C. A new approach to monitoring exercise training.
  *J Strength Cond Res.* 2001;15(1):109–115.
  doi:10.1519/00124278-200102000-00019
- Tanaka H, Monahan KD, Seals DR. Age-predicted maximal heart rate revisited.
  *J Am Coll Cardiol.* 2001;37(1):153–156. doi:10.1016/S0735-1097(00)01054-8
