"""No external images or fonts."""
import unittest
from io import BytesIO
import fitz
from docx import Document
from docx.shared import Mm
from scripts.pdf_import import add_visual

class NativePictureGutters(unittest.TestCase):
    def test_exact_width_and_no_extra_writer_gutter_after_two_passes(self):
        from engine_py.fkgost.autonomous import format_docx
        from tests.test_styles import PROFILE
        with fitz.open() as pdf:
            page=pdf.new_page()
            page.draw_rect((25,90,570,170))
            doc=Document()
            doc.add_paragraph('Standalone picture')
            add_visual(doc,page,{'kind':'visual','box':[20,80,575,180]},[])
            buf=BytesIO();doc.save(buf);raw=buf.getvalue()
        original=None
        for step in range(3):
            doc=Document(BytesIO(raw))
            self.assertEqual(len(doc.inline_shapes),1)
            shape=doc.inline_shapes[0]
            self.assertEqual([shape._inline.get(k) for k in ('distL','distR')],['0','0'])
            self.assertAlmostEqual(shape.width/Mm(1),170,delta=.1)
            data=doc.part.related_parts[shape._inline.graphic.graphicData.pic.blipFill.blip.embed].blob
            if original is not None:self.assertEqual(original,data)
            original=data
            if step<2:raw=format_docx(raw,PROFILE)['bytes']
