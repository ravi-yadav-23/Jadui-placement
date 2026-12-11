"""The coding and project questions in setup: each answer changes the plan (time, priority, links or problems)."""

import pytest

from app.planner.schemas import PlannerProfile
from app.planner.selection import minutes_per_problem, select_topics, skill_prior
from tests.planner.conftest import profile


def topics(p: PlannerProfile) -> dict:
    return {t.topic_id: t for t in select_topics(p, [], {})}


def test_more_than_two_worries_are_allowed():
    p = profile(worries=["dsa", "cs", "design", "aptitude", "communication", "projects"])
    assert len(p.worries) == 6


def test_strong_areas_take_less_time_and_start_past_easy_problems():
    base = topics(profile(problems_solved="150_300"))
    strong = topics(profile(problems_solved="150_300", strong_areas=["dp"]))
    assert strong["dsa.dp_1d"].planned_minutes < base["dsa.dp_1d"].planned_minutes
    assert strong["dsa.graphs"].planned_minutes == base["dsa.graphs"].planned_minutes
    prior = skill_prior(profile(problems_solved="150_300", problem_level="medium", strong_areas=["dp"]))
    assert prior["dsa"] == 1.0 and prior["dsa.dp_2d"] > prior["dsa"]


def test_coding_answers_are_ignored_with_no_problems_solved():
    p = profile(problems_solved="0", problem_level="medium_hard", strong_areas=["dp"])
    assert skill_prior(p) == {}
    assert topics(p)["dsa.dp_1d"].planned_minutes == topics(profile(problems_solved="0"))["dsa.dp_1d"].planned_minutes


def test_harder_level_means_less_time_per_problem():
    easy = minutes_per_problem(profile(problems_solved="50_150", problem_level="easy"))
    hard = minutes_per_problem(profile(problems_solved="50_150", problem_level="medium_hard"))
    assert hard < easy


def test_platforms_add_problem_lists_in_the_order_picked():
    resources = topics(profile(platforms=["codeforces", "leetcode", "gfg"]))["dsa.dp_1d"].details["resources"]
    practice = [r for r in resources if r["kind"] == "practice"]
    assert [r["title"] for r in practice] == ["Problems on Codeforces", "Problems on LeetCode"]
    assert practice[0]["url"].endswith("tags=dp")
    assert practice[1]["url"] == "https://leetcode.com/problem-list/dynamic-programming/"


@pytest.mark.parametrize(("worry", "topic_id"), [("deploying", "project.deploy"), ("testing", "project.tests"),
                                                 ("idea", "project.scope"), ("explaining", "practice.intro")])
def test_project_worries_give_that_step_more_time(worry, topic_id):
    base = topics(profile())[topic_id]
    worried = topics(profile(project_worries=[worry]))[topic_id]
    assert worried.planned_minutes > base.planned_minutes
    assert "worries you" in worried.details["focus_because"]


def test_never_finishing_makes_the_second_feature_optional():
    t = topics(profile(project_worries=["finishing", "original"]))
    assert t["project.second"].priority == "nice" and "focus_because" not in t["project.second"].details
    assert "smallest version" in t["project.core"].details["how"]


def test_project_tech_follows_your_language():
    from app.planner.text import role_tech
    java = role_tech(profile(language="java", target_role="backend"), [])
    assert java[:2] == ["Java", "Spring Boot"] and "FastAPI" not in java and "Python" not in java
    assert "FastAPI" in role_tech(profile(language="java", target_role="backend"), ["FastAPI"])   # you use it
    assert "Python" in role_tech(profile(language="cpp", target_role="data"), [])                 # data is Python


def test_old_answers_are_marked_for_a_check():
    assert profile().questionnaire_version == 1
    assert profile(questionnaire_version=2).questionnaire_version == 2
