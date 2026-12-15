"""Preserve an ambiguous label without turning it into a heading on repeat."""
import unittest

from engine_py.fkgost.analyze import analyze_package, paragraph_style, text
from engine_py.fkgost.opc import Package, W, first
from engine_py.fkgost.styles import StyleManager, apply_styles
from engine_py.fkgost.web_export import format_site_docx
from engine_py.fkgost.word import element, save
from tests.test_display_section_scope import display
from tests.test_r4_hardening import make, p, PROFILE


LABEL = 'Расчётное значение'


def source():
    return make(p('Описание.') + display(LABEL) + p('Проверка результата.'))


def label(package):
    return next(row for row in package.document.getElementsByTagNameNS(W, 'p')
                if text(row) == LABEL)


class CandidateDefaultRepeat(unittest.TestCase):
    def test_explicit_default_on_first_export_not_a_heading(self):
        raw = source()
        block = analyze_package(Package(raw))['blocks'][1]
        self.assertEqual(block['kind'], 'candidate_heading')
        self.assertTrue(block['review_required'])
        first_pass = format_site_docx(raw, PROFILE)['bytes']
        row = label(Package(first_pass))
        self.assertEqual(paragraph_style(row), 'Normal')
        self.assertIsNone(first(first(row, W, 'pPr'), W, 'outlineLvl'))
        self.assertEqual(first_pass, format_site_docx(first_pass, PROFILE)['bytes'])

    def test_existing_style_and_ambiguous_defaults_are_not_overwritten(self):
        raw = source()
        custom = display(LABEL).replace('<w:pPr>', '<w:pPr><w:pStyle w:val="LocalStyle"/>')
        package = Package(make(custom + p('Абзац.')))
        apply_styles(package, PROFILE)
        self.assertEqual(paragraph_style(label(package)), 'LocalStyle')
        package = Package(raw)
        manager = StyleManager(package, PROFILE)
        manager.root.appendChild(element(manager.root, 'style', {
            'styleId': 'LocalDefault', 'type': 'paragraph', 'default': 'true'}))
        save(package, manager.path, manager.dom)
        apply_styles(package, PROFILE)
        self.assertEqual(paragraph_style(label(package)), '')
