import unittest, math
from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from tests.test_next_contract import bytes_of, PROFILE
from engine_py.fkgost.opc import Package, W, children, first
from engine_py.fkgost.acceptance import tables
from engine_py.fkgost.cover_contract import normalize_cover
from engine_py.fkgost.objects import format_table
from engine_py.fkgost.styles import apply_styles
from engine_py.fkgost.analyze import text
from engine_py.fkgost.strict import prepare

class NextCorpusRegression(unittest.TestCase):
    def test_existing_placeholder_is_source_content(self):
        d=Document()
        for v in ['МИНИСТЕРСТВО НАУКИ И ВЫСШЕГО ОБРАЗОВАНИЯ','РОССИЙСКОЙ ФЕДЕРАЦИИ','Учебный институт','Кафедра (укажи кафедру)','Отчёт','Тема опыта','Исполнитель:','Группа АБ-42','Петров А.А.','Проверил:','(укажи учёную степень)','Иванов Б.Б.','Москва, 2026','Введение']:
            d.add_paragraph(v)
        p=Package(bytes_of(d));self.assertTrue(normalize_cover(p,PROFILE,missing_placeholders=False));s=text(p.document)
        self.assertIn('(укажи учёную степень)',s);self.assertIn('Кафедра (укажи кафедру)',s);self.assertIn('Группа АБ-42',s);self.assertIn('Исполнитель:',s)
        self.assertNotIn('(укажи факультет)',s);self.assertNotIn('(укажи номер варианта)',s)
    def test_unknown_ministry_not_rewritten(self):
        d=Document()
        for v in ['МИНИСТЕРСТВО ЭНЕРГЕТИКИ','Учебный институт','Отчёт','Тема опыта','Выполнил: Автор','Москва 2026','Введение']:d.add_paragraph(v)
        p=Package(bytes_of(d));prepare(p);self.assertIn('МИНИСТЕРСТВО ЭНЕРГЕТИКИ',text(p.document));self.assertNotIn('МИНИСТЕРСТВО НАУКИ',text(p.document))
    def test_preserve_empty_grid_cells(self):
        d=Document();t=d.add_table(rows=2,cols=4)
        # Mimic the source with omitted grid cells on one row and actual borderless padding cells on the other.
        t.cell(0,0).text='A';t.cell(0,1).text='7';t.cell(1,0).text='B';t.cell(1,1).text='9'
        for cell in t.rows[1].cells[2:]:
            b=OxmlElement('w:tcBorders')
            for k in ('left','right','top','bottom'):
                x=OxmlElement('w:'+k);x.set(qn('w:val'),'nil');b.append(x)
            cell._tc.get_or_add_tcPr().append(b)
        row=t.rows[0]._tr
        for cell in list(row.tc_lst)[2:]:row.remove(cell)
        a=OxmlElement('w:gridAfter');a.set(qn('w:val'),'2');row.get_or_add_trPr().append(a)
        p=Package(bytes_of(d));before=tables(p);ids=apply_styles(p,PROFILE);tbl=p.document.getElementsByTagNameNS(W,'tbl')[0]
        self.assertTrue(format_table(tbl,PROFILE['object_width_twips'],ids,dict(PROFILE,preserve_table_grid=True)))
        self.assertEqual(before,tables(p))
    def test_small_angle_and_highlighted_stamp(self):
        import fitz
        from scripts.pdf_import import inspect_page
        d=fitz.open();p=d.new_page(width=595,height=842)
        p.insert_text((50,60),'Ordinary text')
        a=fitz.Point(50,200);p.insert_text(a,'Editable slanted sentence',morph=(a,fitz.Matrix(3)))
        p.draw_rect(fitz.Rect(380,350,525,410),fill=(1,1,0),color=None)
        a=fitz.Point(390,389);p.insert_text(a,'STAMP',morph=(a,fitz.Matrix(-8)))
        r=inspect_page(p);self.assertNotEqual(r['kind'],'raster');self.assertTrue(any(b.get('angle_deg') is not None and b['text']=='Editable slanted sentence' for b in r['blocks']))
        stamp=next(b for b in r['blocks'] if b.get('reason')=='rotated_text_region');self.assertTrue(fitz.Rect(stamp['box']).contains(fitz.Rect(380,350,525,410)))
    def test_native_toc_does_not_promote_duplicate_body_labels(self):
        from engine_py.fkgost.analyze import classify, named_roles
        from engine_py.fkgost.fields import field_runs
        from engine_py.fkgost.word import ensure, value
        d=Document();d.add_paragraph('Содержание');d.add_paragraph('1.2. Расчёт результата\t4',style='TOC 1' if 'TOC 1' in d.styles else None)
        d.add_heading('Расчёт результата',2);d.add_paragraph('2. Расчёт результата.');d.add_paragraph('3. Проверка данных.')
        p=Package(bytes_of(d));body=first(p.document.documentElement,W,'body');ps=children(body,W,'p')
        for r in field_runs(ps[1], 'TOC \\o "1-3" \\h \\z \\u'):ps[1].appendChild(r)
        prepare(p);self.assertIsNone(first(first(ps[3],W,'pPr'),W,'outlineLvl'))
        ensure(ensure(ps[3],'pPr'),'outlineLvl',{'val':9});self.assertEqual(classify(ps[3],named_roles(p))[0],'paragraph')
