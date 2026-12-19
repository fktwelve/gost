"""Preserve real empty cells unless the omitted and padded layout agrees."""
import unittest
from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

from tests.test_next_contract import bytes_of, PROFILE
from engine_py.fkgost.acceptance import tables
from engine_py.fkgost.opc import Package, W, children, first
from engine_py.fkgost.web_export import format_site_docx
from engine_py.fkgost.word import value


def add(parent, kind, **attrs):
    node = OxmlElement('w:'+kind)
    for k, v in attrs.items():
        node.set(qn('w:'+k), str(v))
    parent.append(node)
    return node


def fixture(*, hide='true', after=True):
    doc = Document()
    doc.add_heading('Введение', 1)
    doc.add_paragraph('Таблица 1 – Измерения')
    t = doc.add_table(rows=2, cols=4)
    t.cell(0, 0).text = 'Параметр'
    t.cell(0, 1).text = 'Значение'
    t.cell(1, 0).text = 'Расход'
    t.cell(1, 1).text = '125'
    for cell in t.rows[1].cells[2:]:
        props = cell._tc.get_or_add_tcPr()
        b = add(props, 'tcBorders')
        for side in ('left', 'right', 'top', 'bottom'):
            add(b, side, val='nil')
        if hide is not None:
            add(props, 'hideMark', val=hide)
    row = t.rows[0]._tr
    for c in list(row.tc_lst)[2:]:
        row.remove(c)
    pr = row.get_or_add_trPr()
    add(pr, 'gridAfter', val=2)
    if after:
        width = sum(int(col.get(qn('w:w'))) for col in list(t._tbl.tblGrid)[2:])
        add(pr, 'wAfter', w=width, type='dxa')
    return bytes_of(doc)


class ConservativeTableGrid(unittest.TestCase):
    def assert_export(self, raw, cols):
        before = Package(raw)
        output = format_site_docx(raw, PROFILE)
        self.assertNotEqual(output['independent_acceptance']['status'], 'FAIL')
        out = Package(output['bytes'])
        tbl = out.document.getElementsByTagNameNS(W, 'tbl')[0]
        self.assertEqual(len(children(first(tbl, W, 'tblGrid'), W, 'gridCol')), cols)
        signatures = tables(before, omit_proven_padding=True) if cols == 2 else tables(before)
        self.assertEqual(tables(out), signatures)

    def test_explicit_omitted_geometry_and_hidden_padding(self):
        self.assert_export(fixture(), 2)

    def test_borderless_empty_cells_without_positive_proof_are_kept(self):
        for hide, after in ((None, True), ('false', True), ('true', False)):
            with self.subTest(hide=hide, after=after):
                self.assert_export(fixture(hide=hide, after=after), 4)
