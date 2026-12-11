"""Shapes for the coach chat."""

from __future__ import annotations

import datetime as dt
from typing import Literal

from pydantic import BaseModel, Field

Page = Literal["today", "planner", "roadmap", "progress", "plan_setup", "interview", "resume", "settings"]


class CoachAction(BaseModel):
    """Something the coach proposes. It runs only when the student clicks the button (human in the loop)."""
    type: Literal["open_page", "start_interview", "mark_task_done", "move_task", "replan",
                  "set_hours", "set_target_date", "drop_topic", "set_topic_priority", "catch_up_week"]
    label: str = Field(description="Button text, at most 6 words")
    page: Page | None = Field(None, description="open_page only")
    task_id: str | None = Field(None, description="mark_task_done / move_task: an id from the context's tasks")
    date: dt.date | None = Field(None, description="move_task / set_target_date: the new date")
    minutes: int | None = Field(None, description="set_hours only: minutes added to (negative: taken from) every "
                                                  "study day, -120..180")
    topic_id: str | None = Field(None, description="drop_topic / set_topic_priority: an id from plan.topics")
    priority: Literal["must", "should", "nice"] | None = Field(None, description="set_topic_priority only")
    preview: str | None = Field(None, description="Leave empty: the app fills in what the change will do")
    track: Literal["mixed", "resume", "jd", "fundamentals", "behavioral"] | None = Field(
        None, description="start_interview only")
    topics: list[Literal["os", "dbms", "cn", "oop"]] = Field(default_factory=list,
                                                           description="start_interview with fundamentals")


class CoachDraft(BaseModel):
    """LLM contract for coach.v1."""
    reply: str = Field(description="The answer to the student, plain text, at most about 150 words")
    actions: list[CoachAction] = Field(default_factory=list, description="0-3 proposed actions")


class CoachMessage(BaseModel):
    id: str
    role: Literal["user", "assistant"]
    content: str
    actions: list[CoachAction] = Field(default_factory=list)
    created_at: str
    thread_id: str = "main"                   # the conversation; "main" = messages from before conversations existed


class CoachThread(BaseModel):
    """One past conversation, for the coach page's history list."""
    id: str
    title: str                                # the first question, shortened
    updated_at: str
    messages: int


class SendMessage(BaseModel):
    content: str = Field(min_length=1, max_length=2000)
    page: str | None = Field(None, max_length=200, description="Path the student has open, e.g. /dashboard/planner")
    thread_id: str | None = Field(None, max_length=64,
                                  description="Continue this conversation; omit to start a new one")
