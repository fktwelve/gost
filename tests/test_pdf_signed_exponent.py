"""Preserve physically raised, signed powers of ten without parsing equations."""
from io import BytesIO
import unittest

import fitz
from docx import Document

from scripts.pdf_import import _encoded_math, _prose_scripts, convert


def example(*,base='(45.2-193)*10',exponent='-3',shift=-4.5,size=8,gap=0,
            font='helv',tail=' m; literal *10-3.',regional=False):
    with fitz.open() as pdf:
        page=pdf.new_page()
        def add(x,y,t,z,f='helv'):
            page.insert_text((x,y),t,fontsize=z,fontname=f)
            return x+fitz.get_text_length(t,fontsize=z,fontname=f)
        x=add(80,100,'Measured '+base,12)
        x=add(x+gap,100+shift,exponent,size,font)
        add(x,100,tail,12)
        if regional:page.insert_text((410,670),'Stamp',rotate=90)
        return pdf.tobytes()


def marks(doc):
    return [(r.text,'up' if r.font.superscript else 'down')
            for p in doc.paragraphs for r in p.runs if r.font.superscript or r.font.subscript]


class SignedExponent(unittest.TestCase):
    def test_only_the_raised_signed_exponent_is_preserved(self):
        from engine_py.fkgost.autonomous import format_docx
        from tests.test_styles import PROFILE
        for base,exp in [('(45.2-193)*10','-3'),('3.2*10','+05')]:
            with self.subTest(exponent=exp):
                data,meta=convert(example(regional=True,base=base,exponent=exp),delivery=True)
                for n in range(3):
                    doc=Document(BytesIO(data))
                    self.assertEqual(marks(doc),[(exp,'up')])
                    self.assertEqual(sum('Measured '+base+exp+' m; literal *10-3.' in p.text
                                         for p in doc.paragraphs),1)
                    if n<2:data=format_docx(data,PROFILE)['bytes']
                self.assertEqual(meta[0]['prose_scripts'],1)
                self.assertTrue(meta[0]['review_required'])

    def test_never_infer_a_power_from_ordinary_arithmetic_or_an_unrelated_span(self):
        for options in ({'shift':0},{'shift':2},{'shift':-1},{'size':12},{'size':5},
                        {'gap':2},{'font':'cour'},{'base':'page 10'},{'base':'3*110'},
                        {'base':'3*10 '},{'exponent':'3'},{'exponent':'-a'},
                        {'exponent':'- 3'},{'exponent':'-3210'},{'tail':'m'}):
            with self.subTest(**options):
                data,_=convert(example(regional=True,**options),delivery=True)
                doc=Document(BytesIO(data))
                self.assertTrue(any('Measured' in p.text for p in doc.paragraphs))
                self.assertFalse(marks(doc))

    def test_strict_path_preserves_the_original_equation_as_a_crop(self):
        data,meta=convert(example(),delivery=True)
        doc=Document(BytesIO(data))
        self.assertEqual(len(doc.inline_shapes),1)
        self.assertEqual(meta[0]['visual_reasons'],['math_or_special_glyph'])
        self.assertFalse(any(p.text for p in doc.paragraphs))
        self.assertTrue(meta[0]['review_required'])

    def test_unicode_minus_needs_both_baseline_shift_and_superscript_flag(self):
        for dy,flags,expected in [(0,0,[]),(0,1,[]),(-4.5,0,[]),
                                   (-4.5,1,[(6,8,'superscript')])]:
            line={'bbox':(0,0,90,20),'dir':(1,0),'spans':[
                {'text':'1.3×10','font':'A','size':12,'origin':(0,14),'flags':0,'bbox':(0,0,48,18)},
                {'text':'−3','font':'A','size':8,'origin':(48,14+dy),'flags':flags,'bbox':(48,1,57,17)}]}
            with self.subTest(dy=dy,flags=flags):
                self.assertEqual(_prose_scripts([line],fitz.Rect(line['bbox']),'1.3×10−3'),expected)
                if expected:
                    # The conservative math encoder accepts digits only;
                    # don't feed a signed exponent to it as flat arithmetic.
                    self.assertIsNone(_encoded_math([(*line['bbox'],'1.3×10−3')],[line]))
