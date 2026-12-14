"""Reproducible regressions from release audit. No private fixtures."""
import io
import unittest
from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from engine_py.fkgost.acceptance import compare
from scripts.stress_matrix import p
from tests.test_r4_hardening import make


def linked(target='https://example.org/a', active=True):
    d=Document(); para=d.add_paragraph()
    if active:
        h=OxmlElement('w:hyperlink');h.set(qn('r:id'),para.part.relate_to(target,RT.HYPERLINK,is_external=True))
        run=OxmlElement('w:r');t=OxmlElement('w:t');t.text='Учебный источник';run.append(t);h.append(run);para._p.append(h)
    else:para.add_run('Учебный источник')
    f=io.BytesIO();d.save(f);return f.getvalue()


class IntegrityFollowup(unittest.TestCase):
    def test_external_link_cannot_be_silently_removed(self):
        self.assertEqual(compare(linked(),linked())['status'],'PASS')
        for changed in (linked(active=False),linked('https://example.org/b')):
            with self.subTest():
                result=compare(linked(),changed)
                self.assertEqual(result['status'],'FAIL',result)
                self.assertIn('external_hyperlinks_changed',[i['code'] for i in result['issues']])

    def test_number_in_numbered_list_is_not_list_prefix(self):
        props='<w:numPr><w:ilvl w:val="0"/><w:numId w:val="5"/></w:numPr><w:outlineLvl w:val="9"/>'
        src=make(p('4217 измерений выполнено',props));dst=make(p('измерений выполнено',props))
        result=compare(src,dst)
        self.assertIn('source_tokens_missing_or_rewritten',[i['code'] for i in result['issues']])
        self.assertNotEqual(result['status'],'PASS')

    def test_pdf_toc_classifies_without_rewriting_heading(self):
        from scripts.pdf_import import fix_pdf_structure
        def block(s):return {'kind':'paragraph','text':s,'box':[0,0,100,20],'bold':False,'heading':0,'align':'left','centered':False}
        r=fix_pdf_structure([block('1.2 РАСЧЁТ ДАВЛЕНИЯ\nТекст после заголовка.')],['1.2 Расчет давления'],3)
        self.assertEqual([x['heading'] for x in r],[2,0])
        self.assertEqual(r[0]['text'],'1.2 РАСЧЁТ ДАВЛЕНИЯ')
        self.assertEqual(r[1]['text'],'Текст после заголовка.')

    def test_pdf_wrapped_heading_classifies_without_copying_toc(self):
        from scripts.pdf_import import fix_pdf_structure
        def block(s):return {'kind':'paragraph','text':s,'box':[0,0,100,20],'bold':False,'heading':0,'align':'left','centered':False}
        r=fix_pdf_structure([block('1.2 РАСЧЁТ'),block('ДАВЛЕНИЯ'),block('Текст.')],['1.2 Расчет давления'],3)
        self.assertEqual([x['heading'] for x in r],[2,0]);self.assertEqual(r[0]['text'],'1.2 РАСЧЁТ ДАВЛЕНИЯ')

    def test_repeated_subsections_not_random_bold_paragraphs(self):
        from engine_py.fkgost.analyze import analyze
        from scripts.stress_matrix import table
        def bold(s):return '<w:p><w:pPr><w:jc w:val="center"/></w:pPr><w:r><w:rPr><w:b/></w:rPr><w:t>'+s+'</w:t></w:r></w:p>'
        def item(n):return p('Выполнить расчёт.',f'<w:numPr><w:numId w:val="{n}"/></w:numPr>')
        root=p('Раздел расчётов','<w:outlineLvl w:val="0"/>')
        src=make(root+bold('Метод первый')+item(4)+bold('Метод второй')+item(5)+bold('Пояснение')+p('Обычный текст.')+bold('Вариант первый')+p('Таблица 1 – Параметры')+table([['x'],['1']])+bold('Вариант второй')+p('')+p('Таблица 2 – Параметры')+table([['x'],['2']])+p('Заключение')+bold('Не глава')+item(6))
        a=analyze(src); found={b['preview']:b['kind'] for b in a['blocks']}
        for name in ('Метод первый','Метод второй','Вариант первый','Вариант второй'):self.assertEqual(found[name],'heading',a)
        for name in ('Пояснение','Не глава'):self.assertEqual(found[name],'candidate_heading',a)
