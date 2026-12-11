"""HTTP routes for the planner (mounted at /api/v2). Thin: parse, call service.py, return."""

from datetime import date

from fastapi import APIRouter, BackgroundTasks, Depends, Request, Response

from app.core.auth import CurrentUser, get_current_user
from app.core.db import Database, get_db
from app.planner import service, summary
from app.planner.builder import BuiltPlan
from app.planner.schemas import (
    BusyUpdate,
    CalendarLink,
    CalendarSettings,
    CatchUpModeRequest,
    CheckinRequest,
    DrivesUpdate,
    PlanAdjust,
    PlanDetail,
    PlannerOverview,
    PlannerProfile,
    PlanPreview,
    ProfileResponse,
    TaskFeedback,
    TaskMove,
    TaskOut,
    TaskUpdate,
    TopicPriorityUpdate,
)

router = APIRouter(tags=["planner-v2"])


def _preview(built: BuiltPlan) -> dict:
    weeks = max((built.target - built.start).days + 1, 1) / 7
    return {"start_date": built.start, "target_date": built.target, "weeks": round(weeks, 1),
            "hours_per_week": round(built.usable_minutes / 60 / weeks, 1), "allocation": built.allocation,
            "feasibility": built.feasibility, "roadmap": built.schedule.roadmap}


@router.get("/planner/profile", response_model=ProfileResponse)
def get_profile(user: CurrentUser = Depends(get_current_user), db: Database = Depends(get_db)):
    """Saved answers (if any) plus suggestions from your resume, gaps and mock interviews."""
    return service.get_profile(db, user.id)


@router.put("/planner/profile", response_model=PlannerProfile)
def save_profile(profile: PlannerProfile, user: CurrentUser = Depends(get_current_user),
                 db: Database = Depends(get_db)):
    return service.save_profile(db, user.id, profile)


@router.post("/plans/preview", response_model=PlanPreview)
def preview(profile: PlannerProfile, user: CurrentUser = Depends(get_current_user), db: Database = Depends(get_db)):
    """What the plan would look like (fits or not, subject mix, phases) without saving anything."""
    return _preview(service.preview(db, user.id, profile))


@router.post("/plans", status_code=201, response_model=PlanDetail)
def create_plan(profile: PlannerProfile, background: BackgroundTasks,
                user: CurrentUser = Depends(get_current_user), db: Database = Depends(get_db)):
    """Built by code from the syllabus, instantly. The AI tailoring runs right after, in the background; the
    response's `tailoring.status` is "pending" until it lands (poll GET /plans/current)."""
    service.create_plan(db, user.id, profile)
    background.add_task(service.tailor_plan, db, user.id, service.current_plan(db, user.id)["id"])
    return service.current_view(db, user.id)


@router.put("/plans/current", response_model=PlanDetail)
def update_plan(profile: PlannerProfile, user: CurrentUser = Depends(get_current_user), db: Database = Depends(get_db)):
    """New answers for the SAME plan: progress, finished topics and past tasks are kept; the coming days re-plan.
    (POST /plans starts a fresh plan instead.)"""
    service.update_plan(db, user.id, profile)
    return service.current_view(db, user.id)


@router.patch("/plans/current", response_model=PlanDetail)
def adjust_plan(change: PlanAdjust, user: CurrentUser = Depends(get_current_user), db: Database = Depends(get_db)):
    """One-click changes: move the target date, or study more each day. Progress is kept."""
    service.adjust_plan(db, user.id, change)
    return service.current_view(db, user.id)


@router.post("/plans/current/fit/seen", response_model=PlanDetail)
def fit_seen(user: CurrentUser = Depends(get_current_user), db: Database = Depends(get_db)):
    """"Leave them out": accept what doesn't fit; asked again only if that changes."""
    service.acknowledge_fit(db, user.id)
    return service.current_view(db, user.id)


@router.post("/plans/current/catch-up/drop", response_model=PlanDetail)
def drop_missed(user: CurrentUser = Depends(get_current_user), db: Database = Depends(get_db)):
    """Drop every missed task the catch-up card shows: their work isn't moved to later days any more."""
    service.drop_tasks(db, user.id)
    return service.current_view(db, user.id)


@router.get("/plans/current", response_model=PlanDetail)
def current(user: CurrentUser = Depends(get_current_user), db: Database = Depends(get_db)):
    """The plan with progress, this week's tasks (`upcoming_tasks`) and new gaps; re-planned first if needed."""
    return service.current_view(db, user.id)


@router.get("/plans/current/tasks", response_model=list[TaskOut])
def tasks(start: date | None = None, end: date | None = None,
          user: CurrentUser = Depends(get_current_user), db: Database = Depends(get_db)):
    row = db.find_one_with("plans", user.id, ("plan_tasks",), "plan_id", status="active")   # one round trip
    if row is None:
        raise service.NO_PLAN
    return service._window(row["plan_tasks"], start, end)


@router.post("/plans/current/replan", response_model=PlanDetail)
def replan(user: CurrentUser = Depends(get_current_user), db: Database = Depends(get_db)):
    return service.current_view(db, user.id, force_refresh=True)


@router.post("/plans/current/day-off", response_model=PlanDetail)
def day_off(user: CurrentUser = Depends(get_current_user), db: Database = Depends(get_db)):
    """"I can't study today": today's open tasks move to the coming days."""
    service.day_off(db, user.id)
    return service.current_view(db, user.id)


@router.put("/plans/current/busy", response_model=PlanDetail)
def set_breaks(body: BusyUpdate, user: CurrentUser = Depends(get_current_user), db: Database = Depends(get_db)):
    """Upcoming breaks (exams, travel): nothing is planned on those days; the work moves around them."""
    service.set_breaks(db, user.id, body.busy)
    return service.current_view(db, user.id)


@router.post("/plans/current/catch-up/seen", response_model=PlanDetail)
def catch_up_seen(user: CurrentUser = Depends(get_current_user), db: Database = Depends(get_db)):
    """Hide the "you missed ..." card until something else is missed."""
    service.acknowledge_catch_up(db, user.id)
    return service.current_view(db, user.id)


@router.post("/plans/current/changes/seen", response_model=PlanDetail)
def changes_seen(user: CurrentUser = Depends(get_current_user), db: Database = Depends(get_db)):
    """Hide the "your plan changed" card until the next change."""
    service.acknowledge_changes(db, user.id)
    return service.current_view(db, user.id)


@router.post("/plans/current/catch-up-mode", response_model=PlanDetail)
def catch_up_mode(body: CatchUpModeRequest, user: CurrentUser = Depends(get_current_user),
                  db: Database = Depends(get_db)):
    """Turn the catch-up week on (no new topics for 7 days; reviews and unfinished work first) or off."""
    service.set_catch_up_mode(db, user.id, body.on)
    return service.current_view(db, user.id)


@router.post("/plans/current/topics/{topic_id}/drop", response_model=PlanDetail)
def drop_topic(topic_id: str, user: CurrentUser = Depends(get_current_user), db: Database = Depends(get_db)):
    """Remove a topic from the plan for good; the coming days re-plan."""
    service.drop_topic(db, user.id, topic_id)
    return service.current_view(db, user.id)


@router.patch("/plans/current/topics/{topic_id}", response_model=PlanDetail)
def set_topic_priority(topic_id: str, body: TopicPriorityUpdate, user: CurrentUser = Depends(get_current_user),
                       db: Database = Depends(get_db)):
    """Make a topic a must / should / nice; the coming days re-plan."""
    service.set_topic_priority(db, user.id, topic_id, body.priority)
    return service.current_view(db, user.id)


@router.post("/plans/current/checkins", response_model=PlanDetail)
def checkin(request: CheckinRequest, user: CurrentUser = Depends(get_current_user), db: Database = Depends(get_db)):
    service.checkin(db, user.id, request)
    return service.current_view(db, user.id)


@router.patch("/tasks/{task_id}", response_model=TaskOut)
def update_task(task_id: str, change: TaskUpdate, user: CurrentUser = Depends(get_current_user),
                db: Database = Depends(get_db)):
    return service.update_task(db, user.id, task_id, change)


@router.post("/tasks/{task_id}/feedback", response_model=TaskOut)
def task_feedback(task_id: str, body: TaskFeedback, user: CurrentUser = Depends(get_current_user),
                  db: Database = Depends(get_db)):
    """After ticking: how long it really took and how it felt. The plan learns your pace from it."""
    return service.task_feedback(db, user.id, task_id, body)


@router.post("/tasks/{task_id}/drop", response_model=PlanDetail)
def drop_task(task_id: str, user: CurrentUser = Depends(get_current_user), db: Database = Depends(get_db)):
    """Drop this task's work from the plan (it won't come back); the coming days re-plan."""
    service.drop_tasks(db, user.id, [task_id])
    return service.current_view(db, user.id)


@router.post("/tasks/{task_id}/move", response_model=TaskOut)
def move_task(task_id: str, move: TaskMove, user: CurrentUser = Depends(get_current_user),
              db: Database = Depends(get_db)):
    return service.move_task(db, user.id, task_id, move.date)


@router.get("/planner/summary", response_model=PlannerOverview)
def planner_summary(user: CurrentUser = Depends(get_current_user), db: Database = Depends(get_db)):
    """Today's tasks, this week's progress, streak and next milestone, for the dashboard and coach."""
    return summary.overview(db, user.id)


@router.put("/plans/current/drives", response_model=PlanDetail)
def set_drives(body: DrivesUpdate, user: CurrentUser = Depends(get_current_user), db: Database = Depends(get_db)):
    """Your upcoming drives / OAs / interviews: the plan works back from each date."""
    service.set_drives(db, user.id, body.drives)
    return service.current_view(db, user.id)


def _base_url(request: Request) -> str:
    """This API's public address (behind Render's proxy the request itself says http)."""
    proto = request.headers.get("x-forwarded-proto", request.url.scheme).split(",")[0].strip()
    host = request.headers.get("x-forwarded-host", request.headers.get("host", request.url.netloc))
    return f"{proto}://{host}"


@router.get("/planner/calendar", response_model=CalendarLink)
def calendar_link(request: Request, user: CurrentUser = Depends(get_current_user), db: Database = Depends(get_db)):
    """Your private calendar feed link (subscribe once; the blocks move when the plan moves)."""
    return service.calendar_link(db, user.id, _base_url(request))


@router.put("/planner/calendar", response_model=CalendarLink)
def calendar_settings(body: CalendarSettings, request: Request, user: CurrentUser = Depends(get_current_user),
                      db: Database = Depends(get_db)):
    service.set_calendar(db, user.id, reminder_time=body.reminder_time)
    return service.calendar_link(db, user.id, _base_url(request))


@router.post("/planner/calendar/reset", response_model=CalendarLink)
def calendar_reset(request: Request, user: CurrentUser = Depends(get_current_user), db: Database = Depends(get_db)):
    """A new link: the old one stops working (if you shared it by mistake)."""
    service.set_calendar(db, user.id, new_link=True)
    return service.calendar_link(db, user.id, _base_url(request))


@router.get("/calendar/{token}.ics", include_in_schema=False)
def calendar_feed(token: str, db: Database = Depends(get_db)):
    """The feed itself. No login: calendar apps can't sign in, so the signed token in the link is the key."""
    return Response(service.calendar_ics(db, token), media_type="text/calendar; charset=utf-8",
                    headers={"Cache-Control": "private, max-age=900"})
