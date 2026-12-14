"""No dictionary: the same document must supply the complete heading."""
from io import BytesIO
import unittest
import fitz
from docx import Document
from scripts.pdf_import import convert


def example(*,target=('Скоро\nсть','Давле\nние'),sources=(('Скорость','Давление'),),
            width=41,offset=0,body_only=False):
    with fitz.open() as pdf:
        font=fitz.Font('tiro')
        for n,row in enumerate((target,*sources)):
            page=pdf.new_page()
            page.insert_font(fontname='fixture',fontbuffer=font.buffer)
            size=width if n==0 else 158
            for i in range(3):page.draw_line((60+size*i,90),(60+size*i,240))
            for y in (90,165,240):page.draw_line((60,y),(60+2*size,y))
            for i,value in enumerate(row):
                values=(value,'004217')
                if not n and body_only:values=values[::-1]
                for r,content in enumerate(values):
                    for j,t in enumerate(content.split('\n')):
                        x=60+size*(i+.5)-font.text_length(t,fontsize=12)/2
                        if not n:x+=offset
                        page.insert_text((x,110+75*r+18*j),t,fontname='fixture',fontsize=12)
        return pdf.tobytes()


def read(data,index=0):
    return [c.text for c in Document(BytesIO(data)).tables[0].rows[index].cells]


class PdfHeaderWords(unittest.TestCase):
    def test_exact_wider_peer_and_narrow_geometry_survive_repeat(self):
        from engine_py.fkgost.autonomous import format_docx
        from tests.test_styles import PROFILE
        data,report=convert(example())
        self.assertEqual(report[0]['rejoined_header_cells'],2)
        self.assertEqual(report[0]['rejoined_header_breaks'],2)
        self.assertTrue(report[0]['review_required'])
        for step in range(3):
            self.assertEqual(read(data),['Скорость','Давление'])
            self.assertEqual(read(data,1),['004217']*2)
            if step<2:data=format_docx(data,PROFILE)['bytes']

    def test_no_guess_without_whole_label_or_agreement(self):
        for changes in (dict(sources=()),dict(sources=(('Скорость','Значение'),)),
                        dict(sources=(('Скорость','Давление'),('Скоро сть','Давление'))),
                        dict(width=80),dict(offset=3)):
            with self.subTest(changes=changes):
                data,report=convert(example(**changes))
                self.assertNotIn('rejoined_header_cells',report[0])
                self.assertEqual(read(data),['Скоро\nсть','Давле\nние'])

    def test_word_boundaries_punctuation_and_units_are_significant(self):
        sample=('Скоро\nсть,\nкм','Давле\nние,\nПа')
        data,_=convert(example(target=sample,sources=(('Скорость, км','Давление, Па'),)))
        self.assertEqual(read(data),['Скорость,\nкм','Давление,\nПа'])
        for wrong in ('Давление, кПа','Давление Па','давление, Па'):
            data,_=convert(example(target=sample,sources=(('Скорость, км',wrong),)))
            self.assertEqual(read(data),list(sample))

    def test_data_rows_never_repaired(self):
        data,_=convert(example(body_only=True))
        self.assertEqual(read(data),['004217']*2)
        self.assertEqual(read(data,1),['Скоро\nсть','Давле\nние'])
