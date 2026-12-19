import io
import unittest

from engine_py.fkgost.autonomous import format_docx
from engine_py.fkgost.opc import Package,W,first
from engine_py.fkgost.analyze import paragraph_style,visible_text
from engine_py.fkgost.word import value
from tests.test_styles import PROFILE

class HeadingNumberRepeat(unittest.TestCase):
    def test_explicit_nonsequential_section_numbers_are_not_renumbered(self):
        from docx import Document
        d=Document()
        for heading in ('1. Методика','4. Результаты','7. Выводы'):
            d.add_heading(heading,level=1)
            d.add_paragraph('См. раздел 4. Ссылка должна остаться верной.')
        buf=io.BytesIO()
        d.save(buf)
        first_result=format_docx(buf.getvalue(),PROFILE)
        second_result=format_docx(first_result['bytes'],PROFILE)
        for result in (first_result,second_result):
            headings={}
            for n in Package(result['bytes']).document.getElementsByTagNameNS(W,'p'):
                if paragraph_style(n).endswith('Heading1'):
                    headings[visible_text(n).strip()]=value(first(first(first(n,W,'pPr'),W,'numPr'),W,'numId'))
            self.assertGreater(int(headings['Методика']),0)
            self.assertEqual(headings['4. Результаты'],'0')
            self.assertEqual(headings['7. Выводы'],'0')
            self.assertIn('heading_numbering_preserved_review',result['warnings'])

    def test_prefixed_conclusion_keeps_first_pass_word_numbering(self):
        from docx import Document
        d=Document()
        for heading in ('Введение','1. Методика','2. Заключение'):
            d.add_heading(heading,level=1);d.add_paragraph('Текст контрольного раздела.')
        buf=io.BytesIO();d.save(buf)
        a=format_docx(buf.getvalue(),PROFILE)['bytes']
        b=format_docx(a,PROFILE)['bytes']
        def headings(raw):
            p=Package(raw);result={}
            for n in p.document.getElementsByTagNameNS(W,'p'):
                t=visible_text(n).strip()
                if t not in ('Введение','Заключение'):continue
                style=paragraph_style(n)
                if style.endswith(('Heading1','FKUnnumbered')):
                    result[t]=(style,value(first(first(first(n,W,'pPr'),W,'numPr'),W,'numId')))
            return result
        x,y=headings(a),headings(b)
        self.assertTrue(x['Введение'][0].endswith('FKUnnumbered'))
        self.assertEqual(x['Введение'][1],'')
        self.assertTrue(x['Заключение'][0].endswith('Heading1'))
        self.assertGreater(int(x['Заключение'][1]),0)
        self.assertEqual(x,y)
