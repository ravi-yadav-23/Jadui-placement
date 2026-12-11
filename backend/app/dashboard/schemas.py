"""Shapes for the Today dashboard."""

from __future__ import annotations

import datetime as dt
from typing import Literal

from pydantic import BaseModel, Field

from app.planner.schemas import CatchUp, PlanForecast, PlannerOverview


class ReadinessPart(BaseModel):
    key: str
    label: str
    value: int | None          # 0-100, or None when there is no data yet
    weight: int
    detail: str


class Readiness(BaseModel):
    score: int | None
    parts: list[ReadinessPart]
    formula: str


class SetupStep(BaseModel):
    key: str
    label: str
    done: bool
    href: str


class NextAction(BaseModel):
    label: str
    href: str
    reason: str


class ActivityItem(BaseModel):
    kind: str                  # resume | interview | plan | tasks
    title: str
    at: str
    href: str | None = None


class GapItem(BaseModel):
    skill: str
    source: str




class HeatDay(BaseModel):
    date: dt.date
    minutes: int


class JourneyPhase(BaseModel):
    name: str
    start: dt.date
    end: dt.date
    current: bool


class Journey(BaseModel):
    """Where you are between the plan's start and your target date."""
    start_date: dt.date
    target_date: dt.date
    days_left: int
    time_percent: int          # share of the days between start and target that have passed
    done_percent: int          # share of the plan's study minutes done
    phases: list[JourneyPhase]
    forecast: PlanForecast | None = None   # when you'll finish learning at your real pace


class SubjectProgress(BaseModel):
    subject: str
    label: str
    planned_minutes: int
    done_minutes: int
    interview_score: int | None = None     # mock-interview average for OS / DBMS / CN / OOP


class WeekStudy(BaseModel):
    week_start: dt.date        # Monday
    planned_minutes: int       # every task dated in that week (done, missed or still to do)
    done_minutes: int


class InterviewPoint(BaseModel):
    id: str
    track: str
    score: int
    at: str


class Insight(BaseModel):
    tone: Literal["success", "warning", "info"]
    title: str
    text: str
    ask: str                   # a question for the coach, one click away
    href: str | None = None


class DashboardOverview(BaseModel):
    readiness: Readiness
    setup: list[SetupStep]
    next_actions: list[NextAction]
    today: PlannerOverview
    interview_trend: list[int]          # oldest -> newest
    latest_resume_score: int | None
    open_gaps: list[GapItem]
    activity: list[ActivityItem]
    heatmap: list[HeatDay] = Field(default_factory=list)    # last 12 weeks + this one, oldest first
    journey: Journey | None = None
    subjects: list[SubjectProgress] = Field(default_factory=list)
    insights: list[Insight] = Field(default_factory=list)
    weekly: list[WeekStudy] = Field(default_factory=list)             # last 8 weeks incl. this one, oldest first
    interviews: list[InterviewPoint] = Field(default_factory=list)    # recent completed, oldest first
    catch_up: CatchUp | None = None                                   # missed work that was moved
