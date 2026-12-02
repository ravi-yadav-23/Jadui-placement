# Task Planner v2: how it works (study guide)

Read this with the code open. Goal: you can explain any part of the planner, and why it was built that way, in an
interview. Research and plan: [the planner plan](../plans/2026-11-25-task-planner-plan.md).

---

## 1. The 60-second pitch

> "The planner turns a five-step questionnaire into a dated study plan:
> - **The questions:** your level, role, company type, college year, language, and weekday and weekend hours.
> - **The subjects:** DSA, OS, DBMS, networks, OOP, low- and high-level design, projects, and aptitude when you
>   target service companies.
>
> The key decision: **the schedule is built by code, not by the LLM.** Research on LLM planning (TravelPlanner)
> shows models meet all the constraints of a multi-constraint plan less than 1% of the time. So a deterministic
> scheduler owns dates, hours, prerequisites and spaced reviews, and property tests prove it never overfills a day
> or breaks a prerequisite. The LLM writes only the roadmap explanation and project ideas, and code checks those
> too.
>
> It's honest about time. It plans with 85% of the hours you state (people underestimate their own tasks), tells
> you when the goal doesn't fit and what would fit, and after two weekly check-ins plans with your *real*
> completion rate. Mock-interview results and resume gaps feed back in as priorities. Eight sample users are
> checked in CI."

## 2. The pipeline

```
PlannerProfile (questionnaire)                      schemas.py
  -> select_topics()   which topics, how many minutes  selection.py
  -> build_calendar()  usable minutes per day          capacity.py
  -> top_ups()         spare time -> extra practice    builder.py
  -> fit()             cut nice/should topics if short capacity.py
  -> build_schedule()  dated tasks + roadmap           scheduler.py
  -> stored: plans, plan_topics, 14 days of plan_tasks service.py
```
`builder.py` joins the pure steps. Preview, create, every re-plan and the persona eval all call it.

## 3. Personalisation (selection.py)

**The syllabus is written once, in the repo** (`backend/app/planner/curriculum/*.yaml`, v2): 11 subjects,
~100 topics, ~360 **subtopics** (DSA ~100, OS/DBMS/CN/OOP ~110, LLD/HLD ~40, aptitude ~27 following the TCS NQT /
Infosys / Accenture pattern, role skills ~55). Each subtopic has study minutes and a **depth**: `core` (asked
everywhere), `deep` (product companies, 2-3 years) or `extra` (top product only). A topic's minutes are the sum of
its subtopics. Six "pool" topics (CI/CD, cloud, Kubernetes, AI-assisted coding, LLM features, web security) are
only added when the tailoring step finds current demand for them (§7). Most candidates prepare the same subjects, so
writing this once is both better and far cheaper than asking an LLM to invent a roadmap per user.

| Answer | Effect |
|---|---|
| Level + company type | Subject mix from `curriculum/weights.yaml` (e.g. entry/product: DSA 38%; 1-3 yrs: LLD 20%, HLD 15%) |
| Company type / experience | Subtopic depth: service → core; product or 1-3 yrs → core + deep; top product → everything |
| College year 1-2 | Their own mix and core subtopics only: foundations first, no OS/CN yet, no aptitude |
| Self-rating 0-4 | Topic minutes × 1.0 / 0.8 / 0.55 / 0.3 / 0.15 |
| Interview score < 60 or a matching gap | Factor never below 0.55, and the topic's priority goes up (evidence beats self-rating) |
| What worries you most (up to 2) | +5 points of study time for that area |
| Past interviews | Didn't clear online tests → +5 points DSA; rejected in interviews → +5 points mock practice |
| Focus span (30/45/60/90 min) | No session is longer (projects/design get up to twice that) |
| Learn by video / reading / doing | Which resource opens first on every task (a YouTube search, or the written guide) |
| "My days are unpredictable" | Plan with 75% of your hours instead of 85% |
| "I lose motivation" | Sessions capped at 45 minutes |
| "I get stuck on problems" | +10% per problem and a time-box rule on practice tasks |
| "I forget what I studied" | One extra early review (+1, +3, +7, +21 days) |
| Language + comfort ≤ 2 | Tasks say "in Python"; adds a "Python for DSA" module |
| Problems solved | Fewer minutes per problem as you get experienced |
| Projects | "Build" track (scope → core → tests → deploy → write-up) or "deepen" track |
| Target role | Role skills (APIs for backend, React for frontend, statistics for data, Git for all) |
| Degree BCA / B.Sc | CS subjects × 1.2 |

Why "how you study" and not "learning style": matching teaching to a learning style has no good evidence
(Pashler et al. 2008), so the format answer only orders the two resources; every task still mixes explanation and
practice. Session length has no universal optimum either, so we ask; spacing and retrieval practice are built in
for everyone.

Each learning task lists the subtopics it **covers**: subtopics are laid end to end over the topic's minutes and a
session covers those whose middle falls inside it, which still works after a re-plan.

`curriculum.py` checks the syllabus at load time: ids are unique (subtopic ids within their topic), prerequisites
exist, there are no prerequisite cycles (a depth-first search), and every topic has minutes.

## 4. Time and feasibility (capacity.py)

- **Usable minutes per day** = your hours × 0.85, with 0 on your rest day and busy dates.
- **Final window:** the last ~15% of days (7-21) are kept for revision and mocks.
- **Demand per topic** = minutes left plus its spaced reviews (3 × 15 min). Counting the reviews was a real bug the
  property tests caught: reviews took ~20 hours that the fit check ignored.
- **If demand > capacity:** cut extra-practice top-ups first, then nice-to-have topics, then should-have ones (lowest
  subject weight first). Must-haves and checkpoints are never cut. The plan then says what it cut and gives a
  suggestion like "add about 3 hours per week, or move your date to 14 Mar".
- **If there's spare time:** practice-heavy subjects (DSA, aptitude, mocks, LLD, HLD) get "extra practice" topics,
  split by how far each is below its share. The persona eval caught that aptitude was stuck at 14% (its weight is
  25%) without this.

## 5. The scheduler (scheduler.py): explain this one well

For each day, in order:
1. **Reviews due** (+2, +7, +21 days after a topic finishes), 15 minutes each, at most 20% of the day. This follows
   the spacing research (Cepeda et al. 2008).
2. **Learning sessions until the day is full.** The next subject is the one **furthest behind its share**:
   `deficit = weight × minutes scheduled so far − minutes this subject got`. This is weighted fair queueing:
   subjects interleave instead of running in blocks, and the mix converges to the weights. A topic starts only once
   its prerequisites are finished. Long subjects (projects, LLD, HLD) wait for weekends when anything else is
   available.
3. **Revision and mock templates** once all learning is placed, or once the final window starts.

It's deterministic: the same input gives the same plan (tested). Phases (Foundation, Core, Advanced, Final) and
weekly milestones are computed from the schedule afterwards, so they always match it.

## 6. Adaptation (service.py)

There is one re-plan function, `refresh()`:
- Tasks from earlier days that were never done are marked **missed** and kept as history.
- Every unfinished task from today on is deleted; moved ("pinned") tasks stay and their time is reserved.
- The scheduler re-runs from today with the real progress. Missed work is still "remaining" on its topic, so it
  comes back.
- The next 14 days are stored.

It runs when you open the planner after missing tasks, when fewer than 7 days of tasks remain, weekly, after a
check-in, and on "Re-plan". The **check-in** sets `capacity_factor = 0.85 × average completion rate of the last two
weeks` (kept between 0.4 and 0.85); "too hard" adds 15% per problem. **Interviews** completed after the plan started
add a "re-learn" topic when a CS score is < 60, and close interview gaps when it's ≥ 75. Finishing a mock interview
also **ticks the matching planner task** (same track, overlapping topics), and gaps found after the plan was made
(JD matches, interview topics) are offered on the planner page.

**Speed.** Every Supabase call is a network round trip (0.2-1 s from India), so reads that don't depend on each
other run in parallel (`core/db.parallel`) and writes are batched (`save_rows`, `update_many`). Opening the planner
is 2 round trips (was a chain of ~17 when it re-planned), and the response carries this week's tasks so the page
needs one request. Measured on the real database: open 0.6 s, create 2.3 s, re-plan 2.2 s, dashboard 1.2 s.

## 7. Where the LLM is used: one call per plan (tailor.py)

Right after a plan is created (instantly, by code), one background call tailors it. The model gets the candidate's
facts, **only what their resume says** (skills, project names + tech, job titles) and a compact catalog of the
syllabus ids in their plan (~3,800 tokens as short lines instead of JSON). It may only choose among those ids:

| Choice | Checked by code | Effect |
|---|---|---|
| focus (≤ 12 subtopics) | id must exist | × 1.25 time, marked "Focus" |
| skip (≤ 10) | never a `core` subtopic | removed |
| review only (≤ 8) | its `evidence` must be on the resume | × 0.4 time, "Quick review: on your resume" |
| add (≤ 3 pool topics) | must be an eligible pool topic | added, with the reason shown |
| demand notes, overview, phase texts | no digits; only subjects in the plan | shown in "Tailored for you" |
| project ideas | tech from stack/resume/role list; not a copy of a resume project | shown on the roadmap |

The plan is then rebuilt with those choices (unless you already ticked a task, then only the text is added). If
Gemini can use Google Search (`PLANNER_WEB_SEARCH`), the call is grounded in current interview reports; if the key's
quota has no search, the same model is asked without it. Results are cached for a week by their input. If the call
fails, the plan stays exactly as code built it and the card says tailoring wasn't available.

**LLM reliability (all pillars).** Models are tried in order: `gemini-3.8-flash` → `gemini-3.5-flash-lite` (a
different capacity pool) → Groq `gpt-oss-120b`. A busy model (timeout, 429, 503) is skipped for two minutes instead
of being retried, Gemini 3 runs with `thinking_level=low` (default is high: slower and billed), and Groq uses low
reasoning effort with an output cap so it fits its tokens-per-minute limit. `GET /health` lists the models a server
will try.

## 8. Testing

- `tests/planner/test_core.py`:
  - personalisation rules
  - calendar, feasibility and cuts
  - **scheduler properties** over many profiles: never over capacity, nothing on rest/busy days, prerequisites
    first, reviews at the right offsets, everything scheduled when "fits"
  - determinism and re-planning
- `tests/planner/test_planner_api.py`: create, archive, done/undo, missed tasks re-planned, pinned moves,
  check-in, interview ingestion, suggestions, ownership.
- `tests/planner/test_tailor_and_sync.py`: subtopic depth by target, the "how you study" answers, every subtopic
  covered by some session, tailoring guard rails (invented ids, skipping core, review without resume evidence,
  numbers in text), tailoring failure, mock interview → task ticked, new gaps, and a **round-trip budget** for
  opening the planner (so it can't get slow again unnoticed).
- `evals/planner/run.py`: 8 personas with expected subject shares and feasibility, in CI.

## 9. Interview questions you might get

- *Why not let the LLM make the schedule?* → Multi-constraint planning is where LLMs fail (0.6% on TravelPlanner).
  LLM-Modulo research says to pair the LLM with verifiers; here code does the planning and the LLM only writes
  text, which is itself verified.
- *Then what does the LLM add?* → Judgement over a fixed menu: which subtopics matter most for this target right
  now, what the resume already proves, which in-demand extras are worth the time. It picks ids from a syllabus we
  wrote and code rejects anything else, so it can't invent topics or bring back outdated ones. One call per plan,
  about 4k input tokens, cached.
- *How do you keep the subject mix right?* → Deficit-based picking, the same idea as weighted fair queueing in
  networking.
- *What if the user falls behind?* → Missed tasks are kept as history, the work is re-planned, and check-ins shrink
  future capacity to the real completion rate.
- *How do you know it works?* → Property tests over 40+ generated profiles, plus a persona eval with expected
  shares.

## 10. Honest limitations

- Hour estimates per topic are my estimates; they're tuned by the check-in pace, not measured per user.
- Self-ratings are subjective until mock interviews provide evidence.
- Only CS subjects have interview checkpoints (DSA has no coding sandbox yet).
- Re-planning uses list-and-filter on tasks; fine at personal scale, would need indexed range queries at large scale.

## 11. File map

| File | What it does |
|---|---|
| `app/planner/curriculum/*.yaml` | The syllabus: topics → subtopics with minutes and depth, prerequisites, problems, resources, pool topics, weights |
| `app/planner/curriculum.py` | Load + validate (ids, prerequisites, cycles, minutes, weights add to 100) |
| `app/planner/tailor.py` | The one LLM call: catalog, guard rails, cache, "Tailored for you" titles |
| `app/planner/selection.py` | Which topics and how long (personalisation) |
| `app/planner/capacity.py` | Calendar, demand, fit/cut, suggestion |
| `app/planner/scheduler.py` | The day-by-day scheduler + roadmap |
| `app/planner/builder.py` | Joins the steps; extra-practice top-ups |
| `app/planner/service.py` | Persistence, refresh, tasks, check-ins, interview ingestion |
| `app/planner/text.py` | Template summary text and shared word lists for the checks |
| `frontend/src/features/planner/` | Wizard, week view, roadmap, progress, check-in, task rows |

## 12. Draft CV bullet

- "Built a personalised study planner: a 5-step profile (level, role, company type, college year, weekday/weekend
  hours) becomes a dated roadmap across DSA, CS fundamentals, LLD/HLD and projects via a deterministic scheduler with
  weighted fair interleaving and spaced reviews; property-tested to never exceed daily capacity or break
  prerequisites, and re-planned from real completion rates and mock-interview results."
