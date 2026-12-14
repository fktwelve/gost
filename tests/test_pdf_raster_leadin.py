"""Loss of an editable introduction next to a table stored as an image."""
from io import BytesIO
import json
import unittest
import fitz
from docx import Document
from scripts.pdf_import import convert
from scripts.pdf_audit_next import independent_pdf_audit

A='The measurements from our earlier comparison'
B='are reported under 0012 and 0,0304:'


def sample(mode='normal'):
    with fitz.open() as pdf, fitz.open() as plot:
        page=pdf.new_page()
        page.insert_text((58,72), A+'.' if mode=='sentence' else A)
        s='Legend for panel ABC' if mode=='legend' else B
        page.insert_text((100 if mode=='indent' else 58,92),s)
        if mode=='parallel':page.insert_text((335,92),'Parallel 3,141')
        p=plot.new_page(width=280,height=140)
        p.draw_rect(p.rect,color=(0,0,0),fill=(.92,.93,.91))
        p.insert_text((10,26),'CONTROL 004')
        top=96 if mode=='border' else 99
        page.insert_image(fitz.Rect(55,top,335,top+140),pixmap=p.get_pixmap())
        page.insert_text((55,267),'After the picture.')
        # A separate pair of parallel pictures triggers regional recovery.
        for x in (100,320):
            page.insert_image(fitz.Rect(x,310,x+145,382.5),pixmap=p.get_pixmap())
        return pdf.tobytes()


def unpack(data):
    doc=Document(BytesIO(data));shape=doc.inline_shapes[0]
    meta=json.loads(shape._inline.docPr.get('descr'))
    pic=doc.part.related_parts[shape._inline.graphic.graphicData.pic.blipFill.blip.embed].blob
    return doc,fitz.Rect(meta['bbox']),pic


class RasterLeadIn(unittest.TestCase):
    def test_remove_only_the_false_picture_extension(self):
        source=sample()
        data,rows=convert(source)
        doc,clip,pic=unpack(data)
        self.assertEqual([p.text for p in doc.paragraphs[:4]],[A,B,'','After the picture.'])
        self.assertTrue(doc.paragraphs[2]._p.xpath('.//w:drawing'))
        self.assertTrue(rows[0]['review_required'])
        self.assertTrue(rows[0]['regional_recovery'])
        self.assertEqual(rows[0]['separated_raster_prose_lines'],1)
        with fitz.open(stream=source,filetype='pdf') as pdf:
            page=pdf[0]
            box=fitz.Rect(page.get_image_info()[0]['bbox'])
            self.assertTrue(clip.contains(box))
            self.assertGreater(clip.y0,max(w[3] for w in page.get_text('words') if w[1]<99))
            expected=page.get_pixmap(matrix=fitz.Matrix(3,3),clip=clip,alpha=False)
            self.assertEqual(pic,expected.tobytes('png'))
        row=independent_pdf_audit(source,data)['pages'][0]
        self.assertTrue(row['token_sequence_match'])
        self.assertTrue(row['review_required'])

    def test_do_not_guess_a_legend_ambiguous_line_or_near_contact(self):
        for mode in ('sentence','indent','legend','border','parallel'):
            with self.subTest(mode=mode):
                source=sample(mode)
                data,rows=convert(source)
                doc,clip,pic=unpack(data)
                self.assertFalse(rows[0].get('separated_raster_prose_lines'))
                self.assertLess(clip.y0,82)
                with fitz.open(stream=source,filetype='pdf') as pdf:
                    ref=pdf[0].get_pixmap(matrix=fitz.Matrix(3,3),clip=clip,alpha=False)
                    self.assertEqual(pic,ref.tobytes('png'))
