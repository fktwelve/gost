"""Public controls for duplicated graphic crops on an ambiguous equation band."""
from io import BytesIO
import json
import unittest
import fitz
from docx import Document
from scripts.pdf_import import convert


def sample(font=19, left=125):
    with fitz.open() as pdf:
        page=pdf.new_page()
        page.insert_text((50,85),'Before 004217')
        page.insert_text((50,150),'#!%#',fontsize=font)
        page.insert_text((255,150),'After term',fontsize=font)
        page.insert_text((450,450),'Stamp',rotate=90)
        box=fitz.Rect(left,132,left+100,154)
        page.draw_rect(box);page.draw_line(box.tl,box.br)
        page.insert_text((box.x0+10,box.y0+15),'12345')
        return pdf.tobytes()


class PdfVisualOverlap(unittest.TestCase):
    def test_graphic_inside_band_is_emitted_once_with_no_clipping(self):
        for font in (19,15):
            with self.subTest(font=font):
                source=sample(font)
                data,report=convert(source)
                doc=Document(BytesIO(data))
                self.assertEqual(len(doc.inline_shapes),2) # the band and a separate stamp
                self.assertEqual(report[0]['visual_reasons'],['math_line_region','rotated_text_region'])
                self.assertTrue(report[0]['review_required'])
                self.assertEqual(doc.paragraphs[0].text,'Before 004217')
                saved=doc.inline_shapes[0]._inline
                clip=fitz.Rect(json.loads(saved.docPr.get('descr'))['bbox'])
                self.assertTrue(clip.contains(fitz.Rect(123,130,227,156)))
                with fitz.open(stream=source,filetype='pdf') as pdf:
                    words=pdf[0].get_text('words')
                    for w in words:
                        if w[4] in ('#!%#','After','term','12345'):
                            self.assertTrue(clip.contains(fitz.Rect(w[:4])))
                    ref=pdf[0].get_pixmap(matrix=fitz.Matrix(3,3),clip=clip,alpha=False)
                blob=doc.part.related_parts[saved.graphic.graphicData.pic.blipFill.blip.embed].blob
                stored=fitz.Pixmap(blob)
                self.assertEqual((stored.width,stored.height,stored.samples),(ref.width,ref.height,ref.samples))

    def test_disjoint_or_insufficient_overlap_is_not_a_duplicate(self):
        for font,x in ((19,375),(11,125)):
            with self.subTest(font=font,x=x):
                data,rows=convert(sample(font,x))
                self.assertEqual(len(Document(BytesIO(data)).inline_shapes),3)
                self.assertCountEqual(rows[0]['visual_reasons'],
                                      ['regional_graphic','math_line_region','rotated_text_region'])

    def test_intervening_cell_or_ink_outside_both_crops_prevents_union(self):
        from scripts.pdf_regions import _combine_formula_crops
        with fitz.open() as pdf:
            page=pdf.new_page()
            def pair():
                return [{'kind':'visual','reason':'regional_graphic','box':[100,100,170,126]},
                        {'kind':'visual','reason':'math_line_region','box':[60,102,250,124]}]
            table={'kind':'table','box':[60,80,95,101]}
            self.assertEqual(len(_combine_formula_crops(page,pair()+[table])),3)
            self.assertEqual(len(_combine_formula_crops(page,pair())),1)
            page.draw_line((65,101),(95,101),width=.5)
            self.assertEqual(len(_combine_formula_crops(page,pair())),2)
