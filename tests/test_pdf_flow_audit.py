"""Pixels and position matter even if all editable words survive."""
import io
import unittest
from copy import deepcopy
import fitz
from docx import Document
from docx.oxml.ns import qn
from scripts.pdf_import import convert
from scripts.pdf_audit_next import independent_pdf_audit


def fixture(*, alongside=False, stamp=True):
    with fitz.open() as pdf, fitz.open() as image:
        pic=image.new_page(width=55,height=37)
        pic.draw_rect(pic.rect,fill=(.32,.42,.66))
        pic.insert_text((7,13),'PX',fontsize=8)
        p=pdf.new_page()
        # Draw order intentionally unlike physical order.
        p.insert_text((65,230),'After the picture')
        p.insert_image(fitz.Rect(65,105,215,205),pixmap=pic.get_pixmap())
        p.insert_text((65,70),'Before the picture')
        if alongside:p.insert_text((285,155),'Potential parallel sequence')
        if stamp:
            pt=fitz.Point(380,310)
            p.insert_text(pt,'STAMP',morph=(pt,fitz.Matrix(-8)))
        return pdf.tobytes()


def unpack(out):
    return Document(io.BytesIO(out))


def status(pdf, doc, scope=None):
    if not isinstance(doc,bytes):
        buf=io.BytesIO()
        doc.save(buf);doc=buf.getvalue()
    page=independent_pdf_audit(pdf,doc,ranges=scope)['pages'][0]
    return page.get('isolated_picture_flow',{}),page['review_required']


class PdfFlowAudit(unittest.TestCase):
    def test_isolated_picture_and_stamp_proved_without_accepting_layout(self):
        pdf=fixture()
        out,_=convert(pdf)
        evidence,review=status(pdf,out)
        self.assertEqual(evidence,{'status':'MATCH','editable_lines':2,'source_images':1,
            'angled_editable_lines':0,'pixel_checked_stamps':1,'layout_verified':False})
        self.assertTrue(review)

    def test_picture_swap_detected_despite_identical_text_and_images(self):
        pdf=fixture()
        out,_=convert(pdf)
        doc=unpack(out)
        pics=[p._p for p in doc.paragraphs if p._p.findall('.//'+qn('w:drawing'))]
        self.assertEqual(len(pics),2)
        pics[0].addprevious(pics[1])
        evidence,review=status(pdf,doc)
        self.assertEqual(evidence['status'],'MISMATCH')
        self.assertTrue(review)

    def test_duplicate_picture_cannot_inherit_a_valid_proof(self):
        pdf=fixture()
        out,_=convert(pdf);doc=unpack(out)
        image=next(p._p for p in doc.paragraphs if p._p.findall('.//'+qn('w:drawing')))
        image.addnext(deepcopy(image))
        self.assertEqual(status(pdf,doc)[0]['status'],'UNRESOLVED')

    def test_replacing_pixels_with_another_valid_picture_does_not_match(self):
        pdf=fixture()
        out,_=convert(pdf);doc=unpack(out)
        a,b=[el for p in doc.paragraphs for el in p._p.findall('.//'+qn('a:blip'))]
        a.set(qn('r:embed'),b.get(qn('r:embed')))
        self.assertEqual(status(pdf,doc)[0]['status'],'UNRESOLVED')

    def test_parallel_band_is_not_inferred_to_be_single_column(self):
        pdf=fixture(alongside=True)
        out,_=convert(pdf)
        self.assertEqual(status(pdf,out)[0]['status'],'UNRESOLVED')

    def test_drop_visible_text_does_not_match(self):
        pdf=fixture(stamp=False)
        out,_=convert(pdf);doc=unpack(out)
        p=next(p._p for p in doc.paragraphs if p.text.startswith('Before'))
        p.getparent().remove(p)
        self.assertEqual(status(pdf,doc)[0]['status'],'MISMATCH')

    def test_invalid_page_scope_cannot_receive_positive_proof(self):
        pdf=fixture()
        out,_=convert(pdf)
        evidence,review=status(pdf,out,scope=[[0,1]])
        self.assertFalse(evidence);self.assertTrue(review)
