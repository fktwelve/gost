"""A same-page jump is not sufficient evidence for the intended TOC heading."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import fitz

from scripts.check_rendered_toc_targets import check_targets


class RenderedSectionTargets(unittest.TestCase):
    def verify(self, y=100, *, other="Beta", extra_y=None, external=False, number=2, orphan=False,
               label="Alpha", target="Alpha", expected=None, with_link=True):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "report.pdf"
            with fitz.open() as doc:
                doc.new_page()
                doc.new_page()
                page = doc[0]
                page.insert_text((60, 100), f"{label}................{number}")
                doc[1].insert_text((60, 100), target)
                doc[1].insert_text((60, 350), other)
                if with_link:
                    page.insert_link({"kind": fitz.LINK_GOTO, "from": fitz.Rect(59, 85, 88, 104),
                                      "page": 1, "to": fitz.Point(60, y)})
                if extra_y is not None:
                    page.insert_link({"kind": fitz.LINK_GOTO, "from": fitz.Rect(96, 85, 142, 104),
                                      "page": 1, "to": fitz.Point(60, extra_y)})
                if external:
                    page.insert_link({"kind": fitz.LINK_URI, "from": fitz.Rect(96, 85, 142, 104),
                                      "uri": "https://example.invalid/"})
                if orphan:
                    page.insert_link({"kind": fitz.LINK_GOTO, "from": fitz.Rect(59, 150, 88, 174),
                                      "page": 1, "to": fitz.Point(60, 350)})
                doc.save(path)
            rows = [["Alpha", 2]] if expected is None else expected
            return check_targets(path, 1, 1, rows)

    def test_correct_label_or_two_links(self):
        for extra in [None, 100]:
            self.assertEqual(self.verify(extra_y=extra)["status"], "PASS")

    def test_wrong_section_and_empty_space_on_right_page(self):
        for y in [350, 770]:
            with self.subTest(y=y):
                result = self.verify(y=y)
                self.assertEqual(result["page_status"], "PASS")
                self.assertEqual(result["status"], "REVIEW")
                self.assertIn("1:target_position", result["issues"])

    def test_conflicting_second_link_or_external_link(self):
        for bad in [{"extra_y": 350}, {"external": True}, {"orphan": True}]:
            self.assertEqual(self.verify(**bad)["status"], "REVIEW")

    def test_duplicate_missing_or_unexpected_heading(self):
        for bad in [{"other": "Alpha"}, {"target": "Alphabeta"}, {"label": "Beta"}]:
            self.assertEqual(self.verify(**bad)["status"], "REVIEW")

    def test_count_destination_visibility_and_missing_link(self):
        for bad in [{"number": 3}, {"with_link": False},
                    {"expected": [["Alpha", 2], ["Beta", 2]]}, {"y": 0}]:
            self.assertEqual(self.verify(**bad)["status"], "REVIEW")

    def test_missing_contract_cannot_pass(self):
        for invalid in [[], [[" ", 2]], [["Alpha", True]]]:
            with self.assertRaises(ValueError):
                self.verify(expected=invalid)
