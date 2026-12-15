"""Preserve an unmatched manual row, unless its body heading was normalized."""
import unittest

from engine_py.fkgost.acceptance import repeat_signature
from engine_py.fkgost.analyze import visible_text
from engine_py.fkgost.opc import Package, W
from engine_py.fkgost.web_export import format_site_docx
from tests.test_r4_hardening import make, p, PROFILE


class UnresolvedBibliography(unittest.TestCase):
    def assert_manual(self, body, expected):
        src = make(p('Содержание') + p('1. Недоступная глава .... 3')
                   + p('5. Список источников .... 15') + p('Основной текст.') + body)
        signatures = []
        for _ in range(2):
            result = format_site_docx(src, PROFILE)
            src = result['bytes']
            doc = Package(src).document
            lines = [visible_text(n).strip() for n in doc.getElementsByTagNameNS(W, 'p')]
            self.assertIn(expected, lines)
            self.assertFalse(doc.getElementsByTagNameNS(W, 'hyperlink'))
            self.assertEqual(result['independent_acceptance']['status'], 'REVIEW')
            self.assertIn('manual_contents_unverified', [x['code'] for x in result['independent_acceptance']['issues']])
            signatures.append(repeat_signature(src))
        self.assertEqual(*signatures)
        return lines

    def test_heading_joined_to_entry_preserves_original_number_and_label(self):
        combined = '5. Список источников. 1. Учебная книга. 2025.'
        lines = self.assert_manual(p(combined), '5. Список источников .... 15')
        self.assertIn(combined, lines)

    def test_absent_heading_preserves_number_and_label(self):
        self.assert_manual(p('Нераспознанная страница.'), '5. Список источников .... 15')

    def test_two_body_headings_do_not_prove_a_mapping(self):
        self.assert_manual(p('Список источников') + p('Список литературы'), '5. Список источников .... 15')

    def test_unique_standalone_target_preserves_canonical_behavior(self):
        lines = self.assert_manual(p('Список источников') + p('1. Учебная книга.'), 'Список литературы .... 15')
        self.assertIn('Список литературы', lines)


if __name__ == '__main__':
    unittest.main()
