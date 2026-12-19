"""Public born-digital equation fragment with real numerator/denominator geometry."""
from io import BytesIO
import json
import unittest
import fitz
from docx import Document
from scripts.pdf_import import convert


def make_fraction(change=None):
    with fitz.open() as pdf:
        p=pdf.new_page()
        p.insert_text((60,65),'Original paragraph before')
        ref=p.insert_font(fontname='tiro')
        def math(x,y,text,size):p.insert_text((x,y),text,fontsize=size,fontname='tiro')
        if change!='reverse':math(82,119,'V =' if change!='no-equals' else 'V +',14)
        math(108,110 if change=='reverse' else 113,'Pd³',10)
        math(112 if change!='off-centre' else 124,125 if change=='reverse' else 133,'6',10)
        if change=='reverse':math(121,120,';',12)
        p.insert_text((60,180),'Original paragraph after')
        if change=='reverse':math(82,119,'V =',14)
        else:p.insert_text((127,120),'(4)'if change=='number' else ';',fontsize=12)
        if change!='no-bar':
            p.draw_rect((106,116,124,116.7),color=None,fill=(1,0,0)if change=='colour'else(0,0,0))
        if change=='second-bar':p.draw_rect((106,118,126,118.7),color=None,fill=(0,0,0))
        if change=='image':
            p.insert_image(fitz.Rect(84,127,99,134),stream=b'P6\n2 1\n255\n'+bytes([0,125,35,255,42,12]))
        # A custom Type 1 resource with a real pi glyph; no installed math font required.
        pdf.xref_set_key(ref,'BaseFont','/TimesMath')
        pdf.xref_set_key(ref,'Encoding','<</Type /Encoding /BaseEncoding /WinAnsiEncoding /Differences [80 /pi]>>')
        return pdf.tobytes()


def objects(doc):
    return [p.text.strip() or 'IMAGE' for p in doc.paragraphs if p.text.strip() or p._p.xpath('.//w:drawing')]


class Fractions(unittest.TestCase):
    def test_exact_source_expression_is_one_picture_at_original_position(self):
        for case in (None,'reverse'):
            with self.subTest(case=case):
                self.check_source(make_fraction(case))

    def check_source(self,src):
        data,meta=convert(src)
        doc=Document(BytesIO(data))
        self.assertEqual(meta[0].get('joined_fraction_regions'),1)
        self.assertTrue(meta[0]['review_required'])
        self.assertEqual(objects(doc),['Original paragraph before','IMAGE','Original paragraph after'])
        self.assertEqual(len(doc.inline_shapes),1)
        shape=doc.inline_shapes[0];desc=json.loads(shape._inline.docPr.get('descr'))
        blob=doc.part.related_parts[shape._inline.graphic.graphicData.pic.blipFill.blip.embed].blob
        with fitz.open(stream=src,filetype='pdf')as pdf:
            pg=pdf[0];clip=fitz.Rect(desc['bbox'])
            self.assertCountEqual(''.join(pg.get_text('text',clip=clip).split()),'V=πd³6;')
            self.assertTrue(clip.contains(pg.get_drawings()[0]['rect']))
            self.assertEqual(pg.get_pixmap(matrix=fitz.Matrix(3,3),clip=clip).tobytes('png'),blob)

    def test_unified_picture_survives_two_passes_between_the_same_lines(self):
        from engine_py.fkgost.autonomous import format_docx
        from tests.test_styles import PROFILE
        data,_=convert(make_fraction('reverse'))
        def picture(doc):
            self.assertEqual(len(doc.inline_shapes),1)
            shape=doc.inline_shapes[0]
            return doc.part.related_parts[shape._inline.graphic.graphicData.pic.blipFill.blip.embed].blob
        original=picture(Document(BytesIO(data)))
        for _ in range(2):
            data=format_docx(data,PROFILE)['bytes']
            doc=Document(BytesIO(data))
            self.assertEqual(picture(doc),original)
            stream=objects(doc)
            self.assertLess(stream.index('Original paragraph before'),stream.index('IMAGE'))
            self.assertLess(stream.index('IMAGE'),stream.index('Original paragraph after'))

    def test_no_inference_without_the_actual_bar_and_two_sides(self):
        for change in ('no-equals','no-bar','off-centre','colour','second-bar','number','image'):
            with self.subTest(change=change):
                data,meta=convert(make_fraction(change))
                self.assertFalse(meta[0].get('joined_fraction_regions'))
                doc=Document(BytesIO(data))
                self.assertEqual(objects(doc)[0],'Original paragraph before')
                self.assertEqual(objects(doc)[-1],'Original paragraph after')
