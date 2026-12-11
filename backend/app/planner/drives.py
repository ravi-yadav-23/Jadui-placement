"""Drives and online assessments: "TCS NQT on 14 Jan", "Amazon OA on 3 Feb". The plan works back from each date.

  format      what the round is like, from the company (TCS -> service-company test, Amazon -> coding OA) and your
              targets; interviews are their own format
  prep tasks  timed practice in that format on days -21, -14, -10, -7, -4 and -2, and light revision the day before
  boost       the subjects the round tests get twice their share in the 3 weeks before it
  calendar    nothing else is planned on the day itself, and at most an hour the day before (capacity.day_minutes)

Formats describe the usual shape of these rounds, not a specific company's current paper: companies change their
tests, so the practice says "about" and the student should check the official page.
"""

from __future__ import annotations

from datetime import date, timedelta

from app.planner.schemas import Drive, PlannerProfile
from app.planner.selection import COMPANY_KINDS, company_types

PREP_DAYS = (21, 14, 10, 7, 4, 2)    # timed practice this many days before
BOOST_DAYS = 21
EVE_MINUTES = 30                     # light revision the day before

FORMATS: dict[str, dict] = {
    "service_test": {
        "label": "Service-company test",
        "about": "usually aptitude (quant, logical, verbal), pseudo-code questions and one or two coding problems",
        "practice": ("Timed practice for {company}: 40 min aptitude (quant, logical, verbal), then one coding "
                     "problem in 30 min", 75, "aptitude", {}),
        "revise": "aptitude formulas and shortcuts, and your notes",
        "boost": {"aptitude"},
    },
    "product_oa": {
        "label": "Coding OA",
        "about": "usually two or three coding problems in 60-90 minutes",
        "practice": ("Timed OA practice for {company}: two problems in 70 minutes, no hints, then read the "
                     "editorials", 90, "dsa", {}),
        "revise": "your pattern notes and two problems you solved before",
        "boost": {"dsa"},
    },
    "core_test": {
        "label": "Core-company test",
        "about": "usually aptitude plus technical questions from your branch",
        "practice": ("Timed practice for {company}: 30 min aptitude, then 30 min of {branch} technical "
                     "questions", 60, "core", {}),
        "revise": "your branch formulas and the core topics you finished",
        "boost": {"core", "aptitude"},
    },
    "interview": {
        "label": "Interview",
        "about": "technical and HR questions about your resume, projects and basics",
        "practice": ("Mock interview to prepare for {company}", 45, "practice", {"interview": {"track": "mixed"}}),
        "revise": "your introduction, project stories and STAR stories",
        "boost": {"practice"},
    },
}
BRANCH_LABELS = {"ece": "ECE", "eee": "EEE"}


def drive_format(drive: Drive, profile: PlannerProfile) -> str:
    if drive.round == "interview":
        return "interview"
    name = f" {drive.company.lower()} "
    for kind, names in COMPANY_KINDS.items():
        if any(f" {n} " in name for n in names):
            return "service_test" if kind == "service" else "product_oa"
    types = company_types(profile)
    if "core" in types:
        return "core_test"
    return "service_test" if types == ["service"] else "product_oa"


def upcoming(profile: PlannerProfile, start: date) -> list[Drive]:
    return sorted((d for d in profile.drives if d.date >= start), key=lambda d: d.date)


def prep_tasks(profile: PlannerProfile, start: date, end: date) -> dict[date, list[tuple]]:
    """Fixed tasks per day: (kind, subject, title, minutes, details)."""
    out: dict[date, list[tuple]] = {}
    branch = BRANCH_LABELS.get(profile.branch or "", "branch")
    for drive in upcoming(profile, start):
        fmt = FORMATS[drive_format(drive, profile)]
        title, minutes, subject, extra = fmt["practice"]
        tag = {"drive": {"company": drive.company, "date": drive.date.isoformat()}}
        for days in PREP_DAYS:
            day = drive.date - timedelta(days=days)
            if start <= day <= end:
                kind = "mock" if extra.get("interview") else "practice"
                out.setdefault(day, []).append((kind, subject, title.format(company=drive.company, branch=branch),
                                                minutes, {**extra, **tag}))
        eve = drive.date - timedelta(days=1)
        if start <= eve <= end:
            out.setdefault(eve, []).append((
                "learn", subject, f"Tomorrow: {drive.company} {fmt['label'].lower()}. Light revision only",
                EVE_MINUTES, {**tag, "how": f"Go over {fmt['revise']} for half an hour, then rest. Check the time, "
                                            "place and login details tonight."}))
    return out


def boosts(profile: PlannerProfile, start: date) -> list[tuple[date, date, set]]:
    return [(d.date - timedelta(days=BOOST_DAYS), d.date, FORMATS[drive_format(d, profile)]["boost"])
            for d in upcoming(profile, start)]


def drive_view(profile: PlannerProfile, today: date) -> list[dict]:
    """Upcoming drives for the planner page, with their format."""
    out = []
    for drive in upcoming(profile, today):
        key = drive_format(drive, profile)
        out.append({**drive.model_dump(mode="json"), "format": key, "format_label": FORMATS[key]["label"],
                    "about": FORMATS[key]["about"], "days_left": (drive.date - today).days})
    return out
