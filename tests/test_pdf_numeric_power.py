"""One numeric OMML base must carry the script, not only its last glyph."""
from io import BytesIO
import unittest

from docx import Document
from docx.oxml.ns import qn

from engine_py.fkgost.web_export import format_site_docx
from scripts.pdf_import import convert
from scripts.pdf_math import reconstruct
from tests.test_pdf_math_audit import audit, sample
from tests.test_styles import PROFILE


class NumericPower(unittest.TestCase):
    def assert_base(self, data, literal):
        tree = Document(BytesIO(data))._element.body
        self.assertEqual(tree.xpath('.//m:sSup/m:e/m:r/m:t/text()'), [literal])
        self.assertEqual(tree.xpath('.//m:sSup/m:sup/m:r/m:t/text()'), ['2'])
        self.assertEqual(''.join(tree.xpath('.//m:oMath//m:t/text()')), 'v = ' + literal + '2')

    def test_numeric_bases_preserve_digits_and_separators(self):
        for literal, power in [('10', '²'), ('245.89', '²'), ('0,02', '²'), ('004217', '^(2)')]:
            with self.subTest(literal=literal):
                raw = sample(expr='v = ' + literal + power)
                data, report = convert(raw, delivery=True)
                self.assertEqual(report[0]['recovered_equations'], 1)
                self.assert_base(data, literal)
                # No release or layout clearance is inferred from this repair.
                self.assertFalse(audit(raw, data)['math_evidence']['layout_verified'])

    def test_numeric_power_survives_both_site_passes(self):
        raw = sample(expr='v = 245.89²')
        data, _ = convert(raw, delivery=True)
        for _ in range(2):
            data = format_site_docx(data, PROFILE)['bytes']
            self.assert_base(data, '245.89')

    def test_decimal_literal_and_subscript_do_not_split(self):
        math = reconstruct([(0, 0, 200, 30, 'x = 0,00750₁ + 12.345')], [])
        base = next(math.iter(qn('m:e')))
        self.assertEqual([x.text for x in base.iter(qn('m:t'))], ['0,00750'])
        self.assertEqual([x.text for x in math.iter(qn('m:t'))][-1], '12.345')

    def test_ambiguous_bases_are_not_guessed(self):
        for term in ('(12+15)²', 'sin(1,2²)', '1,2.34²', '1 234²', 'x12²', '2 + ²', '.25²'):
            with self.subTest(term=term):
                self.assertIsNone(reconstruct([(0, 0, 200, 30, 'v = ' + term)], []))
        data, report = convert(sample(expr='v = (12+15)²'), delivery=True)
        self.assertTrue(report[0]['review_required'])
        doc = Document(BytesIO(data))
        self.assertFalse(doc._element.body.xpath('.//m:oMath'))
        self.assertEqual(len(doc.inline_shapes), 1)
        self.assertLess(doc.inline_shapes[0].width, 100 * 36000)
