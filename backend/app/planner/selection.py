"""Which topics and subtopics go into your plan, and how many minutes each needs (plan §4). Pure functions.

  subject mix   = weights.yaml row for your level + company types (students in year 1-2: their own row),
                  then +5 points for each area you worry about and for what your last interviews showed
  subtopics     = depth by target: service -> core; product / 1-3 yrs -> core + deep; top product -> everything;
                  then the tailoring step's choices: focus x1.25, review-only x0.4, skip (never a core one)
  topic minutes = (subtopic minutes + DSA problems × minutes per problem) × knowledge factor
  knowledge factor by self-rating 0..4 = 1.0, 0.8, 0.55, 0.3, 0.15  (4 = a short review only)
  evidence wins: a matching skill gap or an interview score < 60 keeps the factor at 0.55 or more
"""

from __future__ import annotations

from urllib.parse import quote_plus

from app.planner.curriculum import Topic, load_curriculum, load_weights
from app.planner.schemas import PlannerProfile, PlanTopic, Tailoring

KNOWLEDGE_FACTOR = [1.0, 0.8, 0.55, 0.3, 0.15]
EVIDENCE_FLOOR = 0.55
BASE_MINUTES_PER_PROBLEM = 35
SOLVED_FACTOR = {"0": 1.0, "lt50": 1.0, "50_150": 0.9, "150_300": 0.75, "300_plus": 0.6}
STUCK_FACTOR = 1.1                # "I get stuck on problems": a little more time per problem, and a time-box hint
NOT_TAUGHT_FACTOR = 1.2           # BCA / B.Sc / other degrees: CS subjects may not be in the syllabus
FOCUS_FACTOR, REVIEW_FACTOR = 1.25, 0.4
CS_SUBJECTS = ["os", "dbms", "cn", "oop"]
RATING_FOR = {"dsa": "dsa", "os": "os", "dbms": "dbms", "cn": "cn", "oop": "oop",
              "lld": "system_design", "hld": "system_design", "aptitude": "aptitude"}
LANGUAGES = {"cpp": "C++", "java": "Java", "python": "Python", "javascript": "JavaScript", "go": "Go"}
CHECKPOINT_MINUTES = 30
GAP_TOPIC_MINUTES = 120
MAX_GAP_TOPICS = 3
PROMOTE = {"nice": "should", "should": "must", "must": "must"}
BOOST = 0.05                      # share added for a worry or an interview signal
WORRY_SUBJECTS = {"dsa": ["dsa"], "cs": CS_SUBJECTS, "design": ["lld", "hld"], "aptitude": ["aptitude"],
                  "communication": ["practice"], "projects": ["projects"]}
DEPTHS = {"service": {"core"}, "product": {"core", "deep"}, "top_product": {"core", "deep", "extra"}, "core": {"core"}}
# Companies you name add their kind of interview to your plan (a TCS target brings aptitude, a Google target harder
# DSA), even if you only ticked one company type. Matched on lower-case words in what you typed.
COMPANY_KINDS = {
    "service": ["tcs", "infosys", "wipro", "cognizant", "accenture", "capgemini", "hcl", "tech mahindra",
                "lti", "ltimindtree", "mindtree", "mphasis", "deloitte", "ibm", "hexaware", "zensar", "persistent"],
    "top_product": ["google", "amazon", "microsoft", "meta", "facebook", "apple", "netflix", "uber", "atlassian",
                    "salesforce", "adobe", "linkedin", "goldman", "de shaw", "d. e. shaw", "nvidia", "oracle",
                    "flipkart", "walmart", "intuit", "servicenow", "rubrik", "databricks"],
}
STUCK_HINT = ("Time-box each problem to 25 minutes. Stuck? Read only the approach, close it, and write the code "
              "yourself. Mark the problem to retry in a week.")


def company_types(profile: PlannerProfile) -> list[str]:
    """The company types you ticked, plus the types of the companies you named."""
    out = list(profile.company_types)
    for name in profile.target_companies:
        text = f" {name.lower()} "
        for kind, names in COMPANY_KINDS.items():
            if kind not in out and any(f" {n} " in text or text.strip() == n for n in names):
                out.append(kind)
    return out


def subject_weights(profile: PlannerProfile) -> dict[str, float]:
    """Share of study time per subject, as fractions that add up to 1."""
    weights = load_weights()
    if profile.status == "student" and profile.year in (1, 2):
        row = weights["student_year"][profile.year]
    elif profile.level == "entry":
        rows = [weights["entry"][c] for c in company_types(profile)]
        row = {s: sum(r.get(s, 0) for r in rows) / len(rows) for s in {s for r in rows for s in r}}
    else:
        row = weights[profile.level]
    order = list(load_curriculum())  # stable subject order
    shares = {s: row[s] / 100 for s in sorted(row, key=order.index) if row[s] > 0}
    return _boost(shares, _boosts(profile))


def _boosts(profile: PlannerProfile) -> list[list[str]]:
    """Groups of subjects that get +5 points each: what you worry about, and what your last interviews showed."""
    groups = [WORRY_SUBJECTS[w] for w in profile.worries]
    if profile.interview_history == "oa_failed":          # the online coding test is the filter: more DSA
        groups.append(["dsa"])
    elif profile.interview_history == "interview_failed":  # cleared the test, lost in the room: more mocks
        groups.append(["practice"])
    if profile.status == "student" and profile.goal == "internship":   # internship rounds are mostly coding
        groups.append(["dsa"])
    return groups


def _boost(shares: dict[str, float], groups: list[list[str]]) -> dict[str, float]:
    for group in groups:
        present = [s for s in group if s in shares]
        if not present:
            continue
        others = sum(v for s, v in shares.items() if s not in present)
        if others <= BOOST:
            continue
        inside = sum(shares[s] for s in present)
        shares = {s: (v + BOOST * v / inside) if s in present else v * (1 - BOOST / others) for s, v in shares.items()}
    total = sum(shares.values())
    return {s: v / total for s, v in shares.items()}


def dsa_difficulty(profile: PlannerProfile) -> str:
    types = company_types(profile)
    if "top_product" in types:
        return "top_product"
    if "product" in types or profile.level != "entry":
        return "product"
    return "service"


def allowed_depths(profile: PlannerProfile) -> set[str]:
    """Subtopic depth by target: your most demanding company type decides; 1-3 yrs always get "deep" too."""
    if profile.status == "student" and profile.year in (1, 2):
        return {"core"}
    depths = set().union(*(DEPTHS[c] for c in company_types(profile)))
    if profile.level != "entry":
        depths.add("deep")
    return depths


def minutes_per_problem(profile: PlannerProfile) -> float:
    stuck = STUCK_FACTOR if "stuck_on_problems" in profile.blockers else 1.0
    return round(BASE_MINUTES_PER_PROBLEM * SOLVED_FACTOR[profile.problems_solved] * stuck, 1)


def project_track(profile: PlannerProfile) -> str:
    return "deepen" if profile.projects >= 2 and profile.projects_deployed else "build"


def matches(topic: Topic, gap: str) -> bool:
    text = gap.lower()
    return topic.title.lower() in text or any(alias in text for alias in topic.aliases)


def eligible(topic: Topic, profile: PlannerProfile) -> bool:
    """Does this topic apply to you at all (level, role, company type, project track, language basics)?"""
    if profile.level not in topic.levels or (topic.roles and profile.target_role not in topic.roles):
        return False
    if topic.companies and not set(topic.companies) & set(company_types(profile)):
        return False
    if topic.track and topic.track != project_track(profile):
        return False
    if topic.branches and profile.branch not in topic.branches:
        return False
    return not (topic.only_if == "language_basics" and profile.language_comfort > 2)


def select_topics(profile: PlannerProfile, gaps: list[tuple[str, str]], interview_scores: dict[str, int],
                  tailoring: Tailoring | None = None) -> list[PlanTopic]:
    """`gaps` = [(skill, source)] the user chose to include; `interview_scores` = {"os": 45, ...}."""
    curriculum = load_curriculum()
    tailoring = tailoring or Tailoring()
    weights = subject_weights(profile)
    difficulty, per_problem = dsa_difficulty(profile), minutes_per_problem(profile)
    depths = allowed_depths(profile)
    matched_gaps: set[str] = set()
    plan: list[PlanTopic] = []

    for subject in weights:
        for position, topic in enumerate(curriculum[subject].topics):
            if not eligible(topic, profile) or (topic.pool and topic.id not in tailoring.add):
                continue
            subtopics = _subtopics(topic, depths, tailoring)
            if topic.subtopics and not subtopics:
                continue
            base = sum(s["minutes"] for s in subtopics) if topic.subtopics else topic.minutes
            hit = [(skill, source) for skill, source in gaps if matches(topic, skill)]
            matched_gaps.update(skill for skill, _ in hit)
            factor = _knowledge_factor(profile, subject, interview_scores, has_gap=bool(hit))
            if subject in CS_SUBJECTS and profile.degree in ("bca", "bsc", "other"):
                factor *= NOT_TAUGHT_FACTOR
            learn = round(base * factor)
            practice = round(topic.problems.get(difficulty, 0) * per_problem * factor)
            details = {**_resources(topic, curriculum[subject].label, profile.learn_by,
                                    curriculum[subject].resource)}
            if subtopics:
                details["subtopics"] = subtopics
            if topic.suggested:
                details["suggested"] = topic.suggested
            if topic.interview:
                details["interview"] = topic.interview
            if topic.kind:
                details["task_kind"] = topic.kind
            if subject == "dsa" and "stuck_on_problems" in profile.blockers:
                details["how"] = STUCK_HINT
            if topic.id in tailoring.add:
                details["added_because"] = tailoring.add[topic.id]
            source = ("interview_gap" if hit[0][1] == "interview" else "resume_gap") if hit else "curriculum"
            plan.append(PlanTopic(
                topic_id=topic.id, subject=subject, priority=PROMOTE[topic.priority] if hit else topic.priority,
                title=topic.title.format(language=LANGUAGES[profile.language]), position=position,
                planned_minutes=max(learn + practice, 10),
                learn_minutes=learn if subject == "dsa" and not topic.kind else 0,
                prerequisites=topic.prerequisites, details=details, source=source,
            ))

    plan += _checkpoints(plan, curriculum)
    plan += _gap_topics([g for g in gaps if g[0] not in matched_gaps], weights)
    return plan


def _subtopics(topic: Topic, depths: set[str], tailoring: Tailoring) -> list[dict]:
    """The subtopics you study, in syllabus order, with their (tailored) minutes before the knowledge factor."""
    out = []
    for sub in topic.subtopics:
        key = f"{topic.id}/{sub.id}"
        chosen = sub.depth in depths or key in tailoring.focus
        if not chosen or (key in tailoring.skip and sub.depth != "core"):
            continue
        flag = "focus" if key in tailoring.focus else "review" if key in tailoring.review else None
        factor = FOCUS_FACTOR if flag == "focus" else REVIEW_FACTOR if flag == "review" else 1.0
        item = {"id": sub.id, "title": sub.title, "minutes": max(round(sub.minutes * factor), 5)}
        if flag:
            item["flag"] = flag
        out.append(item)
    return out


def _resources(topic: Topic, subject_label: str, learn_by: str, fallback) -> dict:
    """Two resources per topic, in the order you like to learn: a YouTube search (always current, never a dead
    link) and the written guide / practice site from the syllabus."""
    written = (topic.resource or fallback).model_dump()
    query = f"{subject_label} {topic.title.split(':')[0]} interview".replace("{language}", "")
    video = {"title": "Video lessons (YouTube)", "url": f"https://www.youtube.com/results?search_query={quote_plus(query)}",
             "kind": "video"}
    written = {**written, "kind": "written"}
    ordered = [video, written] if learn_by == "video" else [written, video]
    return {"resource": ordered[0], "resources": ordered}


def _knowledge_factor(profile: PlannerProfile, subject: str, interview_scores: dict[str, int], has_gap: bool) -> float:
    rating = profile.ratings.get(RATING_FOR[subject], 0) if subject in RATING_FOR else 0
    factor = KNOWLEDGE_FACTOR[rating]
    weak_in_interview = interview_scores.get(subject, 100) < 60
    return max(factor, EVIDENCE_FLOOR) if has_gap or weak_in_interview else factor


def _checkpoints(plan: list[PlanTopic], curriculum) -> list[PlanTopic]:
    """After a CS subject's last topic: a short mock interview on that subject (practice testing)."""
    out = []
    for subject in CS_SUBJECTS:
        ids = [t.topic_id for t in plan if t.subject == subject]
        if ids:
            out.append(PlanTopic(
                topic_id=f"{subject}.checkpoint", subject=subject, priority="must", source="checkpoint",
                title=f"Checkpoint: mock interview on {curriculum[subject].label}", position=len(ids),
                planned_minutes=CHECKPOINT_MINUTES, prerequisites=ids,
                details={"interview": {"track": "fundamentals", "topics": [subject]}},
            ))
    return out


def _gap_topics(unmatched: list[tuple[str, str]], weights: dict[str, float]) -> list[PlanTopic]:
    """Gaps with no syllabus topic (e.g. "Terraform" from a JD) become small topics of their own."""
    out = []
    for i, (skill, source) in enumerate(unmatched[:MAX_GAP_TOPICS]):
        if source == "interview":
            subject, title = "practice", f"Practise: {skill} (answer three questions out loud, then a mock)"
        else:
            subject = "role" if "role" in weights else "projects"
            title = f"Learn {skill} basics and use it in your project"
        out.append(PlanTopic(
            topic_id=f"gap.{i}", subject=subject, title=title, priority="should", position=100 + i,
            planned_minutes=GAP_TOPIC_MINUTES, source="interview_gap" if source == "interview" else "resume_gap",
            details={"gap": skill},
        ))
    return out
