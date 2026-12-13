"""Regression gates for R3: actual geometry, short TOC, page-number stability."""
import os
from pathlib import Path
from unittest import TestCase, skipUnless
from unittest.mock import patch
from engine_py.fkgost.opc import Package, W, WP, children, first
from engine_py.fkgost.word import value
from engine_py.fkgost.pipeline import format_docx
from engine_py.fkgost.analyze import text
from scripts.word_pages import (mark_layout, verify_layout, fill_pages, LayoutError,
                                generated_fields)
from tests.test_styles import PROFILE


@skipUnless(os.environ.get('FKGOST_REGRESSION_DOCX'), 'private report fixture not supplied')
class ReleaseRegression(TestCase):
    def setUp(self):
        self.source = Path(os.environ['FKGOST_REGRESSION_DOCX']).read_bytes()
        self.data = format_docx(self.source, PROFILE)['bytes']
        self.package = Package(self.data)
        self.body = first(self.package.document.documentElement, W, 'body')

    def test_short_toc_and_method_picture(self):
        groups, _ = mark_layout(self.body, self.package.document)
        toc = next(g for g in groups if g[0] == 'toc')
        self.assertEqual(len(toc[1]), 3)  # header, first entry, last entry
        kind, names, inline = next(g for g in groups if g[0] == 'picture')
        extent = first(inline, WP, 'extent')
        before = (int(extent.getAttribute('cx')), int(extent.getAttribute('cy')))
        self.assertLessEqual(before[1], 8150000)
        with patch('scripts.word_pages.measure', return_value={n:'3' for n in names}) as measure:
            pages = verify_layout(self.package, [(kind, names, inline)], {names[0]:'3', names[1]:'4'})
            self.assertEqual(set(pages.values()), {'3'})
            measure.assert_called_once()
        self.assertEqual(int(extent.getAttribute('cy')), before[1]*88//100)
        self.assertEqual(int(extent.getAttribute('cx')), before[0]*88//100)
        with self.assertRaises(LayoutError):
            verify_layout(self.package, [toc], dict(zip(toc[1], ['2','2','3'])))

    def test_cached_page_fields_are_filled_and_verified(self):
        def measure_stub(package):
            # Simulated Word response: all required bookmark IDs returned, stable pagination.
            return {value(m,'name'):'3' for m in package.document.getElementsByTagNameNS(W,'bookmarkStart')}
        with patch('scripts.word_pages.measure', side_effect=measure_stub) as measure:
            result = fill_pages(self.data)
            self.assertGreaterEqual(measure.call_count, 2)
        p = Package(result)
        fields = list(generated_fields(p.document))
        self.assertEqual(len(fields), 18)
        for parent, _, name in fields:
            self.assertTrue(text(parent).endswith('3'), name)
        self.assertFalse(any(value(m,'name').startswith(('fk_layout_', 'fk_row_')) for m in p.document.getElementsByTagNameNS(W,'bookmarkStart')))
        self.assertEqual({k:v for k,v in p.parts.items() if '/media/' in k}, {k:v for k,v in Package(self.source).parts.items() if '/media/' in k})
