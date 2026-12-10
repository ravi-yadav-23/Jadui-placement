"""Write the measured-metrics report from PRODUCTION data to docs/metrics/<date>.md.

    cd backend
    .venv/Scripts/python scripts/metrics_report.py            # last 30 days
    .venv/Scripts/python scripts/metrics_report.py --days 90

Reads with the service-role key in backend/.env (aggregate numbers only: no names, emails or content are written).
The same numbers are on /dashboard/admin for emails in ADMIN_EMAILS.
"""

from __future__ import annotations

import argparse
import sys
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.db import SupabaseDatabase  # noqa: E402
from app.metrics import report, source  # noqa: E402

OUT = Path(__file__).resolve().parents[2] / "docs" / "metrics"


def fmt(value, unit: str = "") -> str:
    return "-" if value is None else f"{value:g}{unit}" if isinstance(value, float) else f"{value}{unit}"


def markdown(r: report.Report) -> str:
    u, s, rv, iv, llm, api = r.users, r.study, r.resume_reviews, r.interviews, r.llm, r.api
    lines = [
        f"# Measured metrics, {r.generated_at[:10]} (last {r.period_days} days)",
        "",
        "Computed by `backend/scripts/metrics_report.py` from production data. Nothing typed in by hand.",
        "",
        "## Resume lines",
        "",
        "| Ready | Line | Evidence |",
        "|---|---|---|",
        *[f"| {'yes' if x.ready else 'not yet: ' + (x.needs or '')} | {x.text} | {x.sample} |" for x in r.resume_lines],
        "",
        "## Users",
        "",
        f"- Total {u.total}, new in period {u.new}, active last 7 days {u.active_7d}, last 30 days {u.active_30d}",
        f"- Came back on another day: {fmt(u.came_back_pct, '%')}; week-1 retention: {fmt(u.d7_retention_pct, '%')} "
        f"(of {u.d7_eligible} users old enough)",
        "- Activation: " + ", ".join(f"{k.replace('_', ' ')} {fmt(v, '%')}" for k, v in u.activation.items()),
        "",
        "## Outcomes",
        "",
        f"- Study tasks: {s.tasks_done} of {s.tasks_due} due done ({fmt(s.completion_pct, '%')}), "
        f"{s.hours_done:g} h studied",
        f"- Resume reviews: {rv.count}, average {fmt(rv.average)}; {rv.users_with_two} users with 2+, "
        f"average gain {fmt(rv.average_gain)}, improved {fmt(rv.improved_pct, '%')}",
        f"- Mock interviews: {iv.count}, average {fmt(iv.average)}; {iv.users_with_two} users with 2+, "
        f"average gain {fmt(iv.average_gain)}, improved {fmt(iv.improved_pct, '%')}",
        f"- Coach questions: {r.coach_messages}",
        "",
        "## AI (LLM) calls",
        "",
        f"- {llm.calls} calls, {fmt(llm.ok_pct, '%')} of attempts succeeded; "
        f"{fmt(llm.requests_ok_pct, '%')} of requests answered; {llm.recovered} failures recovered by the fallback",
        f"- Tokens per mock interview {fmt(llm.tokens_per_interview)}, per resume review {fmt(llm.tokens_per_review)}",
        "",
        "| Feature | Calls | OK | p50 | p95 | Avg tokens |",
        "|---|---|---|---|---|---|",
        *[f"| {p.purpose} | {p.calls} | {fmt(p.ok_pct, '%')} | {fmt(p.p50_ms, ' ms')} | {fmt(p.p95_ms, ' ms')} "
          f"| {fmt(p.avg_tokens)} |" for p in llm.by_purpose],
        "",
        "| Model | Calls | OK | Share of answers |",
        "|---|---|---|---|",
        *[f"| {m.model} | {m.calls} | {fmt(m.ok_pct, '%')} | {fmt(m.share_of_answers_pct, '%')} |"
          for m in llm.by_model],
        "",
        "## API (production, server time)",
        "",
        f"- {api.requests} requests, p50 {fmt(api.p50_ms, ' ms')}, p95 {fmt(api.p95_ms, ' ms')}, "
        f"server errors {fmt(api.error_pct, '%')}",
        "",
        "| Route | Requests | p50 | p95 | p99 | 5xx |",
        "|---|---|---|---|---|---|",
        *[f"| `{x.route}` | {x.count} | {fmt(x.p50_ms)} | {fmt(x.p95_ms)} | {fmt(x.p99_ms)} | {fmt(x.error_pct, '%')} |"
          for x in api.routes],
        "",
        "## Real-user page speed (Core Web Vitals)",
        "",
        "| Vital | Samples | p75 | Good |",
        "|---|---|---|---|",
        *[f"| {v.name} | {v.samples} | {fmt(v.p75)} | {fmt(v.good_pct, '%')} |" for v in r.vitals],
        "",
    ]
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--days", type=int, default=30)
    args = parser.parse_args()
    built = report.build(source.load(SupabaseDatabase(), args.days), datetime.now(UTC), args.days)
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / f"{built.generated_at[:10]}.md"
    path.write_text(markdown(built), encoding="utf-8")
    print(f"wrote {path}")


if __name__ == "__main__":
    main()
