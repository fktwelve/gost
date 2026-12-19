"""Private-data-free controls for native captions below clipped raster images."""
from io import BytesIO
import json
import unittest

import fitz
from docx import Document
from scripts.pdf_import import convert
from scripts.pdf_audit_next import independent_pdf_audit


HEAD = 'Рисунок 1 – Изменение контрольной величины'
TAIL = 'при давлении 0,00127 МПа'


def fixture(mode='clip', two=False):
    """The concealed bottom of the image contains ink, not padding.

    Author the captions *before* the pictures, so raw paint order cannot
    substitute for the visible bounds. Use only a bundled PyMuPDF font.
    """
    with fitz.open() as pdf, fitz.open() as art:
        page=pdf.new_page()
        page.insert_font(fontname='F0',fontbuffer=fitz.Font('helv').buffer)
        page.insert_text((60,65),'Before 004217')
        for index in range(1+int(two)):
            off=320*index
            heading=HEAD.replace('1',str(1+index)) if mode!='unlabelled' else 'Ordinary note.'
            tail='Рисунок 2 – Другая подпись' if mode=='ambiguous' else TAIL
            page.insert_text((170,260+off),heading,fontname='F0',fontsize=11)
            page.insert_text((170,279+off),tail,fontname='F0',fontsize=11)
        page.insert_text((60,320+320*int(two)),'After 733')
        for index in reversed(range(1+int(two))):
            off=320*index
            p=art.new_page(width=400,height=200)
            p.draw_rect(p.rect,fill=(.32+.25*index,.43,.69))
            p.insert_text((40,72),'Plot '+str(index+1),fontsize=32)
            p.insert_text((40,192),'HIDDEN IN SOURCE',fontsize=18)
            page.insert_image(fitz.Rect(90,100+off,490,300+off),pixmap=p.get_pixmap())
            stream=page.get_contents()[-1]
            data=pdf.xref_stream(stream)
            stop=267 if mode=='overlap' else 230
            clip=f'90 {int(page.rect.height)-stop-off} 400 {stop-100} re W n\n'.encode()
            if mode=='decoy':
                # A rectangle exists but does not apply to the image.
                data=b'q '+clip+b'Q\n'+data
            else:
                data=b'q '+clip+data+b'\nQ'
            pdf.update_stream(stream,data)
        return pdf.tobytes()


def drawing(doc,shape):
    meta=json.loads(shape._inline.docPr.get('descr'))
    rel=shape._inline.graphic.graphicData.pic.blipFill.blip.embed
    return fitz.Rect(meta['bbox']),doc.part.related_parts[rel].blob


class ClippedCaptions(unittest.TestCase):
    def test_exact_native_caption_and_image_no_raster_echo(self):
        for count in (1,2):
            with self.subTest(count=count):
                source=fixture(two=count==2)
                data,report=convert(source)
                doc=Document(BytesIO(data))
                expected=['Before 004217']
                with fitz.open(stream=source,filetype='pdf') as pdf:
                    page=pdf[0]
                    self.assertEqual(len(doc.inline_shapes),count)
                    for i,shape in enumerate(doc.inline_shapes):
                        off=i*320
                        expected.extend(['',HEAD.replace('1',str(i+1))+' '+TAIL])
                        area,payload=drawing(doc,shape)
                        self.assertTrue(area.contains(fitz.Rect(90,100+off,490,230+off)))
                        self.assertLess(area.y1,245+off)
                        ref=page.get_pixmap(matrix=fitz.Matrix(3,3),clip=area,alpha=False)
                        self.assertEqual(payload,ref.tobytes('png'))
                self.assertEqual([p.text for p in doc.paragraphs],expected+['After 733'])
                self.assertEqual(report[0]['clipped_caption_images'],count)
                self.assertTrue(report[0]['review_required'])
                audit=independent_pdf_audit(source,data)['pages'][0]
                self.assertTrue(audit['token_sequence_match'])
                self.assertTrue(audit['review_required'])

    def test_unrelated_clip_or_ambiguous_assignment_cannot_cut_an_image(self):
        for mode in ('decoy','overlap','ambiguous','unlabelled'):
            with self.subTest(mode=mode):
                source=fixture(mode)
                data,report=convert(source)
                doc=Document(BytesIO(data))
                self.assertEqual(len(doc.inline_shapes),1)
                area,payload=drawing(doc,doc.inline_shapes[0])
                self.assertTrue(area.contains(fitz.Rect(90,100,490,300)))
                self.assertFalse(report[0].get('clipped_caption_images'))
                self.assertTrue(report[0]['review_required'])
                with fitz.open(stream=source,filetype='pdf') as pdf:
                    ref=pdf[0].get_pixmap(matrix=fitz.Matrix(3,3),clip=area,alpha=False)
                    self.assertEqual(payload,ref.tobytes('png'))

    def test_lost_caption_digits_still_flagged_by_external_comparison(self):
        source=fixture()
        data,_=convert(source)
        doc=Document(BytesIO(data))
        cap=[p for p in doc.paragraphs if p.text.startswith('Рисунок')]
        self.assertEqual(len(cap),1)
        cap[0].text=cap[0].text.replace('0,00127','0,00128')
        stream=BytesIO();doc.save(stream)
        row=independent_pdf_audit(source,stream.getvalue())['pages'][0]
        self.assertGreater(row['missing_token_count'],0)
        self.assertGreater(row['extra_token_count'],0)
        self.assertFalse(row['token_sequence_match'])
        self.assertTrue(row['review_required'])
