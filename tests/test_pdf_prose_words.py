"""Public PDF fixtures: only attested physical intra-word wraps may be joined."""
from io import BytesIO
import unittest

import fitz
from docx import Document

from scripts.pdf_import import convert


def example(*,left='темпера-',right='тура.',witness='температура',
            gap=20,offset=0,large=False,short=False,inline=False,center=False,heading=False,
            formula=False,table=False):
    with fitz.open() as pdf:
        font=fitz.Font('tiro')
        prefix='На рисунке показано, как меняется среднесуточная '
        if heading:
            prefix='1.3 '+prefix
            cover=pdf.new_page()
            cover.insert_text((60,65),'Cover')
            contents=pdf.new_page()
            contents.insert_font(fontname='fixture',fontbuffer=font.buffer)
            contents.insert_text((60,65),'Содержание',fontname='fixture',fontsize=12)
            contents.insert_text((60,100),prefix+witness+' ........ 3',fontname='fixture',fontsize=12)
        if short:prefix='Измеренная '
        if formula:prefix='A = '+prefix
        first=prefix+left
        width=font.text_length(first,fontsize=12)
        page=pdf.new_page(width=width/.79 if not short else 420,height=550)
        page.insert_font(fontname='fixture',fontbuffer=font.buffer)
        start=page.rect.width*.105
        second=(page.rect.width-font.text_length(right,fontsize=12))/2 if center else start+offset
        page.insert_text((start,100),first+(' '+right if inline else ''),fontname='fixture',fontsize=12)
        if not inline:
            page.insert_text((second,100+gap),right,fontname='fixture',fontsize=14 if large else 12)
        if table:
            for x in (start-8,page.rect.width-start+7,page.rect.width-5):
                page.draw_line((x,70),(x,185))
            for y in (70,136,185):
                page.draw_line((start-8,y),(page.rect.width-5,y))
            page.insert_text((start,165),'004217',fontname='fixture',fontsize=12)
        peer=pdf.new_page()
        peer.insert_font(fontname='fixture',fontbuffer=font.buffer)
        peer.insert_text((60,100),'В этом документе измеряется '+witness+'.',fontname='fixture',fontsize=12)
        return pdf.tobytes()


class VerifiedProseWords(unittest.TestCase):
    def test_same_column_and_centered_lines_with_a_physical_witness_survive_repeat(self):
        from engine_py.fkgost.autonomous import format_docx
        from tests.test_styles import PROFILE
        for centered in (False,True):
            with self.subTest(centered=centered):
                raw,meta=convert(example(center=centered),delivery=True)
                self.assertEqual(meta[0].get('rejoined_prose_words'),1)
                self.assertTrue(meta[0]['review_required'])
                for step in range(3):
                    d=Document(BytesIO(raw))
                    self.assertTrue(any(p.text.endswith('среднесуточная температура.') for p in d.paragraphs))
                    self.assertFalse(any('темпера-' in p.text for p in d.paragraphs))
                    if step!=2:raw=format_docx(raw,PROFILE)['bytes']

    def test_keep_unconfirmed_or_competing_forms_and_nonprose(self):
        for options in ({'witness':'Температура'},{'witness':'температуры'},
                        {'witness':'температура, темпера-тура'},
                        {'witness':'температура, темпера‑тура'},
                        {'witness':'температура, темпера тура'},
                        {'offset':20},{'gap':40},{'large':True},{'short':True},
                        {'formula':True},{'inline':True},{'left':'темпера–'},{'left':'темпера−'},
                        {'left':'темпера2-'},{'right':'тура2.'}):
            with self.subTest(**options):
                data,meta=convert(example(**options),delivery=True)
                self.assertFalse(meta[0].get('rejoined_prose_words'))
                doc=Document(BytesIO(data))
                self.assertTrue(any('темпера' in p.text and 'температура.' not in p.text for p in doc.paragraphs))

    def test_keep_numeric_and_table_values(self):
        data,meta=convert(example(table=True),delivery=True)
        self.assertFalse(meta[0].get('rejoined_prose_words'))
        doc=Document(BytesIO(data))
        self.assertEqual(len(doc.tables),1)
        self.assertIn('темпера-',doc.tables[0].cell(0,0).text)
        self.assertEqual(doc.tables[0].cell(1,0).text,'004217')

    def test_even_a_witnessed_heading_must_not_change_toc_matching(self):
        data,meta=convert(example(heading=True),delivery=True)
        self.assertFalse(meta[2].get('rejoined_prose_words'))
        doc=Document(BytesIO(data))
        titles=[p.text for p in doc.paragraphs if p.style.name=='Heading 2']
        self.assertEqual(len(titles),1)
        self.assertTrue(titles[0].endswith('темпера- тура'))
