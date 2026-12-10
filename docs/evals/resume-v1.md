# Resume screener eval — 2026-12-10

Primary model: `gemini-3.8-flash` · prompts: resume_structure v1, resume_review v1, jd_parse v1, jd_match v1, interview_plan v1, interview_judge v1, planner_tailor v1, coach v1 · general-review runs: 3

**Answered by:** `openai/gpt-oss-120b` 16, `gemini-3.5-flash-lite` 13 calls (the primary model was over its free-tier daily quota; this line was added by hand from the latency table below).

## Extraction and general review

| resume | bullet recall | skill P / R | grounded | score (mean ± sd) | guard fixes |
|---|---|---|---|---|---|
| fresher_strong | 100% | 100% / 100% | 100% | 92.3 ± 0.9 | 0/10 |
| fresher_weak | 100% | 80% / 100% | 100% | 32.7 ± 0.5 | 2/9 |
| data_ml | 100% | 100% / 100% | 100% | 87.7 ± 0.9 | 0/5 |
| frontend_dev | 100% | 100% / 100% | 100% | 92.3 ± 0.5 | 0/5 |
| experienced_backend | 100% | 100% / 100% | 100% | 96.0 ± 1.4 | 0/0 |

**Averages:** bullet recall 100% · skill precision 96% · skill recall 100% · grounded 100% · score sd 0.8 points (target ≤ 3) · guard intervened on 2 of 29 rewrites

## JD parsing

| jd | must P / R | nice P / R | knockouts (found / expected) |
|---|---|---|---|
| backend_intern | 100% / 100% | 100% / 100% | cgpa, grad_year, location / cgpa, grad_year, location |
| frontend_intern | 100% / 100% | 75% / 100% | - / - |
| senior_ml | 75% / 100% | 100% / 100% | - / - |

## JD matching

| resume × jd | score | tier | expected |
|---|---|---|---|
| fresher_strong × backend_intern | 69 | good | good |
| fresher_weak × backend_intern | 22 | not_a_fit | not_a_fit |
| frontend_dev × frontend_intern | 100 | strong | strong |
| data_ml × senior_ml | 42 | stretch | stretch |
| experienced_backend × backend_intern | 80 | strong | good |

**Tier accuracy:** exact 4/5 · within one tier 5/5

## Latency and tokens per call

| prompt | model | calls | ok | avg latency | avg in / out tokens |
|---|---|---|---|---|---|
| jd_match | gemini-3.5-flash-lite | 5 | 3 | 1673 ms | 558 / 274 |
| jd_match | gemini-3.8-flash | 5 | 0 | 0 ms | 0 / 0 |
| jd_match | openai/gpt-oss-120b | 2 | 2 | 8997 ms | 1016 / 746 |
| jd_parse | gemini-3.5-flash-lite | 3 | 1 | 1357 ms | 356 / 163 |
| jd_parse | gemini-3.8-flash | 3 | 0 | 0 ms | 0 / 0 |
| jd_parse | openai/gpt-oss-120b | 2 | 2 | 1614 ms | 894 / 566 |
| resume_review | gemini-3.5-flash-lite | 12 | 7 | 3500 ms | 613 / 444 |
| resume_review | gemini-3.8-flash | 12 | 0 | 0 ms | 0 / 0 |
| resume_review | openai/gpt-oss-120b | 10 | 9 | 4141 ms | 1000 / 899 |
| resume_structure | gemini-3.5-flash-lite | 4 | 2 | 1838 ms | 460 / 382 |
| resume_structure | gemini-3.8-flash | 4 | 0 | 0 ms | 0 / 0 |
| resume_structure | openai/gpt-oss-120b | 3 | 3 | 3800 ms | 1275 / 627 |
