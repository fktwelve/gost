import io
import unittest

from engine_py.fkgost.autonomous import format_docx
from engine_py.fkgost.fields import has_field
from engine_py.fkgost.opc import Package,W
from engine_py.fkgost.references import map_references
from tests.test_styles import PROFILE

class CaptionBlankReferences(unittest.TestCase):
    def source(self, forced=False):
        from docx import Document
        from docx.shared import Cm
        from PIL import Image
        im=io.BytesIO();Image.new('RGB',(100,80),'gray').save(im,format='PNG');im.seek(0)
        d=Document()
        d.add_picture(im,width=Cm(8))
        if forced:d.add_page_break()
        else:
            d.add_paragraph()
            d.add_paragraph()
        d.add_paragraph('Рисунок 1 – Контрольная схема')
        d.add_paragraph('Как показано на рисунке 1, опыт завершён.')
        buf=io.BytesIO();d.save(buf);return buf.getvalue()
    def test_multiple_safe_blanks_do_not_defer_links_to_repeat(self):
        a=format_docx(self.source(),PROFILE)['bytes']
        b=format_docx(a,PROFILE)['bytes']
        def fields(raw):
            d=Package(raw).document.getElementsByTagNameNS(W,'p')
            return tuple(sum(has_field(n,k) for n in d) for k in ('SEQ','REF'))
        self.assertEqual(fields(a),(1,1))
        self.assertEqual(fields(b),(1,1))
    def test_explicit_break_is_not_adjacency_evidence(self):
        t,_,blocked=map_references(Package(self.source(forced=True)))
        self.assertFalse(any(x.kind=='figure' for x in t))
        self.assertIn('figure',blocked)
