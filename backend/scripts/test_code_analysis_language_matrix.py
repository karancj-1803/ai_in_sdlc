"""Create 5-file, bug-injected projects for every registered code-analysis language.

This is a deterministic harness: each project is indexed, searched, and investigated
with a scripted LLM that opens the known buggy source and returns a final report.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.agents.code_analysis_agent.agent import investigate
from app.agents.code_analysis_agent.indexer import RepositoryIndexer
from app.agents.code_analysis_agent.language_registry import LANGUAGE_SPECS
from app.agents.code_analysis_agent.repo_index import RepoIndex

OUTPUT_ROOT = ROOT / "app" / "agents" / "code_analysis_agent" / "language_test_projects"


def project_files(language: str, ext: str) -> dict[str, str]:
    name = "BugSource"
    support = {
        ".py": (
            ("model.py", "class Order:\n    def __init__(self, quantity):\n        self.quantity = quantity\n"),
            ("service.py", "from model import Order\n\ndef make_order(quantity):\n    return Order(quantity)\n"),
            ("config.py", "MIN_QUANTITY = 1\nMAX_QUANTITY = 100\n"),
            ("main.py", "from service import make_order\n\norder = make_order(0)\nprint(order.quantity)\n"),
        ),
        ".java": (
            ("Model.java", "public class Model {\n  private int quantity;\n  public void setQuantity(int q) { quantity = q; }\n}"),
            ("Service.java", "public class Service {\n  public int normalize(int quantity) { return quantity; }\n}"),
            ("Config.java", "public class Config {\n  public static final int MIN_QUANTITY = 1;\n}"),
            ("Main.java", "public class Main {\n  public static void main(String[] args) { System.out.println(0); }\n}"),
        ),
    }

    if ext in (".asp", ".inc"):
        bug = "<%\nFunction CalculateTotal(quantity, unitPrice)\n  ' BUG_LIMIT: zero quantity is accepted\n  If quantity >= 0 Then\n    CalculateTotal = quantity * unitPrice\n  Else\n    CalculateTotal = 0\n  End If\nEnd Function\n%>\n"
        bug_file = "BugSource.asp" if ext == ".asp" else "BugSource.inc"
        extra = (("Model.inc", "<%\nDim Quantity\nQuantity = 0\n%>\n"), ("Service.inc", "<%\nFunction Normalize(value)\nNormalize = value\nEnd Function\n%>\n"), ("Config.inc", "<%\nConst MIN_QUANTITY = 1\n%>\n"), ("Main.asp", "<%\nResponse.Write 0\n%>\n"))
    elif ext in (".js", ".mjs", ".cjs"):
        bug = "export function calculateTotal(quantity, unitPrice) {\n  // BUG_LIMIT: zero quantity is accepted\n  if (quantity >= 0) {\n    return quantity * unitPrice;\n  }\n  return 0;\n}\n"
        bug_file = "BugSource.js"
        extra = (("model.js", "export class Order {\n  constructor(quantity) { this.quantity = quantity; }\n}\n"), ("service.js", "import { calculateTotal } from './BugSource.js';\nexport function charge(q, p) { return calculateTotal(q, p); }\n"), ("config.js", "export const MIN_QUANTITY = 1;\n"), ("main.js", "console.log(0);\n"))
    elif ext in (".ts", ".tsx", ".jsx"):
        bug = "export function calculateTotal(quantity: number, unitPrice: number): number {\n  // BUG_LIMIT: zero quantity is accepted\n  if (quantity >= 0) {\n    return quantity * unitPrice;\n  }\n  return 0;\n}\n"
        bug_file = "BugSource.ts"
        extra = (("model.ts", "export interface Order { quantity: number; }\n"), ("service.ts", "import { calculateTotal } from './BugSource';\nexport const charge = (q: number, p: number) => calculateTotal(q, p);\n"), ("config.ts", "export const MIN_QUANTITY = 1;\n"), ("main.ts", "console.log(0);\n"))
    elif ext in (".py", ".pyw", ".pyi"):
        bug = "def calculate_total(quantity, unit_price):\n    # BUG_LIMIT: zero quantity is accepted\n    if quantity >= 0:\n        return quantity * unit_price\n    return 0\n"
        bug_file = "BugSource.py"
        extra = support[".py"]
    elif ext == ".java":
        bug = "public class BugSource {\n  // BUG_LIMIT: zero quantity is accepted\n  public static int calculateTotal(int quantity, int unitPrice) {\n    if (quantity >= 0) {\n      return quantity * unitPrice;\n    }\n    return 0;\n  }\n}\n"
        bug_file = "BugSource.java"
        extra = support[".java"]
    elif ext == ".cs":
        bug = "public class BugSource {\n  // BUG_LIMIT: zero quantity is accepted\n  public static int CalculateTotal(int quantity, int unitPrice) {\n    if (quantity >= 0) { return quantity * unitPrice; }\n    return 0;\n  }\n}\n"
        bug_file = "BugSource.cs"
        extra = (("Model.cs", "public class Model { public int Quantity; }\n"), ("Service.cs", "public class Service { public int Normal(int q) { return q; } }\n"), ("Config.cs", "public class Config { public const int MIN_QUANTITY = 1; }\n"), ("Main.cs", "public class Main { static void Main() { System.Console.WriteLine(0); } }\n"))
    elif ext in (".c", ".h", ".cc", ".cpp", ".cxx", ".hpp", ".hxx"):
        bug = "int calculateTotal(int quantity, int unitPrice) {\n  // BUG_LIMIT: zero quantity is accepted\n  if (quantity >= 0) {\n    return quantity * unitPrice;\n  }\n  return 0;\n}\n"
        bug_file = "BugSource.cpp"
        extra = (("model.h", "struct Order { int quantity; };\n"), ("service.cpp", "int normalize(int q) { return q; }\n"), ("config.h", "const int MIN_QUANTITY = 1;\n"), ("main.cpp", "int main() { return 0; }\n"))
    elif ext == ".go":
        bug = "package main\n\n// BUG_LIMIT: zero quantity is accepted\nfunc CalculateTotal(quantity int, unitPrice int) int {\n  if quantity >= 0 {\n    return quantity * unitPrice\n  }\n  return 0\n}\n"
        bug_file = "BugSource.go"
        extra = (("model.go", "package main\ntype Order struct { Quantity int }\n"), ("service.go", "package main\nfunc Normalize(q int) int { return q }\n"), ("config.go", "package main\nconst MinQuantity = 1\n"), ("main.go", "package main\nfunc main() {}\n"))
    elif ext == ".rs":
        bug = "// BUG_LIMIT: zero quantity is accepted\npub fn calculate_total(quantity: i32, unit_price: i32) -> i32 {\n  if quantity >= 0 {\n    quantity * unit_price\n  } else {\n    0\n  }\n}\n"
        bug_file = "BugSource.rs"
        extra = (("model.rs", "pub struct Order { pub quantity: i32 }\n"), ("service.rs", "pub fn normalize(q: i32) -> i32 { q }\n"), ("config.rs", "pub const MIN_QUANTITY: i32 = 1;\n"), ("main.rs", "fn main() {}\n"))
    elif ext in (".php", ".phtml"):
        bug = "<?php\n// BUG_LIMIT: zero quantity is accepted\nfunction calculateTotal($quantity, $unitPrice) {\n  if ($quantity >= 0) {\n    return $quantity * $unitPrice;\n  }\n  return 0;\n}\n"
        bug_file = "BugSource.php"
        extra = (("model.php", "<?php\nclass Order { public $quantity; }\n"), ("service.php", "<?php\nfunction normalize($q) { return $q; }\n"), ("config.php", "<?php\n$MIN_QUANTITY = 1;\n"), ("main.php", "<?php\necho 0;\n"))
    elif ext in (".rb", ".rake"):
        bug = "# BUG_LIMIT: zero quantity is accepted\ndef calculate_total(quantity, unit_price)\n  if quantity >= 0\n    quantity * unit_price\n  else\n    0\n  end\nend\n"
        bug_file = "BugSource.rb"
        extra = (("model.rb", "class Order\n  attr_accessor :quantity\nend\n"), ("service.rb", "def normalize(q)\n  q\nend\n"), ("config.rb", "MIN_QUANTITY = 1\n"), ("main.rb", "puts 0\n"))
    elif ext in (".kt", ".kts"):
        bug = "// BUG_LIMIT: zero quantity is accepted\nfun calculateTotal(quantity: Int, unitPrice: Int): Int {\n  if (quantity >= 0) {\n    return quantity * unitPrice\n  }\n  return 0\n}\n"
        bug_file = "BugSource.kt"
        extra = (("Model.kt", "data class Order(val quantity: Int)\n"), ("Service.kt", "fun normalize(q: Int) = q\n"), ("Config.kt", "const val MIN_QUANTITY = 1\n"), ("Main.kt", "fun main() { println(0) }\n"))
    elif ext == ".swift":
        bug = "// BUG_LIMIT: zero quantity is accepted\nfunc calculateTotal(quantity: Int, unitPrice: Int) -> Int {\n  if quantity >= 0 {\n    return quantity * unitPrice\n  }\n  return 0\n}\n"
        bug_file = "BugSource.swift"
        extra = (("Model.swift", "struct Order { var quantity: Int }\n"), ("Service.swift", "func normalize(_ q: Int) -> Int { q }\n"), ("Config.swift", "let minQuantity = 1\n"), ("main.swift", "print(0)\n"))
    elif ext == ".scala":
        bug = "object BugSource {\n  // BUG_LIMIT: zero quantity is accepted\n  def calculateTotal(quantity: Int, unitPrice: Int): Int = {\n    if (quantity >= 0) quantity * unitPrice else 0\n  }\n}\n"
        bug_file = "BugSource.scala"
        extra = (("Model.scala", "case class Order(quantity: Int)\n"), ("Service.scala", "object Service { def normalize(q: Int) = q }\n"), ("Config.scala", "object Config { val minQuantity = 1 }\n"), ("Main.scala", "object Main extends App { println(0) }\n"))
    elif ext == ".dart":
        bug = "// BUG_LIMIT: zero quantity is accepted\nint calculateTotal(int quantity, int unitPrice) {\n  if (quantity >= 0) {\n    return quantity * unitPrice;\n  }\n  return 0;\n}\n"
        bug_file = "BugSource.dart"
        extra = (("model.dart", "class Order { int quantity; Order(this.quantity); }\n"), ("service.dart", "int normalize(int q) => q;\n"), ("config.dart", "const minQuantity = 1;\n"), ("main.dart", "void main() { print(0); }\n"))
    elif ext == ".r":
        bug = "# BUG_LIMIT: zero quantity is accepted\ncalculate_total <- function(quantity, unit_price) {\n  if (quantity >= 0) {\n    return(quantity * unit_price)\n  }\n  return(0)\n}\n"
        bug_file = "BugSource.R"
        extra = (("model.R", "Order <- setClass('Order', slots=c(quantity='numeric'))\n"), ("service.R", "normalize <- function(q) q\n"), ("config.R", "MIN_QUANTITY <- 1\n"), ("main.R", "print(0)\n"))
    elif ext in (".sh", ".bash", ".zsh", ".ksh"):
        bug = "#!/bin/bash\n# BUG_LIMIT: zero quantity is accepted\ncalculate_total() {\n  quantity=$1\n  if [ \"$quantity\" -ge 0 ]; then\n    echo \"$((quantity * $2))\"\n  else\n    echo 0\n  fi\n}\n"
        bug_file = "BugSource.sh"
        extra = (("model.sh", "QUANTITY=0\n"), ("service.sh", "normalize() { echo \"$1\"; }\n"), ("config.sh", "MIN_QUANTITY=1\n"), ("main.sh", "#!/bin/bash\necho 0\n"))
    elif ext in (".ps1", ".psm1", ".psd1"):
        bug = "# BUG_LIMIT: zero quantity is accepted\nfunction Get-Total {\n  param([int]$Quantity, [int]$UnitPrice)\n  if ($Quantity -ge 0) {\n    return $Quantity * $UnitPrice\n  }\n  return 0\n}\n"
        bug_file = "BugSource.ps1"
        extra = (("Model.ps1", "$Quantity = 0\n"), ("Service.ps1", "function Normalize($q) { return $q }\n"), ("Config.ps1", "$MinQuantity = 1\n"), ("Main.ps1", "Write-Output 0\n"))
    elif ext in (".html", ".htm"):
        bug = "<div id=\"order-total\">\n  <!-- BUG_LIMIT: zero quantity is accepted -->\n  <span data-min-quantity=\"0\">Total</span>\n  <script>\n    const quantity = 0;\n    if (quantity >= 0) {\n      console.log(quantity);\n    }\n  </script>\n</div>\n"
        bug_file = "BugSource.html"
        extra = (("model.html", "<section id=\"model\"></section>\n"), ("service.html", "<section id=\"service\"></section>\n"), ("config.html", "<meta name=\"min-quantity\" content=\"1\">\n"), ("main.html", "<!doctype html><main>Order</main>\n"))
    elif ext in (".css", ".scss", ".sass", ".less"):
        bug = "/* BUG_LIMIT: zero quantity is accepted */\n.order-total {\n  display: block;\n  min-width: 0px;\n}\n.order-row[data-quantity=\"0\"] {\n  opacity: 1;\n}\n"
        bug_file = "BugSource.css"
        extra = (("model.css", ".order { margin: 0; }\n"), ("service.css", ".service { display: block; }\n"), ("config.css", ":root { --min-quantity: 1; }\n"), ("main.css", "body { font-family: sans-serif; }\n"))
    elif ext in (".xml", ".xsd", ".xsl", ".xslt", ".config"):
        bug = "<order>\n  <!-- BUG_LIMIT: zero quantity is accepted -->\n  <quantity unit=\"count\">0</quantity>\n  <price currency=\"USD\">10</price>\n  <total>0</total>\n</order>\n"
        bug_file = "BugSource.xml"
        extra = (("model.xml", "<model><order /></model>\n"), ("service.xml", "<service><calculate /></service>\n"), ("config.xml", "<config><minQuantity>1</minQuantity></config>\n"), ("main.xml", "<main><order /></main>\n"))
    elif ext == ".sql":
        bug = "-- BUG_LIMIT: zero quantity is accepted\nSELECT quantity, unit_price,\n       quantity * unit_price AS total\nFROM orders\nWHERE quantity >= 0;\n"
        bug_file = "BugSource.sql"
        extra = (("model.sql", "CREATE TABLE orders (quantity INT, unit_price DECIMAL);\n"), ("service.sql", "SELECT * FROM orders;\n"), ("config.sql", "INSERT INTO orders VALUES (0, 10);\n"), ("main.sql", "SELECT COUNT(*) FROM orders;\n"))
    elif ext in (".json", ".yml", ".yaml", ".toml"):
        bug = json.dumps({"quantity": 0, "unitPrice": 10, "bugLimit": "zero quantity is accepted", "minimumQuantity": 0}, indent=2) + "\n"
        bug_file = "BugSource.json" if ext == ".json" else ("BugSource.yaml" if ext in (".yml", ".yaml") else "BugSource.toml")
        if ext in (".yml", ".yaml"):
            bug = "# BUG_LIMIT: zero quantity is accepted\nquantity: 0\nunitPrice: 10\nminimumQuantity: 1\n"
        elif ext == ".toml":
            bug = "# BUG_LIMIT: zero quantity is accepted\nquantity = 0\nunitPrice = 10\nminimumQuantity = 1\n"
        extra = (("model.json", "{\"order\": {\"quantity\": 0}}\n"), ("service.json", "{\"charge\": true}\n"), ("config.json", "{\"minimumQuantity\": 1}\n"), ("main.json", "{\"status\": \"ready\"}\n"))
        if ext in (".yml", ".yaml"):
            extra = (("model.yaml", "order:\n  quantity: 0\n"), ("service.yaml", "charge: true\n"), ("config.yaml", "minimumQuantity: 1\n"), ("main.yaml", "status: ready\n"))
        elif ext == ".toml":
            extra = (("model.toml", "[order]\nquantity = 0\n"), ("service.toml", "charge = true\n"), ("config.toml", "minimumQuantity = 1\n"), ("main.toml", "status = \"ready\"\n"))
    elif ext in (".md", ".markdown"):
        bug = "# Order Total\n\n## BUG_LIMIT: zero quantity is accepted\n\nThe current rule accepts quantity 0.\n\nExpected: quantity must be greater than zero.\n"
        bug_file = "BugSource.md"
        extra = (("model.md", "# Model\n\nOrder quantity is stored here.\n"), ("service.md", "# Service\n\nCalculate the order total.\n"), ("config.md", "# Config\n\nMinimum quantity: 1.\n"), ("main.md", "# Main\n\nDisplay the order total.\n"))
    else:
        bug = "// BUG_LIMIT: zero quantity is accepted\ncalculateTotal(quantity, unitPrice) {\n  if (quantity >= 0) return quantity * unitPrice;\n  return 0;\n}\n"
        bug_file = f"BugSource{ext}"
        extra = ((f"model{ext}", "// Model\nquantity = 0\n"), (f"service{ext}", "// Service\ncalculate = true\n"), (f"config{ext}", "// Config\nminimumQuantity = 1\n"), (f"main{ext}", "// Main\nprint(0)\n"))

    result = {bug_file: bug}
    result.update(dict(extra))
    return result


def pad_project(files: dict[str, str], ext: str) -> dict[str, str]:
    target = 25
    current = sum(len(text.splitlines()) for text in files.values())

    if ext == ".json":
        for filename, text in list(files.items()):
            if filename.startswith("BugSource"):
                data = json.loads(text)
                missing = max(0, target - current)
                for number in range(missing):
                    data[f"testPadding{number + 1}"] = number + 1
                files[filename] = json.dumps(data, indent=2) + "\n"
                break
    else:
        padding = max(0, target - current)
        if padding:
            if ext in (".html", ".htm", ".xml", ".xsd", ".xsl", ".xslt", ".config"):
                comment = "<!-- test padding -->"
            elif ext in (".css", ".scss", ".sass", ".less"):
                comment = "/* test padding */"
            elif ext in (".sql", ".asp", ".inc"):
                comment = "-- test padding" if ext == ".sql" else "' test padding"
            elif ext in (".ps1", ".psm1", ".psd1"):
                comment = "# test padding"
            elif ext in (".md", ".markdown"):
                comment = "Test padding line."
            elif ext in (".yml", ".yaml", ".toml"):
                comment = "# test padding"
            elif ext in (".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx", ".java", ".cs", ".c", ".h", ".cc", ".cpp", ".cxx", ".hpp", ".hxx", ".go", ".rs", ".php", ".phtml", ".kt", ".kts", ".swift", ".scala", ".dart"):
                comment = "// test padding"
            else:
                comment = "# test padding"

            last_name = next(reversed(files))
            files[last_name] = files[last_name].rstrip("\n") + "\n" + "\n".join(comment for _ in range(padding)) + "\n"

    return files


class ScriptedLLM:
    def __init__(self, replies):
        self.replies = list(replies)
        self.prompts = []

    def invoke(self, prompt):
        self.prompts.append(prompt)
        return self.replies.pop(0)


def line_for_bug(text: str) -> int:
    for number, line in enumerate(text.splitlines(), 1):
        if "BUG_LIMIT" in line:
            return number
    return 1


def final_answer(language: str, bug_file: str, bug_line: int, end_line: int, chain_id: str | None = None) -> dict:
    return {
        "status": "confirmed",
        "confidence": 92,
        "root_cause": f"The {language} bug-source implementation accepts quantity zero instead of requiring a positive quantity.",
        "primary_location": {"file": bug_file, "start_line": bug_line, "end_line": end_line},
        "evidence": [{"file": bug_file, "start_line": bug_line, "end_line": end_line,
                      "explanation": "This source contains the injected BUG_LIMIT defect and the incorrect boundary rule."}],
        "call_chain": [chain_id] if chain_id else [bug_file],
        "affected_functions": [chain_id] if chain_id else [bug_file],
        "affected_files": [bug_file],
        "proposed_fix": {"strategy": "Change the quantity boundary check", "minimum_safe_change": "Require quantity to be greater than zero.",
                         "code_change": "Use a strictly positive quantity check (quantity > 0).", "risks": ["Existing callers may need validation"]},
        "alternatives": [{"cause": "Unit price calculation", "why_rejected": "The multiplication is not the reported boundary defect."}],
        "impact": {"level": "medium", "affected_screens": ["order entry"], "notes": "Zero-quantity orders may be accepted."},
        "validation_steps": ["Test quantity zero", "Test quantity one", "Test negative quantity"],
    }


def main() -> int:
    OUTPUT_ROOT.mkdir(parents=True, exist_ok=True)
    reports = []

    for spec in LANGUAGE_SPECS:
        ext = spec.extensions[0]
        project_dir = OUTPUT_ROOT / spec.name
        project_dir.mkdir(parents=True, exist_ok=True)

        for existing in project_dir.iterdir():
            if existing.is_file():
                existing.unlink()

        files = project_files(spec.name, ext)
        files = pad_project(files, ext)
        for filename, content in files.items():
            (project_dir / filename).write_text(content, encoding="utf-8")

        bug_file = next(name for name in files if name.startswith("BugSource"))
        bug_text = files[bug_file]
        bug_line = line_for_bug(bug_text)
        bug_end = min(len(bug_text.splitlines()), bug_line + 3)
        total_lines = sum(len(text.splitlines()) for text in files.values())

        artifact_dir = OUTPUT_ROOT / f"{spec.name}_artifacts"
        artifact_dir.mkdir(parents=True, exist_ok=True)
        RepositoryIndexer(project_dir).save(artifact_dir)
        index = RepoIndex.load(artifact_dir, project_dir)

        bug_function_ids = [fid for fid, meta in index.function_index.items() if meta.get("file") == bug_file]
        chain_id = bug_function_ids[0] if bug_function_ids else None

        search_query = f"BUG_LIMIT zero quantity accepted {bug_file}"
        replies = [
            json.dumps({"thought": "Search for the boundary defect", "action": "search_code", "args": {"query": search_query}}),
            json.dumps({"thought": "Open the injected defect", "action": "read_lines", "args": {"file": bug_file, "start": bug_line, "end": bug_end}}),
            json.dumps({"action": "final", "answer": final_answer(spec.name, bug_file, bug_line, bug_end, chain_id)}),
        ]
        llm = ScriptedLLM(replies)
        result = investigate(
            {"summary": "Zero-quantity orders are accepted when they should be rejected", "description": "A BUG_LIMIT boundary defect accepts quantity zero and returns an invalid order total."},
            index,
            llm,
            max_steps=3,
            propose_fix=True,
        )

        bug_search_hits = index.search(search_query)
        bug_search_hit = any(hit.get("file") == bug_file for hit in bug_search_hits)
        report = {
            "language": spec.name,
            "parser": spec.parser,
            "extension": ext,
            "project_directory": str(project_dir.relative_to(ROOT)).replace("\\", "/"),
            "file_count": len(files),
            "total_line_count": total_lines,
            "bug_file": bug_file,
            "bug_line": bug_line,
            "problem_summary": "Zero-quantity orders are accepted when they should be rejected",
            "problem_description": "A BUG_LIMIT boundary defect accepts quantity zero and returns an invalid order total.",
            "indexed_file_count": len(index.file_index),
            "indexed_function_count": len(index.function_index),
            "bug_search_hit": bug_search_hit,
            "investigation_status": result.get("status"),
            "confidence": result.get("confidence"),
            "evidence_count": len(result.get("evidence") or []),
            "code_change_required": result.get("code_change_required"),
            "root_cause": result.get("root_cause"),
            "errors": result.get("errors"),
            "search_results": bug_search_hits,
            "agent_output": result,
            "agent_actions": replies,
        }
        reports.append(report)

        project_output = {
            "problem_summary": report["problem_summary"],
            "problem_description": report["problem_description"],
            "bug_location": {"file": report["bug_file"], "line": report["bug_line"]},
            "search_results": report["search_results"],
            "code_analysis_agent_output": report["agent_output"],
        }
        (project_dir / "code_analysis_output.json").write_text(
            json.dumps(project_output, indent=2), encoding="utf-8"
        )

        project_md = [
            f"# Code Analysis Agent Output: {spec.name}",
            "",
            f"- Problem summary: {report['problem_summary']}",
            f"- Problem description: {report['problem_description']}",
            f"- Bug location: `{report['bug_file']}:{report['bug_line']}`",
            f"- Indexed files/functions: {report['indexed_file_count']}/{report['indexed_function_count']}",
            "",
            "## Search Results",
            "",
            "```json",
            json.dumps(report["search_results"], indent=2),
            "```",
            "",
            "## Code Analysis Agent Output",
            "",
            "```json",
            json.dumps(report["agent_output"], indent=2),
            "```",
        ]
        (project_dir / "code_analysis_output.md").write_text("\n".join(project_md), encoding="utf-8")

    (OUTPUT_ROOT / "language_matrix_report.json").write_text(json.dumps(reports, indent=2), encoding="utf-8")

    lines = ["# Code Analysis Agent Language Matrix", "", "| Language | Extension | Files | Lines | Indexed files/functions | Bug search | Investigation | Evidence |", "|---|---|---:|---:|---:|---|---|---:|"]
    for report in reports:
        lines.append(
            f"| {report['language']} | {report['extension']} | {report['file_count']} | {report['total_line_count']} | "
            f"{report['indexed_file_count']}/{report['indexed_function_count']} | {'PASS' if report['bug_search_hit'] else 'FAIL'} | "
            f"{report['investigation_status']} ({report['confidence']}%) | {report['evidence_count']} |"
        )
    lines.extend(["", "## Project and Bug Summary", ""])
    for report in reports:
        lines.extend([
            f"### {report['language']} ({report['extension']})",
            f"- Project: `{report['project_directory']}`",
            f"- Files: {report['file_count']}; source lines: {report['total_line_count']}",
            f"- Problem: {report['problem_summary']}",
            f"- Description: {report['problem_description']}",
            f"- Injected bug: `{report['bug_file']}:{report['bug_line']}`",
            f"- Result: **{report['investigation_status']}**; evidence count: {report['evidence_count']}; indexed files/functions: {report['indexed_file_count']}/{report['indexed_function_count']}",
            f"- Root cause: {report['root_cause']}",
            "",
            "#### Search Results",
            "",
            "```json",
            json.dumps(report["search_results"], indent=2),
            "```",
            "",
            "#### Code Analysis Agent Output",
            "",
            "```json",
            json.dumps(report["agent_output"], indent=2),
            "```",
            "",
        ])

    (OUTPUT_ROOT / "language_matrix_report.md").write_text("\n".join(lines), encoding="utf-8")
    print(json.dumps({"report": str(OUTPUT_ROOT / "language_matrix_report.md"), "languages_tested": len(reports)}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
