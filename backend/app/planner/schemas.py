"""Every data shape used by the planner: the questionnaire, plan pieces, LLM contracts and API models."""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, Field, model_validator

Level = Literal["entry", "mid", "senior"]
CompanyType = Literal["service", "product", "top_product", "core"]   # core: ECE/EEE core-engineering companies
Branch = Literal["cse", "it", "ece", "eee", "mech", "civil", "other"]
RatingKey = Literal["dsa", "os", "dbms", "cn", "oop", "system_design", "aptitude"]
Weekday = Literal["none", "mon", "tue", "wed", "thu", "fri", "sat", "sun"]
# What usually gets in the way of studying (each one changes the plan a little; see selection.py / builder.py)
Blocker = Literal["irregular_schedule", "motivation", "dont_know_what", "stuck_on_problems", "forgetting",
                  "distractions"]
Worry = Literal["dsa", "cs", "design", "aptitude", "communication", "projects"]
# Coding sites you practise on (DSA tasks link to the matching problem list on them)
Platform = Literal["leetcode", "gfg", "codeforces", "codechef", "hackerrank", "code360"]
# Kinds of coding problems you've solved the most (those topics get less time and skip their easiest problems)
DsaArea = Literal["arrays", "search_sort", "lists_stacks", "recursion", "trees", "graphs", "greedy", "dp", "math"]
ProblemLevel = Literal["easy", "easy_medium", "medium", "medium_hard"]
# What worries you about projects (each one gives the matching project step more time or a different shape)
ProjectWorry = Literal["idea", "finishing", "original", "explaining", "deploying", "testing", "git", "resume"]


# ---------- Questionnaire ----------

class BusyRange(BaseModel):
    start: date
    end: date
    label: str | None = Field(None, max_length=60)

    @model_validator(mode="after")
    def _ordered(self):
        if self.end < self.start:
            raise ValueError("A busy range must end on or after its start date")
        return self


class Drive(BaseModel):
    """A placement drive, online assessment or interview on a known date: the plan works back from it."""
    company: str = Field(min_length=1, max_length=40)
    date: date
    round: Literal["test", "interview"] = "test"


class PlannerProfile(BaseModel):
    """The answers to the five-step questionnaire. Conditional fields are checked in `_conditional`."""
    # Step 1: about you
    status: Literal["student", "graduate", "professional"]
    degree: Literal["btech", "bca", "mca", "mtech", "bsc", "other"] | None = None
    branch: Branch | None = None                                 # engineering branch (core track: ECE / EEE)
    year: int | None = Field(None, ge=1, le=5)                  # students only
    graduation: str | None = Field(None, pattern=r"^\d{4}-\d{2}$")  # "2028-06"
    goal: Literal["internship", "placement"] | None = None      # students only
    experience_years: float | None = Field(None, ge=0, le=15)   # professionals only
    current_role: str | None = Field(None, max_length=80)
    stack: list[str] = Field(default_factory=list, max_length=20)
    # Step 2: target
    target_role: Literal["sde", "backend", "frontend", "fullstack", "data"] = "sde"
    target_level: Level = "entry"                                # used for professionals only
    company_types: list[CompanyType] = Field(min_length=1)
    target_date: date | None = None
    # Step 3: time
    weekday_hours: float = Field(ge=0, le=8)
    weekend_hours: float = Field(ge=0, le=10)
    rest_day: Weekday = "none"
    busy: list[BusyRange] = Field(default_factory=list, max_length=20)
    drives: list[Drive] = Field(default_factory=list, max_length=10)   # drives / OAs / interviews with dates
    study_time: Literal["morning", "afternoon", "evening", "night"] = "evening"
    # How you study (defaults keep plans made before these questions existed valid)
    session_minutes: Literal[30, 45, 60, 90] = 60                # longest sitting before you need a break
    learn_by: Literal["video", "reading", "doing"] = "video"      # which resource we open first
    blockers: list[Blocker] = Field(default_factory=list, max_length=6)
    # Step 4: skills
    language: Literal["cpp", "java", "python", "javascript", "go"] = "python"
    language_comfort: int = Field(2, ge=1, le=4)
    ratings: dict[RatingKey, int] = Field(default_factory=dict)  # 0 never studied ... 4 strong
    problems_solved: Literal["0", "lt50", "50_150", "150_300", "300_plus"] = "0"
    projects: int = Field(0, ge=0, le=3)                         # 3 means "3 or more"
    projects_deployed: bool = False
    project_worries: list[ProjectWorry] = Field(default_factory=list, max_length=8)
    platforms: list[Platform] = Field(default_factory=list, max_length=6)
    problem_level: ProblemLevel | None = None                    # the level you usually solve at
    strong_areas: list[DsaArea] = Field(default_factory=list, max_length=9)   # kinds you've solved the most
    interview_history: Literal["none", "oa_failed", "interview_failed", "offers"] = "none"
    worries: list[Worry] = Field(default_factory=list, max_length=6)   # the areas you worry about most
    target_companies: list[str] = Field(default_factory=list, max_length=6)
    # Step 5: what we already know
    include_gaps: list[str] = Field(default_factory=list, max_length=20)
    # 1 = answered before 2026-12-11, when language, study time and other answers came pre-filled (study time was
    # never asked); 2 = every answer was picked by you. The planner asks version-1 users to check their answers.
    questionnaire_version: int = Field(1, ge=1, le=9)

    @model_validator(mode="after")
    def _conditional(self):
        if self.status == "student" and (self.year is None or self.goal is None):
            raise ValueError("Students: tell us your year of study and whether you want an internship or placement")
        if self.status == "professional" and self.experience_years is None:
            raise ValueError("Professionals: tell us your years of experience")
        if self.weekday_hours * 5 + self.weekend_hours * 2 < 1:
            raise ValueError("Plan at least one hour per week")
        if any(not 0 <= v <= 4 for v in self.ratings.values()):
            raise ValueError("Ratings go from 0 (never studied) to 4 (strong)")
        self.target_companies = [c.strip()[:40] for c in self.target_companies if c.strip()]
        if "core" in self.company_types and self.branch not in ("ece", "eee"):
            raise ValueError("The core-company track covers ECE and EEE: choose your branch, or untick core companies")
        self.blockers = list(dict.fromkeys(self.blockers))
        self.worries = list(dict.fromkeys(self.worries))
        self.project_worries = list(dict.fromkeys(self.project_worries))
        self.platforms = list(dict.fromkeys(self.platforms))
        self.strong_areas = list(dict.fromkeys(self.strong_areas))
        return self

    @property
    def level(self) -> Level:
        """Students and graduates prepare for entry-level roles; professionals choose."""
        return self.target_level if self.status == "professional" else "entry"


class ProfileSuggestions(BaseModel):
    """Pre-filled from the other pillars, for the user to confirm."""
    resume_title: str | None = None
    projects: int | None = None
    stack: list[str] = Field(default_factory=list)
    gaps: list[str] = Field(default_factory=list)
    interview_topics: dict[str, int] = Field(default_factory=dict)   # e.g. {"os": 45}
    ratings: dict[str, int] = Field(default_factory=dict)            # suggested from interview scores


class ProfileResponse(BaseModel):
    profile: PlannerProfile | None
    suggestions: ProfileSuggestions


# ---------- Plan pieces ----------

class PlanTopic(BaseModel):
    """One topic in a plan, with its progress. Stored as a plan_topics row."""
    topic_id: str
    subject: str
    title: str
    priority: Literal["must", "should", "nice"]
    source: Literal["curriculum", "resume_gap", "interview_gap", "checkpoint"] = "curriculum"
    position: int
    planned_minutes: int
    learn_minutes: int = 0
    prerequisites: list[str] = Field(default_factory=list)
    details: dict = Field(default_factory=dict)
    done_minutes: int = 0
    status: Literal["planned", "in_progress", "done", "cut"] = "planned"
    learned_on: date | None = None
    review_stage: int = 0


class SubjectAllocation(BaseModel):
    subject: str
    label: str
    weight: int                    # % of study time
    planned_minutes: int
    done_minutes: int = 0


class Feasibility(BaseModel):
    fits: bool                     # everything selected fits in the time you have
    must_covered: bool             # at least every must-have topic fits
    demand_minutes: int
    capacity_minutes: int
    cut: list[str] = Field(default_factory=list)       # titles of topics left out
    suggestion: str | None = None
    on_track: bool = True          # updated as the plan rolls forward
    # Ways to make everything fit, offered as one-click choices instead of silently leaving topics out
    must_left: list[str] = Field(default_factory=list)   # must-have topics that don't fit before the target date
    extra_minutes_per_day: int | None = None             # add this much a day ...
    later_target: date | None = None                     # ... or move the target date to this day


class Phase(BaseModel):
    name: str
    start: date
    end: date


class WeekMilestone(BaseModel):
    week_start: date
    phase: str
    minutes: int
    subjects: dict[str, int]       # minutes per subject that week
    finishes: list[str]            # topics completed that week


class Roadmap(BaseModel):
    phases: list[Phase]
    weeks: list[WeekMilestone]


class PhaseText(BaseModel):
    name: str
    text: str


class RoadmapSummary(BaseModel):
    overview: str
    phases: list[PhaseText] = Field(default_factory=list)
    source: Literal["ai", "template"] = "template"


class ProjectIdea(BaseModel):
    title: str = Field(description="Short project name")
    why: str = Field(description="One sentence: why this project fits the target role")
    tech: list[str] = Field(description="3-6 technologies")
    milestones: list[str] = Field(description="4-6 milestones, each a short action")


class TailorPick(BaseModel):
    id: str = Field(description="An id copied exactly from the catalog")
    reason: str = Field(description="One short sentence, max 25 words")


class ReviewPick(TailorPick):
    evidence: str = Field(description="The resume skill or project, copied exactly from resume_facts, that shows it")


class TailorDraft(BaseModel):
    """LLM contract for planner_tailor.v1: ONE call per plan that picks from the syllabus and explains the plan."""
    focus: list[TailorPick] = Field(default_factory=list, description="Subtopic ids to give extra time (max 12)")
    skip: list[TailorPick] = Field(default_factory=list,
                                   description="Subtopic ids of depth deep/extra that are low value here (max 10)")
    review_only: list[ReviewPick] = Field(default_factory=list,
                                          description="Subtopic ids the resume shows they already use (max 8)")
    add_topics: list[TailorPick] = Field(default_factory=list, description="Pool topic ids to add (max 3)")
    demand_notes: list[str] = Field(default_factory=list,
                                    description="Up to 4 short points on what hiring for this target asks for now")
    overview: str = Field(description="2-3 sentences explaining the plan, no digits")
    phases: list[PhaseText] = Field(default_factory=list)
    projects: list[ProjectIdea] = Field(default_factory=list)


class Tailoring(BaseModel):
    """What the tailoring step decided, after code checked it. Stored in plans.settings["tailoring"]."""
    focus: dict[str, str] = Field(default_factory=dict)      # "topic id/subtopic id" -> reason
    skip: dict[str, str] = Field(default_factory=dict)
    review: dict[str, str] = Field(default_factory=dict)
    add: dict[str, str] = Field(default_factory=dict)        # pool topic id -> reason
    demand: list[str] = Field(default_factory=list)
    searched: bool = False                                   # grounded in a web search
    model: str | None = None


class TailoredItem(BaseModel):
    title: str
    reason: str
    topic: str | None = None       # the topic a subtopic belongs to


class TailoringOut(BaseModel):
    """The "Tailored for you" card: every change the AI made to the syllabus, with its reason."""
    status: Literal["pending", "done", "unavailable"]
    focus: list[TailoredItem] = Field(default_factory=list)
    skipped: list[TailoredItem] = Field(default_factory=list)
    review: list[TailoredItem] = Field(default_factory=list)
    added: list[TailoredItem] = Field(default_factory=list)
    demand: list[str] = Field(default_factory=list)
    searched: bool = False


# ---------- API ----------

class PlanPreview(BaseModel):
    start_date: date
    target_date: date
    weeks: float
    hours_per_week: float          # usable hours (after the buffer)
    allocation: list[SubjectAllocation]
    feasibility: Feasibility
    roadmap: Roadmap


class TopicOut(BaseModel):
    topic_id: str
    subject: str
    title: str
    priority: str
    source: str
    planned_minutes: int
    done_minutes: int
    status: str
    hard: bool = False                  # you rated it hard: its first review comes sooner
    mastery: Literal["not_started", "learning", "familiar", "proficient", "mastered"] = "not_started"
    recall: int | None = None           # % chance you still remember it today (learned topics in reviewed subjects)
    next_review: date | None = None
    dropped: bool = False               # you removed it from the plan
    closed_by_score: int | None = None  # a strong mock-interview score finished it


class CatchUp(BaseModel):
    """Missed work not yet acknowledged, and where the re-plan put it."""
    missed_tasks: int
    missed_minutes: int
    days: int
    first_day: date
    last_day: date
    day_off: bool = False          # every missed task was moved with "I can't study today"
    moved_tasks: int = 0           # upcoming tasks labelled "moved from ..."
    set_aside: int = 0             # tasks missed three times in a row, set aside so they don't pile up
    first_moved: date | None = None
    last_moved: date | None = None


class PlanEnd(BaseModel):
    """What the plan added up to, shown once its target date has passed."""
    studied_minutes: int
    topics_done: int
    topics_total: int
    mock_interviews: int
    best_score: int | None = None


class PlanForecast(BaseModel):
    """When you'll finish the learning part at your real pace, against when the plan needs you to."""
    status: Literal["ahead", "on_track", "behind"]
    finish_date: date | None = None     # None: almost no study lately, so no honest date
    learning_end: date                  # the last day before the final revision window
    days_off: int | None = None         # finish_date - learning_end (negative = early)
    basis: Literal["recent", "planned"]  # your last two weeks, or (for a new plan) your planned hours
    minutes_per_day: int


class DriveOut(BaseModel):
    company: str
    date: date
    round: Literal["test", "interview"]
    format: str
    format_label: str
    about: str
    days_left: int


class TimeLog(BaseModel):
    """Planned vs actual time on the tasks you timed or rated in the last 14 days."""
    tasks: int
    planned_minutes: int
    actual_minutes: int
    by_subject: list[dict] = Field(default_factory=list)   # {subject, label, planned_minutes, actual_minutes}


class PlanChanges(BaseModel):
    """What the last re-plans changed and why: shown once, until dismissed."""
    on: date
    notes: list[str]


class SubjectPace(BaseModel):
    """How long a subject's tasks take you compared with the estimate (1.3 = 30% longer). Learned from the
    "took about ..." taps after ticking a task."""
    subject: str
    label: str
    factor: float


class CatchUpMode(BaseModel):
    until: date


class PlanDetail(PlanPreview):
    id: str
    status: Literal["active", "archived"]
    created_at: str
    capacity_factor: float
    summary: RoadmapSummary | None = None
    projects: list[ProjectIdea] | None = None
    topics: list[TopicOut]
    study_time: str
    checkin_due: bool = False
    tailoring: TailoringOut | None = None
    new_gaps: list[str] = Field(default_factory=list)          # gaps found after the plan was made
    upcoming_tasks: list[TaskOut] = Field(default_factory=list)  # yesterday..+7 days, so the page needs one request
    catch_up: CatchUp | None = None
    busy: list[BusyRange] = Field(default_factory=list)        # breaks (exams, travel) from today on
    ended: PlanEnd | None = None                               # set once the target date has passed
    fit_choice_due: bool = False                               # things don't fit and you haven't chosen what to do
    changes: PlanChanges | None = None
    forecast: PlanForecast | None = None
    pace: list[SubjectPace] = Field(default_factory=list)
    catch_up_mode: CatchUpMode | None = None                   # a week of reviews and unfinished work, no new topics
    catch_up_offer: Literal["behind", "missed", "new_week"] | None = None   # why a catch-up week is suggested now
    drives: list[DriveOut] = Field(default_factory=list)
    time_log: TimeLog | None = None


class BusyUpdate(BaseModel):
    """Breaks from today on (exams, travel, festivals). Replaces the plan's upcoming breaks; past ones are kept."""
    busy: list[BusyRange] = Field(default_factory=list, max_length=10)


class TaskOut(BaseModel):
    id: str
    date: date
    position: int
    kind: Literal["learn", "practice", "review", "project", "mock", "checkpoint"]
    subject: str
    topic_id: str | None = None
    title: str
    minutes: int
    details: dict = Field(default_factory=dict)
    status: Literal["todo", "done", "skipped"]


class TaskUpdate(BaseModel):
    status: Literal["todo", "done", "skipped"]


class TaskFeedback(BaseModel):
    """The one-tap rating after ticking a task: how long it really took and how it felt (reviews: how well you
    recalled it, which plans the next review)."""
    actual_minutes: int | None = Field(None, ge=1, le=600)
    felt: Literal["easy", "ok", "hard"] | None = None
    recall: Literal["again", "hard", "good", "easy"] | None = None


class DrivesUpdate(BaseModel):
    drives: list[Drive] = Field(default_factory=list, max_length=10)


class CalendarSettings(BaseModel):
    reminder_time: str | None = Field(None, pattern=r"^([01]\d|2[0-3]):[0-5]\d$")   # "19:30", India time


class CalendarLink(BaseModel):
    """A private calendar feed of your study blocks and drives (Google Calendar: "From URL")."""
    url: str
    webcal_url: str
    reminder_time: str


class CatchUpModeRequest(BaseModel):
    on: bool


class TopicPriorityUpdate(BaseModel):
    priority: Literal["must", "should", "nice"]


class TaskMove(BaseModel):
    date: date


class PlanAdjust(BaseModel):
    """One-click changes to the active plan (the rest of your answers stay as they are)."""
    target_date: date | None = None
    weekday_hours: float | None = Field(None, ge=0, le=8)
    weekend_hours: float | None = Field(None, ge=0, le=10)
    add_minutes_per_day: int | None = Field(None, ge=-180, le=180)   # added to (or taken from) every study day


class CheckinRequest(BaseModel):
    difficulty: Literal["too_easy", "right", "too_hard"]
    note: str | None = Field(None, max_length=500)
    busy: list[BusyRange] = Field(default_factory=list, max_length=10)


class PlannerOverview(BaseModel):
    """Compact summary for the dashboard and coach chat."""
    has_plan: bool
    target_date: date | None = None
    today: list[TaskOut] = Field(default_factory=list)
    week_planned_minutes: int = 0
    week_done_minutes: int = 0
    streak_days: int = 0                      # study days in a row; rest days and breaks don't break it
    streak_skips_left: int = 2                # missed days this week the streak still forgives
    on_track: bool | None = None
    next_milestone: str | None = None


PlanDetail.model_rebuild()
