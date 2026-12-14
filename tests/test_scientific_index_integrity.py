import io
import unittest

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

from engine_py.fkgost.acceptance import compare
from engine_py.fkgost.autonomous import format_docx
from scripts.stress_matrix import PROFILE


def sample(index=True, swapped=False, proof=False):
    d=Document()
    d.add_heading('Введение',1)
    p=d.add_paragraph('Измерено: Q = 12 м')
    if index:
        first=p.add_run('3')
        first.font.subscript=swapped
        first.font.superscript=not swapped
        if proof:
            marker=OxmlElement('w:proofErr')
            marker.set(qn('w:type'),'spellStart')
            p._p.append(marker)
            continuation=p.add_run('²')
            continuation.font.superscript=True
            marker=OxmlElement('w:proofErr')
            marker.set(qn('w:type'),'spellEnd')
            p._p.append(marker)
        p.add_run(' /с, состав CH')
        second=p.add_run('4')
        second.font.subscript=not swapped
        second.font.superscript=swapped
    else:
        p.add_run('3 /с, состав CH4')
    data=io.BytesIO()
    d.save(data)
    return data.getvalue()


class ScientificIndexIntegrity(unittest.TestCase):
    def test_loss_or_swap_of_index_is_confirmed_by_independent_audit(self):
        for changed in (sample(index=False),sample(swapped=True)):
            with self.subTest():
                audit=compare(sample(),changed)
                self.assertEqual(audit['status'],'FAIL',audit)
                self.assertIn('scientific_indices_changed',[i['code'] for i in audit['issues']])

    def test_real_formatting_preserves_scientific_index_runs(self):
        source=sample()
        first=format_docx(source,PROFILE)['bytes']
        second=format_docx(first,PROFILE)['bytes']
        for left,right in ((source,first),(source,second),(first,second)):
            audit=compare(left,right)
            self.assertNotEqual(audit['status'],'FAIL',audit)
            self.assertNotIn('scientific_indices_changed',[i['code'] for i in audit['issues']])

    def test_removed_proofing_markers_do_not_change_scientific_indices(self):
        source=sample(proof=True)
        p=Document(io.BytesIO(source))
        for marker in p._element.xpath('.//w:proofErr'):
            marker.getparent().remove(marker)
        stream=io.BytesIO()
        p.save(stream)
        audit=compare(source,stream.getvalue())
        self.assertEqual(audit['status'],'PASS',audit)


def _position_sample(scope, marked, token='2', split=False):
    """Same visible content, only the location of the vertical mark differs."""
    doc = Document()
    doc.add_heading('Измерения', 1)
    if scope in {'cell', 'cells', 'cell-paragraphs', 'mixed'}:
        table = doc.add_table(rows=2, cols=2)
        table.cell(0, 0).text = 'Проба'
        table.cell(0, 1).text = 'Контроль'
        a = table.cell(1, 0)
        first = a.paragraphs[0]
        if scope == 'cells':
            second = table.cell(1, 1).paragraphs[0]
        else:
            table.cell(1, 1).text = '004217'
            if scope == 'mixed':
                second = first
                first = doc.add_paragraph()
            elif scope == 'cell-paragraphs':
                second = a.add_paragraph()
            else:
                second = first
    else:
        first = doc.add_paragraph()
        second = doc.add_paragraph() if scope == 'paragraphs' else first
    for i, para in enumerate((first, second)):
        if i and first is second:
            para.add_run(' и ')
        mode = 'subscript' if scope.startswith('cell') else 'superscript'
        para.add_run('H' if mode == 'subscript' else 'м')
        for part in (token if split else (token,)):
            run = para.add_run(part)
            if i == marked:
                setattr(run.font, mode, True)
            if scope == 'hyperlink' and i == 0:
                link = OxmlElement('w:hyperlink')
                link.set(qn('w:anchor'), 'measure')
                link.append(run._r)
                para._p.append(link)
        if mode == 'subscript':
            para.add_run('O')
    stream = io.BytesIO()
    doc.save(stream)
    return stream.getvalue()


class ScientificIndexPosition(unittest.TestCase):
    def assert_move_rejected(self, scope):
        source = _position_sample(scope, 0)
        changed = _position_sample(scope, 1)
        audit = compare(source, changed)
        self.assertEqual(audit['status'], 'FAIL', audit)
        self.assertEqual([(issue['code'], issue['severity']) for issue in audit['issues']],
                         [('scientific_indices_changed', 'error')])

    def test_move_within_one_paragraph(self):
        self.assert_move_rejected('paragraph')

    def test_move_within_one_cell(self):
        self.assert_move_rejected('cell')

    def test_move_between_identical_paragraphs(self):
        self.assert_move_rejected('paragraphs')

    def test_move_between_identical_cells(self):
        self.assert_move_rejected('cells')

    def test_move_between_identical_paragraphs_in_a_cell(self):
        self.assert_move_rejected('cell-paragraphs')

    def test_move_between_identical_body_and_cell(self):
        self.assert_move_rejected('mixed')

    def test_move_between_hyperlink_and_prose(self):
        self.assert_move_rejected('hyperlink')

    def test_split_runs_and_reformatted_paragraphs_keep_positions(self):
        for scope in ('paragraph', 'cell', 'paragraphs', 'cells', 'cell-paragraphs'):
            with self.subTest(scope=scope):
                source = _position_sample(scope, 0, '12')
                split = _position_sample(scope, 0, '12', split=True)
                self.assertEqual(compare(source, split)['status'], 'PASS')
                first = format_docx(split, PROFILE, {'blank_title': True})['bytes']
                second = format_docx(first, PROFILE, {'blank_title': True})['bytes']
                for left, right in ((source, first), (source, second), (first, second)):
                    audit = compare(left, right)
                    self.assertNotEqual(audit['status'], 'FAIL', audit)
                    self.assertNotIn('scientific_indices_changed',
                                     [issue['code'] for issue in audit['issues']])
