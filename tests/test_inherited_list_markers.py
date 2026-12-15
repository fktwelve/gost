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

    def test_explicit_decimal_marker_font_only_if_exclusively_used_in_body(self):
        from docx.oxml import OxmlElement
        from docx.oxml.ns import qn, nsmap
        from docx.shared import Pt, RGBColor

        def marker(d):
            return next(lvl for lvl in d.part.numbering_part.element.iter(qn('w:lvl'))
                        if lvl.find(qn('w:pStyle')) is not None and
                        lvl.find(qn('w:pStyle')).get(qn('w:val')) == 'ListNumber')

        d = Document(BytesIO(fixture()))
        style = d.styles['InheritedStep']
        style.font.name = 'Calibri'
        style.font.size = Pt(24)
        style.font.color.rgb = RGBColor(255, 0, 0)
        rp = OxmlElement('w:rPr')
        for tag, key, val in [('rFonts', 'ascii', 'Calibri'), ('color', 'val', 'FF0000'), ('sz', 'val', '48')]:
            item = OxmlElement('w:' + tag)
            item.set(qn('w:' + key), val)
            rp.append(item)
        marker(d).append(rp)
        one = format_site_docx(pack(d), PROFILE)['bytes']
        out = Document(BytesIO(one))
        self.assertEqual(marker(out).xpath('./w:rPr/w:color/@w:val', namespaces=nsmap), ['000000'])
        self.assertEqual(marker(out).xpath('./w:rPr/w:sz/@w:val', namespaces=nsmap), ['28'])
        self.assertEqual(marker(out).xpath('./w:rPr/w:rFonts/@w:ascii', namespaces=nsmap), ['Times New Roman'])
        self.assertEqual(marker(out).xpath('./w:lvlText/@w:val', namespaces=nsmap), ['%1.'])
        self.assertEqual(format_site_docx(one, PROFILE)['bytes'], one)
        # A separate direct reference to the same concrete list is out of scope.
        direct = Document(BytesIO(pack(d)))
        num_id = direct.styles['List Number']._element.pPr.numPr.numId.val
        para = direct.add_paragraph('Другая строка.')
        para._p.get_or_add_pPr().get_or_add_numPr().get_or_add_numId().val = num_id
        shared = Document(BytesIO(format_site_docx(pack(direct), PROFILE)['bytes']))
        self.assertEqual(marker(shared).xpath('./w:rPr/w:color/@w:val', namespaces=nsmap), ['FF0000'])
        d.sections[0].header.paragraphs[0].style = style
        d.sections[0].header.paragraphs[0].text = 'Общий стиль шапки.'
        shared = Document(BytesIO(format_site_docx(pack(d), PROFILE)['bytes']))
        self.assertEqual(marker(shared).xpath('./w:rPr/w:color/@w:val', namespaces=nsmap), ['FF0000'])
