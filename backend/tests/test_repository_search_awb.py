import unittest
from pathlib import Path

import pytest

# The old agent under archive/ is not part of the repository.
pytest.importorskip("archive.old_code_analysis_agent")

from archive.old_code_analysis_agent.knowlegde_graph.repository_builder import RepositoryIndexer
from archive.old_code_analysis_agent.knowlegde_graph.repository_search import RepositorySearch


class AWBRepositorySearchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.repo_root = Path(__file__).resolve().parents[1] / "app" / "test_file"
        cls.indexer = RepositoryIndexer(cls.repo_root)
        cls.indexer.build()
        cls.search = RepositorySearch(cls.indexer)

    def test_awb_file_is_found_by_filename_keyword(self):
        results = [
            name for name in self.indexer.file_index
            if "awb_information" in name.lower()
        ]

        self.assertEqual(results, ["AWB_Information.asp"])

    def test_list_com_file_is_found_by_filename_keyword(self):
        results = [
            name for name in self.indexer.file_index
            if "list_com" in name.lower()
        ]

        self.assertEqual(results, ["list_com.inc"])

    def test_lc_protect_field_is_fetched_from_awb_file(self):
        occurrences = self.indexer.get_symbol_occurrences("lc_ProtectField")

        self.assertEqual(len(occurrences), 1)
        self.assertEqual(occurrences[0]["file"], "AWB_Information.asp")
        self.assertEqual(occurrences[0]["line"], 31)

        owner = self.indexer.find_symbol_owner("lc_ProtectField")
        self.assertEqual(owner, "AWB_Information.asp")

    def test_csv_details_is_fetched_from_list_com_file(self):
        occurrences = self.indexer.get_symbol_occurrences("CSVDetails")

        self.assertEqual(len(occurrences), 1)
        self.assertEqual(occurrences[0]["file"], "list_com.inc")
        self.assertEqual(occurrences[0]["line"], 270)

        owner = self.indexer.find_symbol_owner("CSVDetails")
        self.assertEqual(owner, "list_com.inc")

    def test_protect_field_keywords_rank_awb_and_function(self):
        candidates = self.search.find_candidates(["protect", "field"])

        candidate_files = [item["file"] for item in candidates["candidate_files"]]
        candidate_functions = [
            item["function"] for item in candidates["candidate_functions"]
        ]

        self.assertIn("AWB_Information.asp", candidate_files)
        self.assertIn("lc_ProtectField", candidate_functions)

        awb_rank = candidate_files.index("AWB_Information.asp")
        self.assertEqual(candidate_functions[0], "lc_ProtectField")
        self.assertLess(awb_rank, 25)

    def test_csv_details_keywords_rank_list_com_and_function(self):
        candidates = self.search.find_candidates(["csv", "details"])

        candidate_files = [item["file"] for item in candidates["candidate_files"]]
        candidate_functions = [
            item["function"] for item in candidates["candidate_functions"]
        ]

        self.assertIn("list_com.inc", candidate_files)
        self.assertIn("CSVDetails", candidate_functions)

        list_com_rank = candidate_files.index("list_com.inc")
        self.assertLess(list_com_rank, 25)

    def test_ehts_keywords_rank_createhtscodes_in_awb_file(self):
        candidates = self.search.find_candidates(["iataawbservice", "cehts", "ehts", "500"])

        candidate_functions = candidates["candidate_functions"]
        matching = [
            item for item in candidate_functions
            if item["function"].lower() == "createhtscodes"
        ]

        self.assertTrue(matching)
        self.assertEqual(matching[0]["file"], "AWB_Information.asp")


if __name__ == "__main__":
    unittest.main()
