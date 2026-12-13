import io
import unittest
from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from engine_py.fkgost.autonomous import analyze, format_docx
from engine_py.fkgost.opc import Package, W, first
from engine_py.fkgost.analyze import text
from engine_py.fkgost.word import value
from tests.test_styles import PROFILE


def fixture():
    d=Document()
    def heading(t):
        p=d.add_paragraph();p.alignment=1;p.add_run(t).bold=True
    def item(t,num,underlined=False):
        p=d.add_paragraph();np=p._p.get_or_add_pPr().get_or_add_numPr()
        for k,v in [('ilvl','0'),('numId',str(num))]:
            el=OxmlElement('w:'+k);el.set(qn('w:val'),v);np.append(el)
        p.add_run(t).underline=underlined
    heading('Задание:')
    item('Первый вопрос',5);item('Второй вопрос',5)
    heading('Решение')
    item('Рассчитать давление',6,True);d.add_paragraph('Данные для первого расчёта.')
    item('Рассчитать расход',6,True);d.add_paragraph('Данные для второго расчёта.')
    heading('Выводы');d.add_paragraph('Расчёт выполнен.')
    heading('Список используемой литературы');item('Учебное пособие',7)
    b=io.BytesIO();d.save(b);return b.getvalue()


class AutoReportTocTests(unittest.TestCase):
    def test_detect_hierarchy_and_generate_toc(self):
        b=fixture();a=analyze(b,PROFILE)
        by_text={i['preview']:i for i in a['blocks']}
        self.assertEqual(by_text['Решение']['level'],1)
        self.assertEqual(by_text['Первый вопрос']['kind'],'list')
        self.assertEqual(by_text['Рассчитать давление']['level'],2)
        self.assertEqual(by_text['Рассчитать расход']['level'],2)
        self.assertEqual(by_text['Список используемой литературы']['level'],1)
        r=format_docx(b,PROFILE);self.assertEqual(r['audit']['status'],'PASS');self.assertTrue(r['has_toc'])
        doc=Package(r['bytes']).document
        links=[text(h) for h in doc.getElementsByTagNameNS(W,'hyperlink') if value(h,'anchor').startswith('fk_toc_')]
        self.assertEqual(links,['1. Задание:','2. Решение','2.1. Рассчитать давление','2.2. Рассчитать расход','Выводы','Список используемой литературы'])
        for t in ('Задание:', 'Решение','Выводы','Список используемой литературы'):
            p=next(p for p in doc.getElementsByTagNameNS(W,'p') if text(p)==t)
            self.assertEqual(value(first(first(p,W,'pPr'),W,'pageBreakBefore')),'1')
        for t in ('Рассчитать давление','Рассчитать расход'):
            p=next(p for p in doc.getElementsByTagNameNS(W,'p') if text(p)==t)
            self.assertEqual(value(first(first(p,W,'pPr'),W,'pageBreakBefore')),'0')
    def test_explicit_toc_opt_out(self):
        self.assertFalse(format_docx(fixture(),PROFILE,{'toc':False})['has_toc'])
    def test_unstructured_note_does_not_get_empty_toc(self):
        d=Document();d.add_paragraph('Обычная заметка без разделов.');b=io.BytesIO();d.save(b)
        self.assertFalse(format_docx(b.getvalue(),PROFILE)['has_toc'])

    def test_toc_levels_share_absolute_right_tab(self):
        result=format_docx(fixture(),PROFILE)
        doc=Package(result['bytes']).document
        rows=[p for p in doc.getElementsByTagNameNS(W,'p') if any(value(h,'anchor').startswith('fk_toc_') for h in p.getElementsByTagNameNS(W,'hyperlink'))]
        self.assertEqual(len(rows),6)
        offsets=set()
        for p in rows:
            pp=first(p,W,'pPr'); tab=first(first(pp,W,'tabs'),W,'tab')
            self.assertEqual(value(tab,'pos'),str(PROFILE['object_width_twips']))
            self.assertEqual(value(tab),'right');self.assertEqual(value(tab,'leader'),'dot')
            offsets.add(value(first(pp,W,'ind'),'left'))
        self.assertEqual(len(offsets),2)
