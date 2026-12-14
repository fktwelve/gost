"""Synthetic, public fixtures for Full-16 NEXT. No private inputs required."""
import io
import json
from pathlib import Path
import unittest
from docx import Document
from docx.shared import Cm, Pt
from docx.enum.section import WD_SECTION, WD_ORIENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from PIL import Image, ImageDraw
from engine_py.fkgost.autonomous import analyze, format_docx
from engine_py.fkgost.opc import Package, W, M, children, first
from engine_py.fkgost.analyze import text, visible_text, paragraph_style
from engine_py.fkgost.word import value
from engine_py.fkgost.acceptance import compare, repeat_signature
from engine_py.fkgost.fields import has_field
PROFILE=json.loads((Path(__file__).parents[1]/'profiles/default.json').read_text())

def bytes_of(doc):
    b=io.BytesIO();doc.save(b);return b.getvalue()

def bad(p):
    p.alignment=2
    for r in p.runs:
        r.font.name='Arial';r.font.size=Pt(9);r.bold=False;r.italic=True
    return p

def math(p):
    e=OxmlElement('m:oMath');r=OxmlElement('m:r');t=OxmlElement('m:t');t.text='Q=Av';r.append(t);e.append(r);p._p.append(e)

def stress():
    d=Document()
    for t in ['МИНИСТЕРСТВО НАУКИ И ВЫСШЕГО ОБРАЗОВАНИЯ\nРОССИЙСКОЙ ФЕДЕРАЦИИ','УЧЕБНЫЙ ИНСТИТУТ СИСТЕМ','Кафедра расчётов','Расчётно-графическая работа','Проверка точности измерений','Выполнил:\tстудент группы ТЕСТ-42\nСинтетический Автор А.А.','Проверил:\nУчебный Проверяющий Б.Б.','Москва, 2026']:
        bad(d.add_paragraph(t))
    d.add_page_break();bad(d.add_paragraph('Содержание'))
    for t in ['Введение\t91','1. Обзор\t92','2. Обзор\t93','Список литературы\t94']:bad(d.add_paragraph(t))
    d.add_heading('Введение',1);d.add_paragraph('Проверка данных на основе синтетических измерений.')
    p=d.add_paragraph('Важная мысль без уровня');p.alignment=1;p.runs[0].bold=True
    d.add_heading('1. Обзор',1);d.add_paragraph('Начальный расчёт.');math(d.add_paragraph())
    d.add_paragraph('Таблица 7 – Измерения')
    t=d.add_table(rows=1,cols=3)
    for c,v in zip(t.rows[0].cells,['Индекс','Давление','Расход']):c.text=v
    t.rows[0]._tr.get_or_add_trPr().append(OxmlElement('w:tblHeader'))
    for i in range(1,38):
        for c,v in zip(t.add_row().cells,[f'R{i:03}',f'{i},1234567',str(1000+i)]):c.text=v
    d.add_paragraph('Контрольный текст после таблицы.')
    sec=d.add_section(WD_SECTION.NEW_PAGE);sec.orientation=WD_ORIENT.LANDSCAPE;sec.page_width=Cm(29.7);sec.page_height=Cm(21)
    d.add_heading('2. Обзор',1);d.add_paragraph('Проверка альбомного раздела.')
    im=Image.new('RGB',(480,180),'white');draw=ImageDraw.Draw(im);draw.rectangle((8,8,472,172),outline='black',width=3);draw.line((20,150,180,90,280,120,450,20),fill='black',width=4)
    b=io.BytesIO();im.save(b,format='PNG');b.seek(0);d.add_picture(b,width=Cm(10));d.add_page_break();d.add_paragraph('Рисунок 7 – Кривая измерений')
    sec=d.add_section(WD_SECTION.NEW_PAGE);sec.orientation=WD_ORIENT.PORTRAIT;sec.page_width=Cm(21);sec.page_height=Cm(29.7)
    p=d.add_heading('1. Список литературы',1);num=p._p.get_or_add_pPr().get_or_add_numPr();n=OxmlElement('w:numId');n.set(qn('w:val'),'5');num.append(n)
    d.add_paragraph('1. Синтетический источник. 2025.');d.add_paragraph('2. Второй учебный источник. 2026.')
    return bytes_of(d)

def holdout():
    d=Document();d.add_heading('Первый эксперимент',1);d.add_paragraph('Коэффициент 1,2300 сохранён.')
    p=d.add_paragraph('Обычный акцент');p.alignment=1;p.runs[0].bold=True
    d.add_heading('Повторяющийся раздел',2);d.add_paragraph('Материал первого опыта.')
    d.add_heading('Второй эксперимент',1);d.add_heading('Повторяющийся раздел',2);d.add_paragraph('Материал второго опыта.')
    return bytes_of(d)

class NextContract(unittest.TestCase):
    def test_bold_only_is_review_not_heading(self):
        d=Document();p=d.add_paragraph('Обычная выделенная мысль');p.alignment=1;p.runs[0].bold=True
        a=analyze(bytes_of(d),PROFILE);row=a['blocks'][0]
        self.assertEqual(row['kind'],'candidate_heading');self.assertTrue(row['review_required']);self.assertTrue(row['evidence'])
    def test_independent_mutations(self):
        d=Document();d.add_paragraph('Альфа');d.add_paragraph('Бета');t=d.add_table(rows=2,cols=2)
        for c,v in zip([c for row in t.rows for c in row.cells],['A','1,2300','B','9']):c.text=v
        math(d.add_paragraph());source=bytes_of(d)
        self.assertEqual(compare(source,source)['status'],'PASS')
        d.paragraphs[0].text='АльфаБета';d.paragraphs[1]._p.getparent().remove(d.paragraphs[1]._p)
        t.cell(0,1).text='1.23';same_value=compare(source,bytes_of(d));codes={i['code'] for i in same_value['issues']}
        self.assertIn('paragraph_boundary_joined',codes);self.assertNotIn('table_cells_or_order_changed',codes)
        t.cell(0,1).text='1.24';self.assertIn('table_cells_or_order_changed',{i['code'] for i in compare(source,bytes_of(d))['issues']})
        t.cell(0,1).text='1.23';t._tbl.remove(t.rows[0]._tr);self.assertEqual(compare(source,bytes_of(d))['status'],'FAIL')
    def test_title_and_toc_helpers(self):
        from engine_py.fkgost.cover_contract import set_line
        from engine_py.fkgost.toc import format_toc_header
        d=Document();d.add_paragraph('Учебный институт');pkg=Package(bytes_of(d));p=children(first(pkg.document.documentElement,W,'body'),W,'p')[0]
        set_line(p,'Учебный институт',PROFILE,'FKTitleUniversity')
        self.assertEqual(value(first(first(p.getElementsByTagNameNS(W,'r')[0],W,'rPr'),W,'sz')),'32')
        format_toc_header(p,{'FKTOCHeader':'FKTOCHeader'},True)
        self.assertEqual(text(p),'Содержание');self.assertEqual(value(first(first(p,W,'pPr'),W,'jc')),'center')
    def test_holdout_repeat(self):
        r=format_docx(holdout(),PROFILE);self.assertEqual(r['independent_acceptance']['status'],'PASS');self.assertTrue(r['has_toc'])
        p=Package(r['bytes']);links=[value(n,'anchor') for n in p.document.getElementsByTagNameNS(W,'hyperlink') if value(n,'anchor').startswith('fk_toc_')]
        self.assertEqual(len(links),4);self.assertEqual(len(set(links)),4)
        r2=format_docx(r['bytes'],PROFILE);self.assertEqual(repeat_signature(r['bytes']),repeat_signature(r2['bytes']))
    def test_stress(self):
        source=stress();r=format_docx(source,PROFILE);p=Package(r['bytes']);b=first(p.document.documentElement,W,'body');ps=children(b,W,'p');ss=[text(n) for n in ps]
        self.assertTrue(r['has_toc']);self.assertIn('студент группы ТЕСТ-42',ss);self.assertIn('Синтетический Автор А.А.',ss);self.assertFalse(any('(укажи ' in s.casefold() for s in ss))
        # V10: explicit owner correction supersedes the former 16-point topic.
        for t,size in (('МИНИСТЕРСТВО НАУКИ И ВЫСШЕГО ОБРАЗОВАНИЯ','32'),
                       ('УЧЕБНЫЙ ИНСТИТУТ СИСТЕМ','32'),('Кафедра расчётов','28'),
                       ('Расчётно-графическая работа','28'),('Проверка точности измерений','28')):
            n=next(n for n in ps if text(n)==t)
            self.assertEqual(value(first(first(n.getElementsByTagNameNS(W,'r')[0],W,'rPr'),W,'sz')),size,t)
        n=next(n for n in ps if text(n)=='Содержание');self.assertEqual(value(first(first(n,W,'pPr'),W,'jc')),'center');rp=first(n.getElementsByTagNameNS(W,'r')[0],W,'rPr');self.assertEqual(value(first(rp,W,'b')),'1');self.assertEqual(value(first(rp,W,'i')),'0')
        bib=next(n for n in ps if text(n)=='Список литературы');self.assertEqual(value(first(first(first(bib,W,'pPr'),W,'numPr'),W,'numId')),'0')
        entries=[n for n in ps if paragraph_style(n).endswith('FKBibliography')];self.assertEqual(len(entries),2)
        for n in entries:
            ind=first(first(n,W,'pPr'),W,'ind');self.assertEqual(value(ind,'firstLine'),'709');self.assertIn(value(ind,'hanging'),('','0'))
        self.assertFalse(any(i['severity']=='error' for i in r['independent_acceptance']['issues']),r['independent_acceptance'])
        self.assertIn('landscape',[value(n,'orient') for n in p.document.getElementsByTagNameNS(W,'pgSz')]);self.assertEqual(len(p.document.getElementsByTagNameNS(M,'oMath')),1)
        r2=format_docx(r['bytes'],PROFILE);self.assertEqual(repeat_signature(r['bytes']),repeat_signature(r2['bytes']))

if __name__=='__main__':unittest.main()
