"""Renderer must validate against actual pre-pagination text, not its own edits."""
from unittest import TestCase
from unittest.mock import patch

from engine_py.fkgost.analyze import visible_text
from engine_py.fkgost.acceptance import body
from engine_py.fkgost.opc import Package, W
from scripts.stress_matrix import p, table
from scripts.word_pages import fill_pages
from tests.test_r4_hardening import make


class LayoutProtectedCells(TestCase):
    def test_exact_precision_survives_layout_and_value_mutation_blocks_export(self):
        src=make(p('Таблица 1 – Измерения')+table([['Температура'],['196,980']]))
        def one_page(pkg):
            return {n.getAttributeNS(W,'name'):'1'
                    for n in body(pkg).getElementsByTagNameNS(W,'bookmarkStart')}
        clean=fill_pages(src,measure_pages=one_page,optimize=False)
        self.assertEqual([visible_text(n) for n in body(Package(clean)).getElementsByTagNameNS(W,'tc')],
                         ['Температура','196,980'])
        def corrupt(pkg,root):
            for node in root.getElementsByTagNameNS(W,'t'):
                if node.firstChild and node.firstChild.data=='196,980':
                    node.firstChild.data='197,123'
        with patch('scripts.word_pages.tidy_cover_and_contents',side_effect=corrupt):
            with self.assertRaisesRegex(ValueError,'table_cells_or_order_changed'):
                fill_pages(src,measure_pages=one_page,optimize=False)
