import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.agents.code_analysis_agent import indexer as indexer_module
from app.agents.code_analysis_agent import treesitter_functions as ts
from app.agents.code_analysis_agent.indexer import RepositoryIndexer

JAVA = """package shop;

public class Orders {
    @Override
    public int total(int a) {
        if (a > 0) {
            return a;
        }
        return 0;
    }

    Orders() {
        this.x = 1;
    }
}
"""

CSHARP = """namespace Shop {
    public class Repo {
        public void Add(string x) => items.Add(x);
        public bool Has(string x) => items.Contains(x);

        public string Find(string email)
        {
            foreach (var item in items) {
                if (item == email) { return item; }
            }
            return null;
        }
    }
}
"""

PHP = """<?php
function label($x) {
    return strtoupper($x);
}

class Cart {
    public function total($items) {
        return count($items);
    }
}
"""


def _need_tree_sitter(test):
    if not ts.supported(".java") or not ts.supported(".cs") or not ts.supported(".php"):
        test.skipTest("tree-sitter and its Java, C# and PHP grammars are not installed")


class TreeSitterFunctionTests(unittest.TestCase):
    def test_java_methods_and_constructors_have_exact_ranges(self):
        _need_tree_sitter(self)
        found = {name: (start, end) for name, start, end, _ in ts.find_functions(".java", JAVA)}
        self.assertEqual(found["total"], (4, 10))  # the annotation belongs to the method
        self.assertEqual(found["Orders"], (12, 14))
        self.assertNotIn("if", found)  # a statement that looks like a method is not one

    def test_csharp_expression_bodied_methods_are_found(self):
        _need_tree_sitter(self)
        found = {name: (start, end) for name, start, end, _ in ts.find_functions(".cs", CSHARP)}
        self.assertEqual(found["Add"], (3, 3))
        self.assertEqual(found["Has"], (4, 4))
        self.assertEqual(found["Find"], (6, 12))
        self.assertNotIn("foreach", found)

    def test_php_functions_and_methods_start_on_their_own_line(self):
        _need_tree_sitter(self)
        found = {name: (start, end) for name, start, end, _ in ts.find_functions(".php", PHP)}
        self.assertEqual(found["label"], (2, 4))  # not line 1, which holds only <?php
        self.assertEqual(found["total"], (7, 9))

    def test_body_text_is_the_whole_function(self):
        _need_tree_sitter(self)
        body = next(b for name, _, _, b in ts.find_functions(".java", JAVA) if name == "total")
        self.assertTrue(body.rstrip().endswith("}"))
        self.assertIn("return 0;", body)

    def test_a_file_with_a_syntax_error_still_yields_the_functions_that_parse(self):
        _need_tree_sitter(self)
        broken = JAVA.replace("return 0;", "return 0")  # missing semicolon
        names = [name for name, _, _, _ in ts.find_functions(".java", broken)]
        self.assertIn("total", names)
        self.assertIn("Orders", names)

    def test_unsupported_extension_and_missing_package_give_none(self):
        self.assertIsNone(ts.find_functions(".rb", "def a; end"))
        with patch.dict(ts._PARSERS, {".java": None}):
            self.assertIsNone(ts.find_functions(".java", JAVA))

    def test_non_ascii_source_keeps_line_numbers(self):
        _need_tree_sitter(self)
        source = "class A {\n    // café über\n    void f() {\n    }\n}\n"
        found = {name: (start, end) for name, start, end, _ in ts.find_functions(".java", source)}
        self.assertEqual(found["f"], (3, 4))


class TreeSitterSyntaxTests(unittest.TestCase):
    def test_syntax_error_names_the_broken_spot_and_line(self):
        _need_tree_sitter(self)
        self.assertEqual(ts.syntax_error(".cs", CSHARP), "ok")
        message = ts.syntax_error(".cs", CSHARP.replace("return null;", "return null"))
        self.assertIn("line", message)
        self.assertNotEqual(message, "ok")
        php = ts.syntax_error(".php", PHP.replace("return strtoupper($x);", "return strtoupper($x)"))
        self.assertIn("line 3", php)
        self.assertEqual(ts.syntax_error(".php", "<html><?php echo 1; ?></html>"), "ok")  # inline HTML is fine

    def test_unsupported_extension_or_missing_package_give_none(self):
        self.assertIsNone(ts.syntax_error(".rb", "x"))
        with patch.dict(ts._PARSERS, {".cs": None}):
            self.assertIsNone(ts.syntax_error(".cs", CSHARP))

    def test_patches_to_csharp_and_php_are_checked_through_validate_structure(self):
        _need_tree_sitter(self)
        from app.agents.code_development.agent import CodingAgent
        agent = CodingAgent()
        self.assertEqual(agent.validate_structure(Path("Repo.cs"), CSHARP, CSHARP.replace("Add", "Append"))["warnings"], [])
        broken_cs = CSHARP.replace("return null;", "return null")  # balanced brackets: only a parser sees it
        self.assertTrue(any("no longer parses" in w
                            for w in agent.validate_structure(Path("Repo.cs"), CSHARP, broken_cs)["warnings"]))
        broken_php = PHP.replace("return count($items);", "return count($items)")
        self.assertTrue(any("no longer parses" in w
                            for w in agent.validate_structure(Path("cart.php"), PHP, broken_php)["warnings"]))
        # a file that was already broken is not blamed on the patch
        self.assertEqual(agent.validate_structure(Path("Repo.cs"), broken_cs, broken_cs + "\n")["warnings"], [])

    def test_without_tree_sitter_csharp_is_not_judged(self):
        from app.agents.code_development import code_checks
        with patch.dict(ts._PARSERS, {".cs": None}):
            self.assertEqual(code_checks.syntax_status(Path("a.cs"), "class A {"), "not checked")


class IndexerUsesTreeSitterTests(unittest.TestCase):
    def _index(self, name, text, use_tree_sitter=True):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / name).write_text(text, encoding="utf-8")
            indexer = RepositoryIndexer(root)
            if use_tree_sitter:
                indexer._process((root / name).resolve())
            else:
                with patch.object(indexer_module, "find_functions", lambda ext, content: None):
                    indexer._process((root / name).resolve())
            return {f["name"]: (f["start_line"], f["end_line"], f["type"], f["lang"])
                    for f in indexer.function_index.values()}

    def test_indexer_registers_tree_sitter_functions_with_the_same_kind_and_language(self):
        _need_tree_sitter(self)
        found = self._index("Repo.cs", CSHARP)
        self.assertEqual(found["Add"], (3, 3, "CSHARP_FUNCTION", "csharp"))
        self.assertEqual(found["Find"][:2], (6, 12))

    def test_indexer_falls_back_to_the_regexes_without_tree_sitter(self):
        found = self._index("Orders.java", JAVA, use_tree_sitter=False)
        self.assertIn("total", found)
        self.assertEqual(found["total"][2:], ("JAVA_FUNCTION", "java"))

    def test_markup_files_that_hold_code_still_use_the_regexes(self):
        # .jsp is Java inside markup: tree-sitter's Java grammar would misread it
        found = self._index("page.jsp", "<%\n    int total(int a) {\n        return a;\n    }\n%>\n")
        self.assertIn("total", found)


if __name__ == "__main__":
    unittest.main()
