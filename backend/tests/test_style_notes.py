"""A style rule can look right and still do nothing because another rule wins.

The model reads both rules and misses it (DUM-32), so the agent works it out and says so.
"""
import pytest

from app.agents.code_analysis_agent.agent import investigate
from app.agents.code_analysis_agent.artifact_manager import ensure_artifacts
from app.agents.code_analysis_agent.repo_index import RepoIndex
from app.agents.code_analysis_agent.repo_tools import RepoTools
from app.agents.code_analysis_agent.style_notes import precedence_notes
from fake_llm import Scripted, location, read, submit

LIST = """export default function List({ tasks }) {
  return tasks.map(task => (
    <li key={task.id} className={task.done ? 'completed' : ''}>
      <small className={task.late ? 'due-date overdue' : 'due-date'}>{task.due}</small>
    </li>
  ))
}
"""
BROKEN = ".overdue {\n  color: red;\n}\n\n.due-date {\n  font-size: 14px;\n  color: grey;\n}\n"


def repo(tmp_path, files):
    for name, text in files.items():
        target = tmp_path / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    return RepoTools(tmp_path)


def notes(tmp_path, files, path="styles.css"):
    return precedence_notes(repo(tmp_path, files), path)


def test_the_overridden_rule_is_named_with_the_winner_and_the_element(tmp_path):
    out = notes(tmp_path, {"List.jsx": LIST, "styles.css": BROKEN})
    assert "STYLE PRECEDENCE" in out
    assert "styles.css:1 `.overdue { color: red }` has no effect" in out
    assert "`.due-date { color: grey }` at styles.css:5 wins" in out
    assert 'class="due-date overdue"' in out and "List.jsx:4" in out


def test_reading_the_component_shows_the_same_note(tmp_path):
    assert "has no effect" in notes(tmp_path, {"List.jsx": LIST, "styles.css": BROKEN}, "List.jsx")


NOTHING = {
    "winning rule is more specific": ".due-date { color: grey; }\n.due-date.overdue { color: red; }\n",
    "later modifier wins as intended": ".due-date { color: grey; }\n.overdue { color: red; }\n",
    "different properties": ".overdue { font-weight: 700; }\n.due-date { color: grey; }\n",
    "same value": ".overdue { color: grey; }\n.due-date { color: grey; }\n",
    "never on one element": ".completed { color: red; }\n.due-date { color: grey; }\n",
    "inside a media query": ".overdue { color: red; }\n@media (max-width: 5px) { .due-date { color: grey; } }\n",
    "descendant selector": ".overdue { color: red; }\nul .due-date { color: grey; }\n",
    "another element type": ".overdue { color: red; }\np.due-date { color: grey; }\n",
    "important beats order": ".overdue { color: red !important; }\n.due-date { color: grey; }\n",
}


@pytest.mark.parametrize("css", NOTHING.values(), ids=NOTHING.keys())
def test_no_note_when_nothing_is_lost(tmp_path, css):
    assert notes(tmp_path, {"List.jsx": LIST, "styles.css": css}) == ""


@pytest.mark.parametrize("name,markup", [
    ("page.html", '<p class="note warning">x</p>\n'),
    ("page.asp", '<p class="note warning"><%= msg %></p>\n'),
    ("Page.jsx", 'const a = <p className={`note ${bad ? "warning" : ""}`}>x</p>\n'),
])
def test_other_ways_of_writing_classes(tmp_path, name, markup):
    css = ".warning { color: red; }\n.note { color: grey; }\n"
    assert "`.warning { color: red }` has no effect" in notes(tmp_path, {name: markup, "styles.css": css})


def test_a_file_without_styles_gets_no_note(tmp_path):
    files = {"List.jsx": LIST, "styles.css": BROKEN, "util.js": "export const a = 1\n"}
    assert notes(tmp_path, files, "util.js") == ""
    assert notes(tmp_path, files, "missing.css") == ""


def test_the_investigator_sees_the_note_when_it_reads_the_stylesheet(tmp_path):
    repo(tmp_path / "src", {"List.jsx": LIST, "styles.css": BROKEN})
    ensure_artifacts(tmp_path / "src", tmp_path / "idx")
    index = RepoIndex.load(tmp_path / "idx", tmp_path / "src")
    done = submit(location("List.jsx", 1, 5), location("List.jsx", 1, 5), status="inconclusive", fixes=[])
    llm = Scripted([read("styles.css"), read("List.jsx")], done)
    investigate({"summary": "late tasks are not red", "description": ""}, index, llm)
    assert "has no effect" in llm.text(1)
