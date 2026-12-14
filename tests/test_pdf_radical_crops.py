"""The root and its left-hand side may be separate regional candidates."""
import unittest
from io import BytesIO
from docx import Document
import fitz
from scripts.pdf_regions import _combine_formula_crops
from scripts.pdf_import import add_visual

def example(mode='normal'):
    pdf=fitz.open()
    p=pdf.new_page()
    p.insert_text((100,116),'X =',fontsize=12)
    equal=fitz.Rect(p.get_text('words')[-1][:4])
    origin=equal.x1+3
    points=[(0,14),(2,12),(5,19),(9,0),(66,0),(66,.7),(9.7,.7),
            (5.4,21),(4.7,21),(1.5,13),(.35,14.4)]
    if mode=='reverse':points=points[::-1]
    if mode=='chart':
        p.draw_rect((origin,99,origin+66,120),color=(0,0,0))
    else:
        p.draw_polyline([(origin+x,99+y)for x,y in points],color=None,
                        fill=(1,0,0)if mode=='colored'else (0,0,0),closePath=True)
    if mode!='empty':p.insert_text((origin+13,115),'a + b',fontsize=10)
    if mode=='ink':p.draw_rect((origin+12,92,origin+25,95),fill=(0,0,0))
    if mode=='rule':p.draw_line((origin+11,102),(origin+34,102))
    if mode=='annot':p.add_text_annot((origin+8,110),'Note')
    if mode=='image':p.insert_image((origin+32,107,origin+44,112),stream=b'P6\n2 1\n255\n'+bytes([0,5,45,2,1,1]))
    a={'kind':'visual','reason':'math_line_region','covered_text':'X ='if mode!='plain'else 'X',
       'box':[70,88,origin-1 if mode!='gap' else origin-8,126]}
    b={'kind':'visual','reason':'regional_graphic','box':[origin-1,97,origin+68,122]}
    return pdf,p,[a,b]

class TrailingRadical(unittest.TestCase):
    def assert_join(self,mode):
        pdf,p,blocks=example(mode)
        merged=_combine_formula_crops(p,blocks)
        self.assertEqual(len(merged),1)
        box=fitz.Rect(merged[0]['box'])
        self.assertEqual(box,fitz.Rect(blocks[0]['box'])|fitz.Rect(blocks[1]['box']))
        doc=Document()
        add_visual(doc,p,merged[0],[])
        shape=doc.inline_shapes[0]
        self.assertEqual(doc.part.related_parts[shape._inline.graphic.graphicData.pic.blipFill.blip.embed].blob,
                         p.get_pixmap(matrix=fitz.Matrix(3,3),clip=box).tobytes('png'))
        pdf.close()

    def test_exact_painted_union(self):
        self.assert_join('normal')

    def test_same_geometry_with_opposite_winding(self):
        self.assert_join('reverse')

    def test_dont_absorb_other_elements(self):
        for mode in ('chart','colored','ink','rule','plain','gap','empty','annot','image'):
            with self.subTest(mode=mode):
                pdf,p,blocks=example(mode)
                self.assertEqual(_combine_formula_crops(p,blocks),blocks)
                pdf.close()

    def test_adjacent_third_block_vetoes_union(self):
        pdf,p,blocks=example()
        blocks.append({'kind':'table','box':[140,89,160,91]})
        self.assertEqual(_combine_formula_crops(p,blocks),blocks)
        pdf.close()
