import io, unittest, json
from pathlib import Path
from docx import Document
from docx.enum.section import WD_SECTION_START
from docx.enum.text import WD_BREAK
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Twips
from engine_py.fkgost.opc import Package,W,first,children
from engine_py.fkgost.word import value
from engine_py.fkgost.page_model import Model,advance
from engine_py.fkgost.autonomous import _protect_long_table_sections
from engine_py.fkgost.integrity import table_semantics
from engine_py.fkgost.objects import format_table
from engine_py.fkgost.styles import apply_styles
from tests.test_styles import PROFILE


def package(doc):
    out=io.BytesIO();doc.save(out);return Package(out.getvalue())


class RenderSafetyTests(unittest.TestCase):
    def test_explicit_columns_share_vertical_height(self):
        d=Document();d.add_paragraph('Start');s=d.add_section(WD_SECTION_START.CONTINUOUS)
        cols=s._sectPr.find(qn('w:cols'));cols.set(qn('w:num'),'2')
        d.add_paragraph('Left');p=d.add_paragraph();p.add_run().add_break(WD_BREAK.COLUMN);p.add_run('Right')
        d.add_section(WD_SECTION_START.CONTINUOUS)._sectPr.find(qn('w:cols')).set(qn('w:num'),'1');d.add_paragraph('End')
        m=Model(package(d),PROFILE,precise_inline=True);groups=m.explicit_column_groups();self.assertEqual(len(groups),1)
        parts,h=next(iter(groups.values()));self.assertLess(h,sum(b.height for b in parts));self.assertEqual(m.plan(1)['pages'],1)
    def test_long_table_section_guard_preserves_every_row(self):
        d=Document();d.add_paragraph('Introduction');d.add_section(WD_SECTION_START.CONTINUOUS)
        d.add_paragraph('Таблица 1 – Данные');t=d.add_table(rows=40,cols=3)
        for i,row in enumerate(t.rows):
            for j,c in enumerate(row.cells):
                c.text=str(i*10+j);c.paragraphs[0].paragraph_format.line_spacing=1;c.paragraphs[0].paragraph_format.space_after=Twips(0)
        d.add_section(WD_SECTION_START.CONTINUOUS);d.add_paragraph('After')
        p=package(d);ids=apply_styles(p,PROFILE);t=p.document.getElementsByTagNameNS(W,'tbl')[0];format_table(t,PROFILE['object_width_twips'],ids,PROFILE)
        before=table_semantics(p.document);count=_protect_long_table_sections(p,PROFILE)
        self.assertEqual(count,1);self.assertEqual(before,table_semantics(p.document));self.assertEqual(_protect_long_table_sections(p,PROFILE),0)
    def test_numeric_width_has_priority_over_long_headers(self):
        d=Document();t=d.add_table(rows=2,cols=5)
        for c,w in zip(t.columns,[250,250,250,4500,4388]):c.width=Twips(w)
        values=['1234','0,000045','-14,88','123','0,6']
        for i,c in enumerate(t.rows[0].cells):c.text='Оченьдлинноенеразрывноеназвание'+str(i)
        for i,c in enumerate(t.rows[1].cells):c.text=values[i]
        p=package(d);ids=apply_styles(p,PROFILE);t=p.document.getElementsByTagNameNS(W,'tbl')[0];old=table_semantics(p.document)
        self.assertTrue(format_table(t,9638,ids,PROFILE));new=[int(value(c,'w')) for c in children(first(t,W,'tblGrid'),W,'gridCol')]
        self.assertEqual(sum(new),9638);self.assertEqual(old,table_semantics(p.document));self.assertTrue(all(w>=int(advance(v,280)+280) for w,v in zip(new,values)))
    def test_rendered_row_audit_preserves_decimal_precision(self):
        from scripts.rendered_row_audit import token
        self.assertEqual(token('−0,000045'),'-0.000045');self.assertNotEqual(token('0,000045'),token('0,00045'));self.assertIsNone(token('12,3 МПа'))
