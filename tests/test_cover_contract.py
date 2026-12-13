import io,json,unittest,re
from pathlib import Path
from docx import Document
from engine_py.fkgost.autonomous import format_docx
from engine_py.fkgost.opc import Package,W,REL,children,first
from engine_py.fkgost.word import value
from engine_py.fkgost.analyze import text
from engine_py.fkgost.fields import has_field
from engine_py.fkgost.strict import empty
PROFILE=json.loads((Path(__file__).resolve().parents[1]/'profiles/default.json').read_text())

class CoverContract(unittest.TestCase):
    def test_title_and_people(self):
        d=Document()
        for t in ['МИНИСТЕРСТВО НАУКИ И ВЫСШЕГО ОБРАЗОВАНИЯ РОССИЙСКОЙ ФЕДЕРАЦИИ Учебный институт испытаний','Кафедра моделей','Расчётно-графическая работа','Оценка параметров','Проверил: к.т.н., доцент Иванов И.И. / Выполнил: Петров П.П. / группа НГ-42','Москва 2026']:d.add_paragraph(t)
        d.add_page_break();d.add_heading('Введение',1);d.add_paragraph('Текст.');b=io.BytesIO();d.save(b)
        r=format_docx(b.getvalue(),PROFILE);p=Package(r['bytes']);body=first(p.document.documentElement,W,'body');ps=children(body,W,'p');ss=[text(n) for n in ps];print(ss)
        self.assertEqual(ss[:3],['МИНИСТЕРСТВО НАУКИ И ВЫСШЕГО ОБРАЗОВАНИЯ','РОССИЙСКОЙ ФЕДЕРАЦИИ','УЧЕБНЫЙ ИНСТИТУТ ИСПЫТАНИЙ']);self.assertIn('Факультет (укажи факультет)',ss);self.assertEqual(ss[ss.index('Факультет (укажи факультет)')-1],'');self.assertEqual(ss[ss.index('Кафедра моделей')-1],'Факультет (укажи факультет)');self.assertIn('Курс (укажи дисциплину)',ss);self.assertIn('Вариант (укажи номер варианта)',ss)
        for n in ps[:2]:self.assertEqual(value(first(first(n,W,'pPr'),W,'spacing'),'line'),'360')
        i=ss.index('Выполнил:');self.assertEqual(ss[i:i+3],['Выполнил:','студент группы НГ-42','Петров П.П.'])
        self.assertIn('Иванов И.И.',ss);self.assertTrue(any('к.т.н.' in s and 'доцент' in s for s in ss))
        for n in ps[i:ss.index('Москва, 2026')]:
            if text(n):self.assertEqual(value(first(first(n,W,'pPr'),W,'jc')),'right')
        sect=p.document.getElementsByTagNameNS(W,'sectPr')[0];refs={value(n,'type'):p.rels[p.main][n.getAttributeNS(REL[:-1],'id')][1] for n in children(sect,W,'footerReference')};ft=p.dom(refs['first']);self.assertIn('Москва, 2026',ss);self.assertNotIn('Москва, 2026',text(ft.documentElement));self.assertFalse(has_field(ft,'PAGE'));self.assertTrue(has_field(p.dom(refs['default']),'PAGE'))
    def test_gap_and_contents(self):
        d=Document();d.add_paragraph('Учебный институт');d.add_paragraph('Кафедра моделей');d.add_paragraph('Расчётная работа');d.add_paragraph('Москва, 2026');d.add_page_break();d.add_paragraph('Содержание');d.add_paragraph('Введение ........ 3');d.add_paragraph('1. Исходные данные ........ 4');d.add_paragraph('Примечание: расчёт приведён для учебного условного объекта. Оглавление набрано вручную и не соответствует страницам.');d.add_heading('Введение',1);d.add_paragraph('Текст.');d.add_heading('1. Исходные данные',1);d.add_paragraph('Таблица 1 – Параметры');t=d.add_table(rows=2,cols=2);t.cell(0,0).text='Параметр';t.cell(0,1).text='Значение';t.cell(1,0).text='Давление';t.cell(1,1).text='3,1';d.add_paragraph('Пояснение.');b=io.BytesIO();d.save(b)
        p=Package(format_docx(b.getvalue(),PROFILE)['bytes']);body=first(p.document.documentElement,W,'body');ns=children(body);intro=next(i for i,n in enumerate(ns) if text(n)=='Введение');note=next(i for i,n in enumerate(ns) if text(n).startswith('Примечание:'));self.assertGreater(note,intro);self.assertNotIn('Оглавление набрано вручную',text(ns[note]));tbl=next(n for n in ns if n.localName=='tbl');gap=ns[ns.index(tbl)+1];self.assertTrue(empty(gap));self.assertEqual(value(first(first(gap,W,'pPr'),W,'spacing'),'line'),'240')
    def test_fragmented_pdf_cover(self):
        d=Document()
        for t in ['МИНИСТЕРСТВО ОБРАЗОВАНИЯ','Условный институт газовых технологий','Кафедра промысловых систем','ОТЧЁТ','по учебной дисциплине','Расчёт гидравлического','сопротивления газового шлейфа','Выполнил: группа ГТ-42','Смирнов А.П.','Проверила: Е. В. Орлова','УЧЕБНЫЙ ПРИМЕР • ДАННЫЕ ВЫМЫШЛЕННЫЕ','Москва 2026']:d.add_paragraph(t)
        d.add_page_break();d.add_heading('Введение',1);d.add_paragraph('Текст.');b=io.BytesIO();d.save(b)
        p=Package(format_docx(b.getvalue(),PROFILE)['bytes']);body=first(p.document.documentElement,W,'body');ps=children(body,W,'p');ss=[text(n) for n in ps]
        expected=['МИНИСТЕРСТВО НАУКИ И ВЫСШЕГО ОБРАЗОВАНИЯ','РОССИЙСКОЙ ФЕДЕРАЦИИ','УСЛОВНЫЙ ИНСТИТУТ ГАЗОВЫХ ТЕХНОЛОГИЙ','','Факультет (укажи факультет)','Кафедра промысловых систем','Курс (укажи дисциплину)','','Отчёт','Расчёт гидравлического сопротивления газового шлейфа','Вариант (укажи номер варианта)']
        self.assertEqual(ss[:len(expected)],expected);self.assertNotIn('по учебной дисциплине',ss);self.assertGreater(ss.index('УЧЕБНЫЙ ПРИМЕР • ДАННЫЕ ВЫМЫШЛЕННЫЕ'),ss.index('Введение'))
        self.assertEqual(value(first(first(first(ps[8],W,'pPr'),W,'rPr'),W,'b')),'1')
