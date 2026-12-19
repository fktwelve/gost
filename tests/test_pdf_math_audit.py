"""Small public fixtures: exact OMML tree, identity and disambiguation."""
from io import BytesIO
import unittest

import fitz
from docx import Document
from docx.oxml.ns import qn
from scripts.pdf_import import convert
from scripts.pdf_math import reconstruct
from scripts.pdf_audit_next import independent_pdf_audit


def sample(*,expr='z = x^(1+2/3)',shift=None,ruled=False,bar=True,repeat=False,clash=False):
    with fitz.open() as pdf:
        page=pdf.new_page()
        for i in range(2 if repeat else 1):
            y=200+100*i
            if ruled:
                page.insert_text((100,y),'r =',fontsize=15)
                if bar:page.draw_line((127,y-5),(165,y-5))
                for dy,t in ((-14,'12'),(10,'34')):
                    page.insert_text((146-fitz.get_text_length(t,fontsize=11)/2,y+dy),t)
            else:
                page.insert_text((100,y),expr,fontsize=15)
                if shift is not None:
                    page.insert_text((100+fitz.get_text_length(expr,fontsize=15),y+shift),'2',fontsize=10)
            page.insert_text((510,y),'(1)' if clash else f'({i+1})',fontsize=12)
        return pdf.tobytes()


def audit(raw,result):
    if not isinstance(result,bytes):
        stream=BytesIO();result.save(stream);result=stream.getvalue()
    return independent_pdf_audit(raw,result)['pages'][0]


class MathEvidence(unittest.TestCase):
    def assert_unresolved(self,raw,result):
        page=audit(raw,result)
        self.assertTrue(page['review_required'])
        self.assertEqual(page['math_evidence']['status'],'UNRESOLVED')

    def test_group_only_explicit_fraction_terms(self):
        for inner in ('a+b/c','a/b+c','a/b*c','a/b−c','a/b·c','a/b/c'):
            for expr in ('v = √('+inner+')','v = y^('+inner+')'):
                with self.subTest(expr=expr):
                    m=reconstruct([(0,0,180,25,expr)],[])
                    self.assertIsNotNone(m)
                    self.assertEqual(list(m.iter(qn('m:f'))),[])
                    self.assertIn(inner,''.join(c.text for c in m.iter(qn('m:t'))))
        for inner in ('(a+b)/c','a/(b+c)','(a+b)/(c+d)'):
            m=reconstruct([(0,0,180,25,'v = √('+inner+')')],[])
            self.assertEqual(len(list(m.iter(qn('m:f')))),1)

    def test_precedence_in_actual_pdf_and_both_format_passes(self):
        from engine_py.fkgost.autonomous import format_docx
        from tests.test_styles import PROFILE
        raw=sample();data,report=convert(raw)
        self.assertEqual(report[0]['recovered_equations'],1)
        self.assertEqual(audit(raw,data)['math_evidence']['digits_in_math'],3)
        for step in range(3):
            tree=Document(BytesIO(data))._element.body
            self.assertEqual(tree.xpath('.//m:f'),[])
            self.assertEqual(''.join(tree.xpath('.//m:sup/m:r/m:t/text()')),'1+2/3')
            if step<2:data=format_docx(data,PROFILE)['bytes']

    def test_raised_and_lowered_digits_not_pasted_onto_baseline(self):
        from engine_py.fkgost.autonomous import format_docx
        from tests.test_styles import PROFILE
        for shift,tag,part in ((-6,'sSup','sup'),(2,'sSub','sub')):
            raw=sample(expr='v = x',shift=shift);data,report=convert(raw)
            self.assertEqual(report[0]['recovered_equations'],1)
            for step in range(3):
                tree=Document(BytesIO(data))._element.body
                self.assertEqual(tree.xpath(f'.//m:{tag}/m:e/m:r/m:t/text()'),['x'])
                self.assertEqual(tree.xpath(f'.//m:{tag}/m:{part}/m:r/m:t/text()'),['2'])
                if step<2:data=format_docx(data,PROFILE)['bytes']
        raw=sample(expr='v = x2');data,_=convert(raw)
        self.assertFalse(Document(BytesIO(data))._element.body.xpath('.//m:sSup|.//m:sSub'))

    def test_ambiguous_vertical_shift_requires_a_local_crop(self):
        data,report=convert(sample(expr='v = x',shift=-1))
        self.assertTrue(report[0]['review_required'])
        self.assertEqual(report[0]['recovered_equations'],0)
        doc=Document(BytesIO(data))
        self.assertEqual(len(doc.inline_shapes),1)
        self.assertLess(doc.inline_shapes[0].width,100*36000)

    def test_bar_and_position_must_match_numerator_and_denominator(self):
        raw=sample(ruled=True);data,_=convert(raw)
        page=audit(raw,data)
        self.assertTrue(page['review_required'])  # raw diagnostics not waived
        self.assertEqual(page['math_evidence'],{'equations':1,'digits_in_math':4,
            'drawn_fractions':1,'status':'NUMBERED_EXPRESSIONS_MATCH','layout_verified':False})
        self.assert_unresolved(sample(ruled=True,bar=False),data)
        doc=Document(BytesIO(data))
        numerator,denominator=doc._element.body.xpath('.//m:num|.//m:den')
        numerator.tag=qn('m:den');denominator.tag=qn('m:num')
        denominator.addnext(numerator)
        self.assert_unresolved(raw,doc)

    def test_equal_counts_wrong_sign_script_order_or_label(self):
        raw=sample();data,_=convert(raw)
        for mutation in ('sign','reorder','label','script','hide'):
            with self.subTest(mutation=mutation):
                doc=Document(BytesIO(data));body=doc._element.body
                if mutation=='sign':body.xpath('.//m:t[text()="+"]')[0].text='-'
                elif mutation=='reorder':
                    a,b=body.xpath('.//m:t[text()="1" or text()="2"]')
                    a.text,b.text=b.text,a.text
                elif mutation=='label':body.xpath('.//w:t')[0].text='(2)'
                elif mutation=='hide':
                    from docx.oxml import OxmlElement
                    body.xpath('.//m:r/w:rPr')[0].append(OxmlElement('w:vanish'))
                else:
                    body.xpath('.//m:sSup')[0].tag=qn('m:sSub')
                    body.xpath('.//m:sup')[0].tag=qn('m:sub')
                self.assert_unresolved(raw,doc)

    def test_duplicate_identity_and_reordering_are_not_proved(self):
        raw=sample(repeat=True);data,_=convert(raw)
        self.assertEqual(audit(raw,data)['math_evidence']['equations'],2)
        doc=Document(BytesIO(data))
        a,b=doc.paragraphs
        b._p.addnext(a._p)
        self.assert_unresolved(raw,doc)
        raw=sample(repeat=True,clash=True);data,_=convert(raw)
        self.assert_unresolved(raw,data)
