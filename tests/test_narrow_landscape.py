"""Narrow table insert may become portrait without editing content or footer."""
from io import BytesIO
import json
from pathlib import Path
from unittest import TestCase

from docx import Document
from docx.enum.section import WD_ORIENT, WD_SECTION
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Mm

from engine_py.fkgost.opc import Package, W, first
from engine_py.fkgost.section_flow import prefer_portrait_for_narrow_insert
from engine_py.fkgost.web_export import format_site_docx
from engine_py.fkgost.word import value

PROFILE=json.loads((Path(__file__).resolve().parents[1]/'profiles/default.json').read_text())


def fixture(mode):
    doc=Document()
    a=doc.sections[0]
    a.page_width=Mm(210); a.page_height=Mm(297)
    doc.add_heading('Введение',1)
    doc.add_paragraph('Данные для примера.')
    b=doc.add_section(WD_SECTION.NEW_PAGE)
    b.orientation=WD_ORIENT.LANDSCAPE
    b.page_width=Mm(297); b.page_height=Mm(210)
    doc.add_paragraph('Таблица 1 – Параметры')
    table=doc.add_table(rows=2, cols=3)
    for col in table.columns:col.width=Mm(65 if mode=='wide' else 41)
    table.cell(0,0).text='Величина'
    table.cell(1,1).text='0,01986'
    if mode=='rotate':
        node=OxmlElement('w:textDirection');node.set(qn('w:val'),'btLr')
        table.cell(0,0)._tc.get_or_add_tcPr().append(node)
    if mode=='merged':
        other=table.cell(0,0).merge(table.cell(0,1))
        other.text='Параметр'
    c=doc.add_section(WD_SECTION.NEW_PAGE)
    c.orientation=WD_ORIENT.PORTRAIT
    c.page_width=Mm(210); c.page_height=Mm(297)
    doc.add_heading('Заключение',1)
    doc.add_paragraph('Проверка оформлена.')
    out=BytesIO();doc.save(out)
    return out.getvalue()


class NarrowLandscape(TestCase):
    def test_only_plain_narrow_insert_converts(self):
        for mode,expected in [('plain',1),('wide',0),('rotate',0),('merged',0)]:
            with self.subTest(mode=mode):
                source=fixture(mode)
                package=Package(source)
                before=package.document.getElementsByTagNameNS(W,'sectPr')
                self.assertEqual(value(first(before[1],W,'pgSz'),'orient'),'landscape')
                self.assertEqual(prefer_portrait_for_narrow_insert(package,PROFILE),expected)
                after=package.document.getElementsByTagNameNS(W,'sectPr')
                self.assertEqual(len(after),3)
                self.assertEqual(value(first(after[1],W,'pgSz'),'orient'),'' if expected else 'landscape')
                self.assertEqual(prefer_portrait_for_narrow_insert(package,PROFILE),0)

    def test_site_formats_narrow_insert_without_touching_number(self):
        output=format_site_docx(fixture('plain'),PROFILE)
        self.assertIn('narrow_landscape_to_portrait',output['warnings'])
        doc=Document(BytesIO(output['bytes']))
        self.assertTrue(all(s.page_width<s.page_height for s in doc.sections))
        self.assertEqual(doc.tables[0].cell(1,1).text,'0,01986')
