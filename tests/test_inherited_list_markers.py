"""Word toolbar lists can carry their only numId on the paragraph style."""
from io import BytesIO
import unittest

from docx import Document
from docx.enum.style import WD_STYLE_TYPE
from engine_py.fkgost.acceptance import compare
from engine_py.fkgost.web_export import format_site_docx
from scripts.stress_matrix import PROFILE


def pack(doc):
    buf = BytesIO()
    doc.save(buf)
    return buf.getvalue()


def fixture():
    doc = Document()
    doc.add_heading('Протокол измерений', 1)
    child = doc.styles.add_style('InheritedStep', WD_STYLE_TYPE.PARAGRAPH)
    child.base_style = doc.styles['List Number']
    for style in ('List Number', 'InheritedStep', 'List Bullet'):
        doc.add_paragraph('Операция ' + style + '.', style)
    p = doc.add_paragraph('Без номера.', 'List Number')
    p._p.get_or_add_pPr().get_or_add_numPr().get_or_add_numId().val = 0
    doc.add_paragraph('Таблица 1 – Показания')
    table = doc.add_table(rows=2, cols=1)
    table.cell(0, 0).text = 'Название'
    p = table.cell(1, 0).paragraphs[0]
    p.text = 'Контроль.'
    p.style = 'List Bullet'
    return pack(doc)


class InheritedListMarkers(unittest.TestCase):
    def test_preserve_number_bullet_chain_and_direct_suppression(self):
        src = fixture()
        one = format_site_docx(src, PROFILE)
        d = Document(BytesIO(one['bytes']))
        items = [p for p in d.paragraphs if p.text.startswith('Операция ')]
        self.assertEqual([p.style.name for p in items],
                         ['List Number', 'InheritedStep', 'List Bullet'])
        self.assertEqual(items[1].style.base_style.name, 'List Number')
        self.assertEqual(d.tables[0].cell(1, 0).paragraphs[0].style.name, 'List Bullet')
        off = next(p for p in d.paragraphs if p.text == 'Без номера.')
        self.assertEqual(off._p.pPr.numPr.numId.val, 0)
        self.assertEqual(one['independent_acceptance']['status'], 'PASS')
        repeat = format_site_docx(one['bytes'], PROFILE)
        self.assertEqual(one['bytes'], repeat['bytes'])

    def test_lost_marker_is_not_a_pass_even_with_identical_words(self):
        src = fixture()
        for change in ('direct', 'basedOn', 'table', 'suppressed'):
            with self.subTest(change=change):
                d = Document(BytesIO(src))
                p = (d.tables[0].cell(1, 0).paragraphs[0] if change == 'table'
                     else d.paragraphs[2 if change == 'basedOn' else 1])
                if change == 'suppressed':
                    p._p.get_or_add_pPr().get_or_add_numPr().get_or_add_numId().val = 0
                else:
                    p.style = 'Normal'
                audit = compare(src, pack(d))
                self.assertEqual(audit['status'], 'FAIL')
                self.assertIn('inherited_list_numbering_lost', [x['code'] for x in audit['issues']])

    def test_no_inference_from_name_abstract_or_cycle(self):
        d = Document()
        a = d.styles.add_style('Loop A', WD_STYLE_TYPE.PARAGRAPH)
        b = d.styles.add_style('Loop B', WD_STYLE_TYPE.PARAGRAPH)
        a.base_style = b
        b.base_style = a
        pp = d.styles['List Number']._element.pPr
        pp.remove(pp.numPr)
        # numbering.xml still links a level to ListNumber. That is not a
        # concrete list instance and does not justify inventing a numId.
        d.add_paragraph('Без привязки.', 'List Number')
        d.add_paragraph('С циклом.', a)
        src = pack(d)
        out = format_site_docx(src, PROFILE)
        self.assertEqual(out['independent_acceptance']['status'], 'PASS')
        for p in Document(BytesIO(out['bytes'])).paragraphs[-2:]:
            self.assertIsNone(p._p.pPr.numPr)
