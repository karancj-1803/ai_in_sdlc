import tempfile
import unittest
from pathlib import Path

import pytest

# The old agent under archive/ is not part of the repository.
pytest.importorskip("archive.old_code_analysis_agent")

from archive.old_code_analysis_agent.knowlegde_graph.repository_builder import RepositoryIndexer
from archive.old_code_analysis_agent.knowlegde_graph.repository_search import RepositorySearch
from archive.old_code_analysis_agent.knowlegde_graph.repository_service import RepositoryService


class KnowledgeGraphTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)

    def tearDown(self):
        self.temp_dir.cleanup()

    def write(self, relative_path, content):
        path = self.root / relative_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return path

    def test_build_indexes_symbols_dependencies_and_calls(self):
        self.write("src/main.asp", "<!-- #include virtual=\"/include/header.inc\" -->\n<!--#include file='parts/local.inc'-->\nFunction SubmitOrder(x)\nEnd Function\nSubmitOrder(1)\n")
        self.write("include/header.inc", "Public Sub GlobalHeader\nEnd Sub\n")
        self.write("src/parts/local.inc", "Public Sub LocalHeader\nEnd Sub\n")

        indexer = RepositoryIndexer(self.root)
        artifacts = indexer.build()

        self.assertIn("SubmitOrder", indexer.known_symbols)
        self.assertIn("src/main.asp", indexer.file_index)
        self.assertIn("submitorder", artifacts["symbol_index"])
        self.assertEqual(indexer.find_symbol_owner("SubmitOrder"), "src/main.asp")
        self.assertIn("include/header.inc", indexer.get_file_dependencies("src/main.asp"))
        self.assertIn("src/parts/local.inc", indexer.get_file_dependencies("src/main.asp"))
        self.assertIn("src/main.asp", indexer.get_function_callers("SubmitOrder"))

    def test_duplicate_symbols_are_preserved(self):
        self.write("one.asp", "Function SharedName\nEnd Function\n")
        self.write("nested/two.asp", "Function SharedName\nEnd Function\n")

        indexer = RepositoryIndexer(self.root)
        indexer.build()

        occurrences = indexer.get_symbol_occurrences("SharedName")
        self.assertEqual(len(occurrences), 2)
        self.assertIsNone(indexer.find_symbol_owner("SharedName"))

    def test_search_builds_index_and_normalizes_keywords(self):
        self.write("src/SLAC_Patch.asp", "Function ApplyPatch\nEnd Function\n")

        indexer = RepositoryIndexer(self.root)
        search = RepositorySearch(indexer)

        file_results = search.search_files("  slac  ")
        self.assertTrue(file_results)
        self.assertEqual(file_results[0]["file"], "src/SLAC_Patch.asp")

        candidate_results = search.find_candidate_files(["slac", "patch"])
        self.assertEqual(candidate_results["keywords"], ["slac", "patch"])
        self.assertIn("src/SLAC_Patch.asp", candidate_results["primary_files"])

    def test_dependency_expansion_is_cycle_safe(self):
        self.write("a.asp", "<!--#include file=\"b.asp\" -->\n")
        self.write("b.asp", "<!--#include file=\"a.asp\" -->\n")

        indexer = RepositoryIndexer(self.root)
        search = RepositorySearch(indexer)

        expanded = search.expand_dependencies("a.asp", max_depth=5)
        self.assertEqual(expanded, ["a.asp", "b.asp"])


if __name__ == "__main__":
    unittest.main()
