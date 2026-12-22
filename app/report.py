"""Human-readable exports for a coach, a physiotherapist or an archive.

Two renderings of the same data:

- **Markdown** — copy-pasteable, diffable, survives everything.
- **A print-styled HTML page** — the browser's own "Save as PDF" produces the
  document. No PDF library is added: the runtime stays at two dependencies
  (ADR-0003), and the browser's typesetter is better than anything we would
  hand-roll.

Both are one-way: the athlete decides what to export and to whom (ADR-0007).
The page and the Markdown accept ``lang="fr"`` for the French rendering
(ADR-0011); English stays the default.
"""

from __future__ import annotations

from html import escape

from .dates import local_today

TITLE = "Training report"

_STRINGS: dict[str, dict[str, str]] = {
    "en": {
        "title": "Training report",
        "athlete_fallback": "Athlete",
        "meta": "{range} · generated {date} by open-running-coach",
        "md_meta": "_{range} · generated {date} by open-running-coach_",
        "summary": "Summary",
        "runs": "runs",
        "distance": "distance",
        "moving": "moving time",
        "elevation": "elevation",
        "md_runs": "- Runs: **{runs}**",
        "md_distance": "- Distance: **{distance}**",
        "md_moving": "- Moving time: **{moving}**",
        "md_elevation": "- Elevation gain: **{elevation}**",
        "load": "Load",
        "md_chronic": "- Chronic load (CTL): {value}",
        "md_acute": "- Acute load (ATL): {value}",
        "md_form": "- Form (TSB): {value}{label}",
        "intensity": "Intensity distribution (grade-adjusted pace)",
        "easy": "Easy",
        "moderate": "Moderate",
        "hard": "Hard",
        "md_easy": "- Easy: {value}%",
        "md_moderate": "- Moderate: {value}%",
        "md_hard": "- Hard: {value}%",
        "md_target": "- Target: 80% easy / 10% moderate / 10% hard (Seiler 2010).",
        "injury_watch": "Injury watch",
        "no_pain": "No pain reported.",
        "injury_summary": (
            "A hard session precedes {observed}% of lower-limb episodes versus "
            "{base}% of all days ({reading})."
        ),
        "injury_head": "- **{location}{side}** — {first} → {last}, {reports} report(s)",
        "side_suffix": " · {side}",
        "max_severity": ", max {value}/10",
        "verdict": ", athlete verdict: {verdict}",
        "link_line": (
            "    - preceded by **{title}** on {date} (RPE {rpe}, {hours} h): "
            "{explanation}"
        ),
        "recent_strength": "Recent strength and mobility",
        "no_sessions": "No sessions logged.",
        "shoes": "Shoes",
        "no_shoes": "No shoes recorded.",
        "footer": (
            "Generated locally by open-running-coach. Correlation is not causation: "
            "the injury links above are patterns to discuss, not a diagnosis."
        ),
        "html_footer": (
            "Generated locally by open-running-coach. Correlation is not\n"
            "  causation: the injury links above are patterns to discuss with a\n"
            "  professional, not a diagnosis."
        ),
        "print_button": "Print / Save as PDF",
        "table_date": "Date",
        "table_session": "Session",
        "table_rpe": "RPE",
        "table_exercises": "Exercises",
    },
    "fr": {
        "title": "Rapport d'entraînement",
        "athlete_fallback": "Athlète",
        "meta": "{range} · généré le {date} par open-running-coach",
        "md_meta": "_{range} · généré le {date} par open-running-coach_",
        "summary": "Résumé",
        "runs": "courses",
        "distance": "distance",
        "moving": "temps en mouvement",
        "elevation": "dénivelé",
        "md_runs": "- Courses : **{runs}**",
        "md_distance": "- Distance : **{distance}**",
        "md_moving": "- Temps en mouvement : **{moving}**",
        "md_elevation": "- Dénivelé positif : **{elevation}**",
        "load": "Charge",
        "md_chronic": "- Charge chronique (CTL) : {value}",
        "md_acute": "- Charge aiguë (ATL) : {value}",
        "md_form": "- Forme (TSB) : {value}{label}",
        "intensity": "Répartition de l'intensité (allure ajustée au dénivelé)",
        "easy": "Facile",
        "moderate": "Modérée",
        "hard": "Intense",
        "md_easy": "- Facile : {value}%",
        "md_moderate": "- Modérée : {value}%",
        "md_hard": "- Intense : {value}%",
        "md_target": "- Cible : 80 % facile / 10 % modérée / 10 % intense (Seiler 2010).",
        "injury_watch": "Suivi des blessures",
        "no_pain": "Aucune douleur déclarée.",
        "injury_summary": (
            "Une séance intense précède {observed} % des épisodes des membres "
            "inférieurs, contre {base} % de tous les jours ({reading})."
        ),
        "injury_head": (
            "- **{location}{side}** — {first} → {last}, {reports} signalement(s)"
        ),
        "side_suffix": " · {side}",
        "max_severity": ", max {value}/10",
        "verdict": ", avis de l'athlète : {verdict}",
        "link_line": (
            "    - précédée par **{title}** le {date} (RPE {rpe}, {hours} h) : "
            "{explanation}"
        ),
        "recent_strength": "Renforcement et mobilité récents",
        "no_sessions": "Aucune séance enregistrée.",
        "shoes": "Chaussures",
        "no_shoes": "Aucune chaussure enregistrée.",
        "footer": (
            "Généré localement par open-running-coach. Corrélation n'est pas "
            "causalité : les liens avec les blessures ci-dessus sont des pistes "
            "à discuter, pas un diagnostic."
        ),
        "html_footer": (
            "Généré localement par open-running-coach. Corrélation n'est pas\n"
            "  causalité : les liens avec les blessures ci-dessus sont des pistes\n"
            "  à discuter avec un professionnel, pas un diagnostic."
        ),
        "print_button": "Imprimer / Enregistrer en PDF",
        "table_date": "Date",
        "table_session": "Séance",
        "table_rpe": "RPE",
        "table_exercises": "Exercices",
    },
}

# Domain enums that the report prints as words rather than raw identifiers.
_FORM_LABELS: dict[str, dict[str, str]] = {
    "en": {
        "fresh": "fresh",
        "neutral": "neutral",
        "fatigued": "fatigued",
        "calibrating": "calibrating",
    },
    "fr": {
        "fresh": "frais",
        "neutral": "neutre",
        "fatigued": "fatigué",
        "calibrating": "calibrage",
    },
}

_VERDICT_LABELS: dict[str, dict[str, str]] = {
    "en": {"plausible": "plausible", "coincidence": "coincidence"},
    "fr": {"plausible": "plausible", "coincidence": "coïncidence"},
}

_LOCATION_LABELS: dict[str, dict[str, str]] = {
    "en": {
        "knee": "knee",
        "shin": "shin",
        "calf": "calf",
        "achilles": "achilles",
        "foot": "foot",
        "ankle": "ankle",
        "hip": "hip",
        "hamstring": "hamstring",
        "quad": "quad",
        "back": "back",
        "other": "other",
    },
    "fr": {
        "knee": "genou",
        "shin": "tibia",
        "calf": "mollet",
        "achilles": "achille",
        "foot": "pied",
        "ankle": "cheville",
        "hip": "hanche",
        "hamstring": "ischio-jambier",
        "quad": "quadriceps",
        "back": "dos",
        "other": "autre",
    },
}

_SIDE_LABELS: dict[str, dict[str, str]] = {
    "en": {"left": "left", "right": "right", "both": "both"},
    "fr": {"left": "gauche", "right": "droite", "both": "les deux"},
}

_READING_LABELS: dict[str, dict[str, str]] = {
    "en": {
        "more often than your usual weeks": "more often than your usual weeks",
        "no different from your usual weeks": "no different from your usual weeks",
        "not enough history to compare with chance": (
            "not enough history to compare with chance"
        ),
        "too few episodes to compare with chance": (
            "too few episodes to compare with chance"
        ),
    },
    "fr": {
        "more often than your usual weeks": "plus souvent que vos semaines habituelles",
        "no different from your usual weeks": (
            "pas différent de vos semaines habituelles"
        ),
        "not enough history to compare with chance": (
            "pas assez d'historique pour comparer au hasard"
        ),
        "too few episodes to compare with chance": (
            "trop peu d'épisodes pour comparer au hasard"
        ),
    },
}

_KIND_LABELS: dict[str, dict[str, str]] = {
    "en": {
        "strength": "strength",
        "mobility": "mobility",
        "cross": "cross-training",
        "rest": "rest",
        "physio": "physio",
        "other": "other",
    },
    "fr": {
        "strength": "renforcement",
        "mobility": "mobilité",
        "cross": "sport croisé",
        "rest": "repos",
        "physio": "kiné",
        "other": "autre",
    },
}


def resolve_lang(value: str | None) -> str:
    """Return ``"fr"`` for a French request, ``"en"`` otherwise (default)."""
    return "fr" if (value or "").strip().lower().startswith("fr") else "en"


def _s(lang: str) -> dict[str, str]:
    return _STRINGS[resolve_lang(lang)]


def _label(table: dict[str, dict[str, str]], lang: str, value: str) -> str:
    return table[resolve_lang(lang)].get(value, value)


def _hours(seconds: float) -> str:
    minutes = round(seconds / 60)
    return f"{minutes // 60}h{minutes % 60:02d}"


def _km(metres: float) -> str:
    return f"{metres / 1000:.1f} km"


def _shoe_km(shoe: dict) -> float:
    """Total kilometres of a pair: starting mileage plus assigned runs."""
    total = shoe.get("total_km")
    if total is not None:
        return float(total)
    return float(shoe.get("distance_m") or 0) / 1000.0


def _pace(seconds_per_km: float) -> str:
    if not seconds_per_km:
        return "—"
    minutes, seconds = divmod(round(seconds_per_km), 60)
    return f"{minutes}:{seconds:02d}/km"


def build(data: dict) -> dict:
    """Normalise the report input into the strings both renderings need.

    ``data`` is assembled by the caller so this module stays free of FastAPI and
    of the store: it formats, it does not fetch.
    """
    totals = data.get("totals") or {}
    window = data.get("window") or {}
    load = data.get("load") or {}
    intensity = data.get("intensity") or {}
    injuries = data.get("injuries") or {}
    return {
        "generated": data.get("generated") or local_today().isoformat(),
        "athlete": (data.get("profile") or {}).get("name") or "Athlete",
        "range": f"{window.get('start', '—')} → {window.get('end', '—')}",
        "runs": totals.get("activities", 0),
        "distance": _km(totals.get("distance_m", 0)),
        "moving": _hours(totals.get("moving_time_s", 0)),
        "elevation": f"{round(totals.get('elevation_gain_m', 0))} m",
        "load": {
            "chronic": load.get("ctl"),
            "acute": load.get("atl"),
            "form": load.get("tsb"),
            "form_label": load.get("form"),
        },
        "intensity": {
            "easy": (intensity.get("easy") or {}).get("time_pct"),
            "moderate": (intensity.get("moderate") or {}).get("time_pct"),
            "hard": (intensity.get("hard") or {}).get("time_pct"),
        },
        "injuries": injuries,
        "sessions": data.get("sessions") or [],
        "shoes": data.get("shoes") or [],
    }


def _athlete(report: dict, lang: str) -> str:
    name = report["athlete"]
    if name == "Athlete":
        return _s(lang)["athlete_fallback"]
    return name


def _injury_lines(injuries: dict, lang: str = "en") -> list[str]:
    s = _s(lang)
    episodes = injuries.get("episodes") or []
    if not episodes:
        return [s["no_pain"]]
    summary = injuries.get("summary") or {}
    lines = []
    if summary.get("base_rate") is not None:
        reading = _label(_READING_LABELS, lang, summary.get("reading") or "") or (
            summary.get("reading") or ""
        )
        lines.append(
            s["injury_summary"].format(
                observed=round((summary.get("observed_rate") or 0) * 100),
                base=round(summary["base_rate"] * 100),
                reading=reading,
            )
        )
    links = injuries.get("links") or []
    for episode in episodes:
        side = ""
        if episode.get("side"):
            side = s["side_suffix"].format(
                side=_label(_SIDE_LABELS, lang, episode["side"])
            )
        head = s["injury_head"].format(
            location=_label(_LOCATION_LABELS, lang, episode["location"]),
            side=side,
            first=episode["first_date"],
            last=episode["last_date"],
            reports=episode["reports"],
        )
        if episode.get("max_severity") is not None:
            head += s["max_severity"].format(value=episode["max_severity"])
        if episode.get("verdict"):
            head += s["verdict"].format(
                verdict=_label(_VERDICT_LABELS, lang, episode["verdict"])
            )
        lines.append(head)
        for link in links:
            if (
                link["location"] == episode["location"]
                and link["side"] == episode["side"]
                and link["pain_first_date"] == episode["first_date"]
            ):
                lines.append(
                    s["link_line"].format(
                        title=link["session_title"],
                        date=link["session_date"],
                        rpe=link["session_rpe"],
                        hours=link["hours_before"],
                        explanation=link["explanation"],
                    )
                )
    return lines


def markdown(report: dict, lang: str = "en") -> str:
    """Render the report as Markdown."""
    lang = resolve_lang(lang)
    s = _s(lang)
    intensity = report["intensity"]
    load = report["load"]
    form_label = load.get("form_label")
    if form_label:
        form_label = _label(_FORM_LABELS, lang, form_label)
    lines = [
        f"# {s['title']} — {_athlete(report, lang)}",
        "",
        s["md_meta"].format(range=report["range"], date=report["generated"]),
        "",
        f"## {s['summary']}",
        "",
        s["md_runs"].format(runs=report["runs"]),
        s["md_distance"].format(distance=report["distance"]),
        s["md_moving"].format(moving=report["moving"]),
        s["md_elevation"].format(elevation=report["elevation"]),
        "",
        f"## {s['load']}",
        "",
        s["md_chronic"].format(
            value=load["chronic"] if load["chronic"] is not None else "—"
        ),
        s["md_acute"].format(value=load["acute"] if load["acute"] is not None else "—"),
        s["md_form"].format(
            value=load["form"] if load["form"] is not None else "—",
            label=f" ({form_label})" if form_label else "",
        ),
        "",
        f"## {s['intensity']}",
        "",
        s["md_easy"].format(
            value=intensity["easy"] if intensity["easy"] is not None else "—"
        ),
        s["md_moderate"].format(
            value=intensity["moderate"] if intensity["moderate"] is not None else "—"
        ),
        s["md_hard"].format(
            value=intensity["hard"] if intensity["hard"] is not None else "—"
        ),
        s["md_target"],
        "",
        f"## {s['injury_watch']}",
        "",
        *_injury_lines(report["injuries"], lang),
        "",
        f"## {s['recent_strength']}",
        "",
    ]
    sessions = report["sessions"]
    if not sessions:
        lines.append(s["no_sessions"])
    for session in sessions[:10]:
        exercises = ", ".join(e.get("name", "") for e in session.get("exercises") or [])
        title = session.get("title") or _label(
            _KIND_LABELS, lang, session.get("kind") or ""
        )
        line = (
            f"- {session.get('date')} · {title}"
            f" · RPE {session.get('rpe') if session.get('rpe') is not None else '—'}"
        )
        if exercises:
            line += f" · {exercises}"
        lines.append(line)
    lines += ["", f"## {s['shoes']}", ""]
    if not report["shoes"]:
        lines.append(s["no_shoes"])
    for shoe in report["shoes"]:
        lines.append(
            f"- {shoe.get('name')}: {round(_shoe_km(shoe))}"
            f" / {round(shoe.get('threshold_km', 0))} km"
        )
    lines += [
        "",
        "---",
        "",
        s["footer"],
        "",
    ]
    return "\n".join(lines)


def html(report: dict, lang: str = "en") -> str:
    """Render the report as a self-contained, print-styled HTML page."""
    lang = resolve_lang(lang)
    s = _s(lang)
    intensity = report["intensity"]
    load = report["load"]
    form_label = load.get("form_label")
    if form_label:
        form_label = _label(_FORM_LABELS, lang, form_label)
    rows = "".join(
        f"<tr><td>{escape(session.get('date', ''))}</td>"
        f"<td>{escape(str(session.get('title') or _label(_KIND_LABELS, lang, session.get('kind') or '') or ''))}</td>"
        f"<td>{session.get('rpe') if session.get('rpe') is not None else '—'}</td>"
        f"<td>{escape(', '.join(e.get('name', '') for e in session.get('exercises') or []))}</td></tr>"
        for session in report["sessions"][:15]
    )
    injury_html = "".join(
        f"<li>{escape(line.lstrip('- ').strip())}</li>"
        for line in _injury_lines(report["injuries"], lang)
    )
    shoe_html = "".join(
        f"<li>{escape(shoe.get('name', ''))} — "
        f"{round(_shoe_km(shoe))} / "
        f"{round(shoe.get('threshold_km', 0))} km</li>"
        for shoe in report["shoes"]
    )
    form_suffix = f" ({escape(str(form_label))})" if form_label else ""
    return f"""<!DOCTYPE html>
<html lang="{lang}">
<head>
<meta charset="utf-8">
<title>{escape(s["title"])} — {escape(_athlete(report, lang))}</title>
<style>
  :root {{ color-scheme: light; }}
  body {{ font-family: -apple-system, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
         color: #1f2937; margin: 32px auto; max-width: 780px; padding: 0 20px; line-height: 1.5; }}
  h1 {{ font-size: 22px; margin: 0 0 4px; }}
  h2 {{ font-size: 15px; margin: 26px 0 8px; text-transform: uppercase;
        letter-spacing: .04em; color: #4b5563; border-bottom: 1px solid #e5e7eb; padding-bottom: 4px; }}
  .meta {{ color: #6b7280; font-size: 13px; margin-bottom: 20px; }}
  .grid {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 12px; }}
  .card {{ border: 1px solid #e5e7eb; border-radius: 8px; padding: 10px 12px; }}
  .card b {{ display: block; font-size: 18px; }}
  .card span {{ font-size: 11px; color: #6b7280; text-transform: uppercase; letter-spacing: .04em; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 13px; }}
  th, td {{ text-align: left; padding: 6px 8px; border-bottom: 1px solid #e5e7eb; }}
  ul {{ padding-left: 18px; font-size: 13px; }}
  .actions {{ margin-bottom: 24px; }}
  button {{ font: inherit; padding: 8px 14px; border-radius: 8px; border: 1px solid #9a3412;
            background: #c2410c; color: #fff; cursor: pointer; }}
  .note {{ font-size: 12px; color: #6b7280; margin-top: 28px; border-top: 1px solid #e5e7eb; padding-top: 10px; }}
  @media print {{
    .actions {{ display: none; }}
    body {{ margin: 0; max-width: none; }}
    h2 {{ break-after: avoid; }}
    table {{ break-inside: auto; }}
    tr {{ break-inside: avoid; }}
  }}
</style>
</head>
<body>
  <div class="actions"><button onclick="window.print()">{escape(s["print_button"])}</button></div>
  <h1>{escape(s["title"])} — {escape(_athlete(report, lang))}</h1>
  <div class="meta">{escape(s["meta"].format(range=report["range"], date=report["generated"]))}</div>

  <h2>{escape(s["summary"])}</h2>
  <div class="grid">
    <div class="card"><b>{report["runs"]}</b><span>{escape(s["runs"])}</span></div>
    <div class="card"><b>{escape(report["distance"])}</b><span>{escape(s["distance"])}</span></div>
    <div class="card"><b>{escape(report["moving"])}</b><span>{escape(s["moving"])}</span></div>
    <div class="card"><b>{escape(report["elevation"])}</b><span>{escape(s["elevation"])}</span></div>
  </div>

  <h2>{escape(s["load"])}</h2>
  <ul>
    <li>{escape(s["md_chronic"].lstrip("- ").format(value=load["chronic"] if load["chronic"] is not None else "—"))}</li>
    <li>{escape(s["md_acute"].lstrip("- ").format(value=load["acute"] if load["acute"] is not None else "—"))}</li>
    <li>{escape(s["md_form"].lstrip("- ").format(value=load["form"] if load["form"] is not None else "—", label=form_suffix))}</li>
  </ul>

  <h2>{escape(s["intensity"])}</h2>
  <ul>
    <li>{escape(s["easy"])}: {intensity["easy"] if intensity["easy"] is not None else "—"}%</li>
    <li>{escape(s["moderate"])}: {intensity["moderate"] if intensity["moderate"] is not None else "—"}%</li>
    <li>{escape(s["hard"])}: {intensity["hard"] if intensity["hard"] is not None else "—"}%</li>
    <li>{escape(s["md_target"].lstrip("- "))}</li>
  </ul>

  <h2>{escape(s["injury_watch"])}</h2>
  <ul>{injury_html}</ul>

  <h2>{escape(s["recent_strength"])}</h2>
  <table>
    <thead><tr><th>{escape(s["table_date"])}</th><th>{escape(s["table_session"])}</th><th>{escape(s["table_rpe"])}</th><th>{escape(s["table_exercises"])}</th></tr></thead>
    <tbody>{rows or f'<tr><td colspan="4">{escape(s["no_sessions"])}</td></tr>'}</tbody>
  </table>

  <h2>{escape(s["shoes"])}</h2>
  <ul>{shoe_html or f"<li>{escape(s['no_shoes'])}</li>"}</ul>

  <p class="note">{escape(s["html_footer"])}</p>
</body>
</html>"""
