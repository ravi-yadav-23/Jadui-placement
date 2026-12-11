"""Which topics and subtopics go into your plan, and how many minutes each needs (plan §4). Pure functions.

  subject mix   = weights.yaml row for your level + company types (students in year 1-2: their own row),
                  then +5 points for each area you worry about and for what your last interviews showed
  subtopics     = depth by target: service -> core; product / 1-3 yrs -> core + deep; top product -> everything;
                  then the tailoring step's choices: focus x1.25, review-only x0.4, skip (never a core one)
  topic minutes = (subtopic minutes + DSA problems × minutes per problem) × knowledge factor
  knowledge factor by self-rating 0..4 = 1.0, 0.8, 0.55, 0.3, 0.15  (4 = a short review only)
  evidence wins: a matching skill gap or an interview score < 60 keeps the factor at 0.55 or more
  coding answers  the level you usually solve at shortens the time per problem; the kinds you've solved most take
                  x0.75 time and start past their easiest problems; your coding sites get a problem-list link
  project worries the matching project step gets x1.25 time and a higher priority ("I never finish" instead makes
                  the second feature optional, so one project gets finished)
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
LEVEL_FACTOR = {"easy": 1.0, "easy_medium": 0.95, "medium": 0.85, "medium_hard": 0.75}
# Starting DSA skill on the mastery scale (see mastery.py), before any of your own ratings exist
LEVEL_SKILL = {"easy": 0.0, "easy_medium": 0.4, "medium": 1.0, "medium_hard": 1.6}
STRONG_FACTOR, STRONG_SKILL = 0.75, 0.6
AREA_TOPICS = {
    "arrays": ["dsa.arrays_hashing", "dsa.two_pointers", "dsa.sliding_window"],
    "search_sort": ["dsa.sorting", "dsa.binary_search"],
    "lists_stacks": ["dsa.linked_list", "dsa.stack"],
    "recursion": ["dsa.recursion", "dsa.backtracking"],
    "trees": ["dsa.trees", "dsa.heaps", "dsa.tries"],
    "graphs": ["dsa.graphs", "dsa.shortest_paths"],
    "greedy": ["dsa.greedy_intervals"],
    "dp": ["dsa.dp_1d", "dsa.dp_2d"],
    "math": ["dsa.math", "dsa.bits"],
}
# Problem lists per topic. LeetCode and Codeforces filter by topic; the other sites get their practice page.
LEETCODE_TAGS = {
    "dsa.arrays_hashing": "hash-table", "dsa.sorting": "sorting", "dsa.math": "math",
    "dsa.two_pointers": "two-pointers",
    "dsa.sliding_window": "sliding-window", "dsa.stack": "stack", "dsa.binary_search": "binary-search",
    "dsa.linked_list": "linked-list", "dsa.recursion": "recursion", "dsa.trees": "binary-tree",
    "dsa.heaps": "heap-priority-queue", "dsa.backtracking": "backtracking", "dsa.graphs": "graph",
    "dsa.shortest_paths": "shortest-path", "dsa.greedy_intervals": "greedy", "dsa.dp_1d": "dynamic-programming",
    "dsa.dp_2d": "dynamic-programming", "dsa.tries": "trie", "dsa.bits": "bit-manipulation",
    "dsa.advanced": "segment-tree",
}
CODEFORCES_TAGS = {
    "dsa.arrays_hashing": "implementation", "dsa.sorting": "sortings", "dsa.math": "math",
    "dsa.two_pointers": "two pointers", "dsa.sliding_window": "two pointers", "dsa.stack": "data structures",
    "dsa.binary_search": "binary search", "dsa.recursion": "brute force", "dsa.trees": "trees",
    "dsa.heaps": "data structures", "dsa.backtracking": "brute force", "dsa.graphs": "dfs and similar",
    "dsa.shortest_paths": "shortest paths", "dsa.greedy_intervals": "greedy", "dsa.dp_1d": "dp", "dsa.dp_2d": "dp",
    "dsa.tries": "strings", "dsa.bits": "bitmasks", "dsa.advanced": "data structures",
}
PLATFORM_PAGES = {
    "gfg": ("GeeksforGeeks practice", "https://www.geeksforgeeks.org/explore"),
    "codechef": ("CodeChef practice", "https://www.codechef.com/practice"),
    "hackerrank": ("HackerRank problems", "https://www.hackerrank.com/domains/algorithms"),
    "code360": ("Code360 problems", "https://www.naukri.com/code360/problems"),
}
MAX_PRACTICE_LINKS = 2
PROJECT_FOCUS = {
    "idea": ["project.scope"],
    "original": ["project.scope", "project.second", "project.deepen_scale"],
    "explaining": ["practice.intro", "project.deepen_review"],
    "deploying": ["project.deploy"],
    "testing": ["project.tests", "project.deepen_tests"],
    "git": ["role.git"],
    "resume": ["project.writeup", "project.deepen_writeup"],
}
PROJECT_WORRY_LABELS = {
    "idea": "not knowing what to build", "original": "projects that look like tutorial copies",
    "explaining": "explaining your project in interviews", "deploying": "deploying and hosting",
    "testing": "code quality and tests", "git": "Git and GitHub", "resume": "writing projects on your resume",
}
FINISH_HOW = ("Finish small: get the smallest version working end to end first (one screen, one feature, real data), "
              "then deploy it. The second feature is optional in your plan.")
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
    level = LEVEL_FACTOR[profile.problem_level] if profile.problem_level and profile.problems_solved != "0" else 1.0
    return round(BASE_MINUTES_PER_PROBLEM * SOLVED_FACTOR[profile.problems_solved] * stuck * level, 1)


def strong_topics(profile: PlannerProfile) -> set[str]:
    """DSA topics in the kinds of problems you've solved the most (ignored if you've solved none)."""
    if profile.problems_solved == "0":
        return set()
    return {t for area in profile.strong_areas for t in AREA_TOPICS[area]}


def skill_prior(profile: PlannerProfile) -> dict[str, float]:
    """Starting skill for picking practice problems, from your coding answers. Your own ratings replace it."""
    if profile.problems_solved == "0":
        return {}
    base = LEVEL_SKILL[profile.problem_level] if profile.problem_level else 0.0
    out = {"dsa": base} if base else {}
    out.update({t: base + STRONG_SKILL for t in strong_topics(profile)})
    return out


def practice_links(topic_id: str, platforms: list[str]) -> list[dict]:
    """A problem list on the coding sites you use, in the order you picked them."""
    out = []
    for platform in platforms:
        if platform == "leetcode" and topic_id in LEETCODE_TAGS:
            out.append({"title": "Problems on LeetCode", "url": f"https://leetcode.com/problem-list/{LEETCODE_TAGS[topic_id]}/"})
        elif platform == "codeforces" and topic_id in CODEFORCES_TAGS:
            out.append({"title": "Problems on Codeforces",
                        "url": f"https://codeforces.com/problemset?tags={quote_plus(CODEFORCES_TAGS[topic_id])}"})
        elif platform in PLATFORM_PAGES:
            title, url = PLATFORM_PAGES[platform]
            out.append({"title": title, "url": url})
    return [{**link, "kind": "practice"} for link in out[:MAX_PRACTICE_LINKS]]


def project_focus(profile: PlannerProfile) -> dict[str, str]:
    """topic id -> why it gets more time, from what worries you about projects."""
    out: dict[str, str] = {}
    for worry in profile.project_worries:
        for topic_id in PROJECT_FOCUS.get(worry, []):
            reason = PROJECT_WORRY_LABELS[worry]
            out[topic_id] = f"{out[topic_id]} and {reason}" if topic_id in out else reason
    return {t: f"More time here because you said {r} worries you." for t, r in out.items()}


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
    strong, focus = strong_topics(profile), project_focus(profile)
    finishing = "finishing" in profile.project_worries
    if finishing:                     # "finish one project" wins over "add a feature of your own"
        focus.pop("project.second", None)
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
            if topic.id in strong:
                factor *= STRONG_FACTOR
            if topic.id in focus:
                factor *= FOCUS_FACTOR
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
            if subject == "dsa" and (links := practice_links(topic.id, profile.platforms)):
                details["resources"] = details["resources"] + links
            if topic.id in focus:
                details["focus_because"] = focus[topic.id]
            if finishing and topic.id == "project.core":
                details["how"] = FINISH_HOW
            if topic.id in tailoring.add:
                details["added_because"] = tailoring.add[topic.id]
            source = ("interview_gap" if hit[0][1] == "interview" else "resume_gap") if hit else "curriculum"
            priority = PROMOTE[topic.priority] if hit or topic.id in focus else topic.priority
            if finishing and topic.id == "project.second" and not hit:
                priority = "nice"
            plan.append(PlanTopic(
                topic_id=topic.id, subject=subject, priority=priority,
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
