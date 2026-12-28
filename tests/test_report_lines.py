from io import BytesIO
from unittest import TestCase
from docx import Document
from engine_py.fkgost.web_export import format_site_docx
from tests.test_styles import PROFILE


class ReportLines(TestCase):
    def test_manual_breaks_equations_and_navigation(self):
        doc=Document()
        doc.add_heading('План эксперимента',1)
        doc.add_paragraph('1. Измерить скорость.\n2. Сравнить результаты.')
        doc.add_heading('Расчёты',1)
        doc.add_paragraph('ln(V₂/V₁) = ln(70/110) = -0.45\nМодель:\nRz = C₀·V^-1.764·s^1')
        buf=BytesIO()
        doc.save(buf)
        data=buf.getvalue()
        for _ in range(2):
            result=format_site_docx(data,PROFILE)
            self.assertNotEqual(result['independent_acceptance']['status'],'FAIL')
            data=result['bytes']
            out=Document(BytesIO(data))
            items=[p for p in out.paragraphs if p.text in ('1. Измерить скорость.','2. Сравнить результаты.')]
            self.assertEqual([p.paragraph_format.first_line_indent.twips for p in items],[709,709])
            body=out._element.body
            self.assertEqual(len(body.xpath('./w:p/m:oMath')),2)
            self.assertEqual(len(body.xpath('.//m:sSup')),2)
            self.assertEqual(len(body.xpath('./w:p[m:oMath]/w:pPr/w:tabs/w:tab[@w:val="center"]')),2)
            links=body.xpath('./w:p/w:hyperlink[.//w:tab]/@w:anchor')
            self.assertEqual(len(links),2)
            self.assertEqual(links,body.xpath('./w:p/w:bookmarkStart[starts-with(@w:name,"fk_toc_")]/@w:name'))
