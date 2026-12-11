"""A private calendar feed (iCalendar) of your study plan: subscribe once and the blocks move when the plan moves.

    GET /api/v2/calendar/<token>.ics     no login: the token in the link is the key (keep the link private)

Each study day becomes one block at your reminder time ("Study: 3 tasks, 1 h 40 min", the tasks in the notes),
with an alert when it starts; each drive / OA is an all-day event. The feed covers the last week and the days
the planner has already laid out (about two weeks ahead), which is what a re-plan can change.

The token is "<user id>.<version>.<signature>": signed with a server key, so it can't be guessed or changed, and
"new link" bumps the version, which turns the old link off. No extra secret or database column is needed.
"""

from __future__ import annotations

import hashlib
import hmac
from datetime import date, datetime, timedelta

from app.core.config import settings
from app.planner.schemas import PlannerProfile

STUDY_TIME_DEFAULTS = {"morning": "07:00", "afternoon": "14:00", "evening": "19:00", "night": "21:30"}
PAST_DAYS = 7
PRODID = "-//Jadui Placement//Study planner//EN"


def _key() -> bytes:
    secret = settings.SUPABASE_SERVICE_ROLE_KEY or settings.SUPABASE_JWT_SECRET or "local-calendar-secret"
    return hmac.new(secret.encode(), b"jadui-calendar-feed-v1", hashlib.sha256).digest()


def _signature(user_id: str, version: int) -> str:
    return hmac.new(_key(), f"{user_id}.{version}".encode(), hashlib.sha256).hexdigest()[:32]


def token(user_id: str, version: int) -> str:
    return f"{user_id}.{version}.{_signature(user_id, version)}"


def parse(value: str) -> tuple[str, int] | None:
    """(user id, version) if the token is genuine, else None."""
    try:
        user_id, version, signature = value.rsplit(".", 2)
        number = int(version)
    except ValueError:
        return None
    if not hmac.compare_digest(signature, _signature(user_id, number)):
        return None
    return user_id, number


def calendar_settings(plan: dict) -> dict:
    return plan["settings"].get("calendar") or {}


def reminder_time(plan: dict) -> str:
    profile = PlannerProfile.model_validate(plan["profile_snapshot"])
    return calendar_settings(plan).get("reminder_time") or STUDY_TIME_DEFAULTS[profile.study_time]


# ---------- iCalendar text ----------

def _escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def _fold(line: str) -> list[str]:
    """Lines longer than 75 bytes continue on the next line after a space (RFC 5545 3.1), never mid-character."""
    out, current = [], ""
    for ch in line:
        limit = 75 if not out else 74
        if len((current + ch).encode()) > limit:
            out.append(current)
            current = ch
        else:
            current += ch
    out.append(current)
    return [out[0], *(" " + part for part in out[1:])]


def _minutes(total: int) -> str:
    hours, minutes = divmod(total, 60)
    return f"{hours} h {minutes} min" if hours and minutes else f"{hours} h" if hours else f"{minutes} min"


def ics(plan: dict, tasks: list[dict], today: date, stamp: datetime) -> str:
    profile = PlannerProfile.model_validate(plan["profile_snapshot"])
    hour, minute = (int(x) for x in reminder_time(plan).split(":"))
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", f"PRODID:{PRODID}", "CALSCALE:GREGORIAN", "METHOD:PUBLISH",
             "X-WR-CALNAME:Study plan (Jadui Placement)", "X-WR-TIMEZONE:Asia/Kolkata",
             "REFRESH-INTERVAL;VALUE=DURATION:PT6H", "X-PUBLISHED-TTL:PT6H",
             "BEGIN:VTIMEZONE", "TZID:Asia/Kolkata", "BEGIN:STANDARD", "DTSTART:19700101T000000",
             "TZOFFSETFROM:+0530", "TZOFFSETTO:+0530", "TZNAME:IST", "END:STANDARD", "END:VTIMEZONE"]
    stamp_text = stamp.strftime("%Y%m%dT%H%M%SZ")
    by_day: dict[str, list[dict]] = {}
    for task in tasks:
        day = str(task["date"])[:10]
        if day >= (today - timedelta(days=PAST_DAYS)).isoformat() and not task["details"].get("dropped") \
                and not task["details"].get("set_aside"):
            by_day.setdefault(day, []).append(task)
    for day, items in sorted(by_day.items()):
        items = sorted(items, key=lambda t: t["position"])
        total = sum(t["minutes"] for t in items)
        done = sum(1 for t in items if t["status"] == "done")
        start = date.fromisoformat(day).strftime("%Y%m%d") + f"T{hour:02d}{minute:02d}00"
        summary = f"Study: {len(items)} task{'s' if len(items) != 1 else ''}, {_minutes(total)}"
        if done == len(items):
            summary = f"Done: {summary[7:]}"
        notes = "\n".join(f"{'[x]' if t['status'] == 'done' else '[ ]'} {t['title']} ({_minutes(t['minutes'])})"
                          for t in items) + f"\n\nOpen your planner: {settings.APP_URL}/dashboard/planner"
        lines += ["BEGIN:VEVENT", f"UID:study-{day}-{plan['id']}@jadui-placement", f"DTSTAMP:{stamp_text}",
                  f"DTSTART;TZID=Asia/Kolkata:{start}", f"DURATION:PT{max(total, 15)}M",
                  f"SUMMARY:{_escape(summary)}", f"DESCRIPTION:{_escape(notes)}", "TRANSP:OPAQUE"]
        if day >= today.isoformat() and done < len(items):
            lines += ["BEGIN:VALARM", "ACTION:DISPLAY", f"DESCRIPTION:{_escape(summary)}", "TRIGGER:PT0M",
                      "END:VALARM"]
        lines.append("END:VEVENT")
    for drive in profile.drives:
        day = drive.date.strftime("%Y%m%d")
        what = "interview" if drive.round == "interview" else "online test"
        key = hashlib.sha256(drive.company.lower().encode()).hexdigest()[:10]
        lines += ["BEGIN:VEVENT", f"UID:drive-{drive.date.isoformat()}-{key}-{plan['id']}@jadui-placement",
                  f"DTSTAMP:{stamp_text}", f"DTSTART;VALUE=DATE:{day}",
                  f"DTEND;VALUE=DATE:{(drive.date + timedelta(days=1)).strftime('%Y%m%d')}",
                  f"SUMMARY:{_escape(f'{drive.company} {what}')}", "TRANSP:TRANSPARENT", "END:VEVENT"]
    lines.append("END:VCALENDAR")
    return "\r\n".join(part for line in lines for part in _fold(line)) + "\r\n"
