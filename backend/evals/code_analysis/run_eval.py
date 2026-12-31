"""Baseline evaluation: Jira ticket -> Jira Analysis -> Code Analysis, scored.

Run from the repository root:
    backend/.venv/Scripts/python.exe backend/evals/code_analysis/run_eval.py

Calls the real Jira server (read only) and the configured LLM, so it uses quota.
Tickets, analyses and results are cached under ./local (git-ignored); delete
results.json to measure again. Runs already recorded are skipped.
"""
import argparse
import contextlib
import io
import json
import os
import re
import shutil
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
LOCAL = HERE / "local"
sys.path[:0] = [str(HERE), str(ROOT / "backend")]

from dotenv import load_dotenv  # noqa: E402

load_dotenv(ROOT / "backend" / ".env")
load_dotenv(ROOT / ".env")

from scoring import score_case  # noqa: E402

CASES = json.loads((HERE / "cases.json").read_text(encoding="utf-8"))

# Distractors deliberately avoid the word "task": only the real app matches the tickets.
DOMAINS = ("project invoice customer order product report note reminder contact event message "
           "document comment ticket asset vendor shipment payment coupon review booking course "
           "lesson recipe playlist article campaign lead contract expense budget device sensor "
           "alert policy claim patient visit vehicle route").split()
AREAS = ("admin", "portal", "mobile")

DISTRACTORS = {
    "{N}List.jsx": """export default function {N}List({{ items, query, onDelete }}) {{
  const visible{N}s = items.filter(item =>
    item.title.toLowerCase().includes(query.toLowerCase())
  )
  if (!visible{N}s.length) return <p className="empty">No matching {n}s</p>
  return (
    <ul>
      {{visible{N}s.map(item => (
        <li key={{item.id}}>
          <span>{{item.title}}</span>
          <button onClick={{() => onDelete(item.id)}}>Delete</button>
        </li>
      ))}}
    </ul>
  )
}}
""",
    "{N}Form.jsx": """import {{ useState }} from 'react'

export default function {N}Form({{ onAdd }}) {{
  const [title, setTitle] = useState('')

  function submit(event) {{
    event.preventDefault()
    if (!title.trim()) return
    onAdd(title.trim())
    setTitle('')
  }}

  return (
    <form onSubmit={{submit}}>
      <input value={{title}} onChange={{event => setTitle(event.target.value)}} aria-label="New {n}" />
      <button type="submit">Add {n}</button>
    </form>
  )
}}
""",
    "{n}Service.js": """export function add{N}(items, title) {{
  if (title.trim().length === 0) return items
  return [...items, {{ id: crypto.randomUUID(), title: title.trim() }}]
}}

export function delete{N}(items, id) {{
  return items.filter(item => item.id !== id)
}}

export function search{N}s(items, query) {{
  const needle = query.toLowerCase()
  return items.filter(item => item.title.toLowerCase().includes(needle))
}}
""",
    "use{N}s.js": """import {{ useState }} from 'react'
import {{ add{N}, delete{N}, search{N}s }} from './{n}Service.js'

export function use{N}s(initial = []) {{
  const [items, setItems] = useState(initial)
  const [query, setQuery] = useState('')
  const add = title => setItems(current => add{N}(current, title))
  const remove = id => setItems(current => delete{N}(current, id))
  return {{ items: search{N}s(items, query), query, setQuery, add, remove }}
}}
""",
    "{N}Page.jsx": """import {N}Form from './{N}Form.jsx'
import {N}List from './{N}List.jsx'
import {{ use{N}s }} from './use{N}s.js'

export default function {N}Page() {{
  const {{ items, query, setQuery, add, remove }} = use{N}s()
  return (
    <section>
      <{N}Form onAdd={{add}} />
      <input value={{query}} onChange={{event => setQuery(event.target.value)}} placeholder="Search {n}s" />
      <{N}List items={{items}} query={{query}} onDelete={{remove}} />
    </section>
  )
}}
""",
}


# Same bugs described the way an end user would, without naming any code.
# Written for this evaluation; these are not Jira content.
VAGUE = {
    "DUM-4": ("Search cannot find my task", "I typed review in the search box and my task does not show, although it is in the list."),
    "DUM-5": ("Blank rows in my task list", "Sometimes an empty entry appears in my tasks after I press the add button."),
    "DUM-6": ("Page refreshes when I add a task", "After pressing Add the whole page reloads and my new task is not there."),
    "DUM-7": ("Delete removes the wrong tasks", "When I delete one task, the others disappear and the one I clicked stays."),
}


def build_repo(variant: str) -> Path:
    """Copy the react app without its answer key.

    "large" adds unrelated feature modules; "lookalike" adds the same number
    of modules that are also about tasks.
    """
    repo = LOCAL / "work" / f"repo_{variant}"
    shutil.rmtree(repo, ignore_errors=True)
    source = ROOT / "react-bug-demo"
    shutil.copytree(source, repo, ignore=shutil.ignore_patterns(
        "node_modules", "dist", "*.md", "package-lock.json"))
    for path in repo.rglob("*.js*"):
        if path.suffix in (".js", ".jsx"):
            text = path.read_text(encoding="utf-8")
            path.write_text(re.sub(r"\s*//\s*BUG-\d+.*", "", text), encoding="utf-8")
    if variant in ("large", "lookalike"):
        for area in AREAS:
            for domain in DOMAINS:
                folder = repo / "src" / "features" / area / domain
                folder.mkdir(parents=True)
                names = {"n": domain, "N": area.title() + domain.title()}
                names["n"] = area + domain.title()
                if variant == "lookalike":
                    names = {"n": names["n"] + "Task", "N": names["N"] + "Task"}
                for file_name, body in DISTRACTORS.items():
                    (folder / file_name.format(**names)).write_text(body.format(**names), encoding="utf-8")
    return repo


def fetch_ticket(ticket_id: str) -> dict:
    path = LOCAL / f"ticket_{ticket_id}.json"
    if not path.exists():
        from app.agents.jira_ingestion import agent as ji
        # Names only: the evaluation does not download attachments.
        ji.get_attachment_details = lambda items, *a, **k: [
            {"filename": i.get("filename"), "file_type": i.get("mimeType")} for i in items or []]
        data = ji.get_ticket_details(ticket_id, os.getenv("JIRA_DOMAIN"), os.getenv("JIRA_EMAIL"),
                                     os.getenv("JIRA_TOKEN"), ji.get_jira_auth_mode())
        path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return json.loads(path.read_text(encoding="utf-8"))


def jira_analysis(ticket_id: str, ticket: dict, style: str) -> dict:
    suffix = "" if style == "jira" else f"_{style}"
    path = LOCAL / f"analysis_{ticket_id}{suffix}.json"
    if not path.exists():
        from app.agents.jira_analysis.agent import run_jira_analysis
        with contextlib.redirect_stdout(io.StringIO()):
            result = run_jira_analysis({"ticket_id": ticket_id, "jira_raw_data": ticket})
        if not result.get("analysis_report"):
            raise RuntimeError(f"Jira analysis failed for {ticket_id}: {result.get('error')}")
        path.write_text(json.dumps(result["analysis_report"], indent=2), encoding="utf-8")
    return json.loads(path.read_text(encoding="utf-8"))


class RecordingLLM:
    def __init__(self, inner):
        self.inner, self.prompts, self.failures = inner, [], []

    def bind_tools(self, tools, **kwargs):
        self.inner = self.inner.bind_tools(tools, **kwargs)
        return self

    def invoke(self, messages):
        self.prompts.append("\n".join(str(m.content) for m in messages))
        try:
            return self.inner.invoke(messages)
        except Exception as exc:
            self.failures.append(f"{type(exc).__name__}: {exc}"[:300])
            raise


def run_one(ticket_id: str, repo: Path, ticket: dict, analysis: dict) -> dict:
    from app.agents.code_analysis_agent.code_analysis import run_code_analysis
    from app.agents.code_analysis_agent.llm import build_llm
    llm = RecordingLLM(build_llm())
    os.environ["BASE_ROOT_DIRECTORY"] = str(repo)
    os.environ["CODE_ANALYSIS_ARTIFACTS_FOLDER"] = str(LOCAL / "work" / "artifacts")
    os.environ["PROJECT_NAME"] = repo.name
    started = time.time()
    with contextlib.redirect_stdout(io.StringIO()):
        out = run_code_analysis(
            {"ticket_id": ticket_id, "jira_raw_data": ticket, "analysis_report": analysis}, llm)
    report = out.get("code_analysis_report") or {}
    expected = CASES[ticket_id]
    seed_search = llm.prompts[0].split("SEARCH HINTS")[-1].split("<ticket>")[0] if llm.prompts else ""
    problem = report.get("single_problem_file") or {}
    return {
        "seconds": round(time.time() - started, 1),
        "model_calls": len(llm.prompts),
        "llm_failures": llm.failures,
        "tokens": (report.get("llm_usage") or {}).get("total_tokens"),
        "status": report.get("investigation_status"),
        "confidence": report.get("confidence"),
        "change_required": report.get("code_change_required"),
        "file": problem.get("file"),
        "line_range": problem.get("line_range"),
        "fix": problem.get("code_fix_suggestion"),
        "expected_file_in_first_search": expected["file"] in seed_search,
        "errors": [n for n in report.get("notes", []) if n.startswith("ERROR")],
        "score": score_case(report, expected),
    }


def summarise(results: dict) -> None:
    print(f"\n{'variant':7} {'runs':>4} {'degraded':>8} {'file':>5} {'line':>5} {'flag':>5} {'fix':>5} {'calls':>6} {'tokens':>7} {'secs':>6}")
    for variant in dict.fromkeys(k.split("|")[0] for k in results):
        runs = [r for k, r in results.items() if k.split("|")[0] == variant]
        mean = lambda key: sum(r[key] or 0 for r in runs) / len(runs)
        hits = lambda key: sum(r["score"][key] for r in runs)
        print(f"{variant:16} {len(runs):4} {sum(bool(r['errors']) for r in runs):8} {hits('file_hit'):5} "
              f"{hits('line_overlap'):5} {hits('change_flag_correct'):5} {hits('fix_matches'):5} "
              f"{mean('model_calls'):6.1f} {mean('tokens'):7.0f} {mean('seconds'):6.1f}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--pause", type=float, default=5, help="seconds between runs (rate limits)")
    parser.add_argument("--tickets", choices=["jira", "vague"], default="jira")
    parser.add_argument("--variants", nargs="+", default=["small", "large"])
    args = parser.parse_args()

    LOCAL.mkdir(exist_ok=True)
    (LOCAL / ".gitignore").write_text("*\n", encoding="utf-8")
    results_path = LOCAL / "results.json"
    results = json.loads(results_path.read_text(encoding="utf-8")) if results_path.exists() else {}

    tickets = {t: fetch_ticket(t) for t in CASES}
    if args.tickets == "vague":
        tickets = {t: {**tickets[t], "Summary": VAGUE[t][0], "Description": VAGUE[t][1]} for t in CASES}
    analyses = {t: jira_analysis(t, tickets[t], args.tickets) for t in CASES}
    for variant in args.variants:
        repo = build_repo(variant)
        print(variant, "source files:", sum(1 for p in repo.rglob("*") if p.is_file()), flush=True)
        for repeat in range(args.repeats):
            for ticket_id in CASES:
                label = variant if args.tickets == "jira" else f"{variant}-vague"
                key = f"{label}|{ticket_id}|{repeat}"
                if key in results:
                    continue
                run = run_one(ticket_id, repo, tickets[ticket_id], analyses[ticket_id])
                if run["status"] == "analysis_failed":
                    # usually quota: not a wrong answer, so do not record it
                    summarise(results)
                    sys.exit(f"Stopped at {key}: {run['errors'][:1]}\nRun again later to continue.")
                results[key] = run
                results_path.write_text(json.dumps(results, indent=2), encoding="utf-8")
                print(key, run["status"], run["file"], run["line_range"], run["score"],
                      f"calls={run['model_calls']} {run['seconds']}s", run["errors"][:1], flush=True)
                time.sleep(args.pause)
    summarise(results)


if __name__ == "__main__":
    main()
