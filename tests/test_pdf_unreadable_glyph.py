"""One unreadable exponent glyph must not become a different formula."""
from io import BytesIO
import json
import unittest
import fitz
from docx import Document
from scripts.pdf_import import convert

def fixture(mode):
    with fitz.open() as pdf:
        p=pdf.new_page()
        p.insert_font(fontname='fixture',fontbuffer=fitz.Font('tiro').buffer)
        p.insert_text((55,76),'Before the exponent example.',fontname='fixture')
        p.insert_text((55,108),'The reading scales with D\u03785.',fontname='fixture')
        p.insert_text((55,140),'After it: reference 005,03.',fontname='fixture')
        if mode=='overlap':
            p.insert_text((250,108),'A separate item')
        return pdf.tobytes()

class UnreadableGlyph(unittest.TestCase):
    def test_isolated_unreadable_line_is_not_rewritten_as_a_different_exponent(self):
        src=fixture('isolated')
        data,pages=convert(src)
        doc=Document(BytesIO(data))
        self.assertEqual(pages[0]['unreadable_source_lines'],1)
        self.assertTrue(pages[0]['review_required'])
        self.assertEqual(pages[0]['visual_reasons'],['unreadable_source_glyph'])
        self.assertEqual([p.text for p in doc.paragraphs],['Before the exponent example.','','After it: reference 005,03.'])
        shape=doc.inline_shapes[0]
        meta=json.loads(shape._inline.docPr.get('descr'))
        png=doc.part.related_parts[shape._inline.graphic.graphicData.pic.blipFill.blip.embed].blob
        with fitz.open(stream=src,filetype='pdf') as pdf:
            self.assertIn('\x00',pdf[0].get_text())
            self.assertEqual(png,pdf[0].get_pixmap(matrix=fitz.Matrix(3,3),clip=meta['bbox'],alpha=False).tobytes('png'))

    def test_ambiguous_neighbour_blocks_semantic_recovery(self):
        src=fixture('overlap')
        data,pages=convert(src)
        row=pages[0]
        self.assertTrue(row['review_required'])
        self.assertEqual(row['unreadable_source_lines'],1)
        self.assertEqual(row['kind'],'raster')
        self.assertNotIn('scales with D5',str([p.text for p in Document(BytesIO(data)).paragraphs]))
