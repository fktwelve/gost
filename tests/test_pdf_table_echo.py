"""Full native import: a painted grid must not reappear as a screenshot."""
import json
from io import BytesIO
import unittest
import fitz
from docx import Document
from scripts.pdf_import import convert


def painted_rows(n,mark='plain',offsets=(0,2,4,6)):
    with fitz.open() as pdf:
        p=pdf.new_page()
        for i,dx in enumerate(offsets):
            y=84+i*121;left=125+dx
            for x in (left,left+90,left+180):
                p.draw_rect((x,y,x+1,y+17*n),color=None,fill=(0,0,0))
            for j in range(n+1):
                p.draw_rect((left,y+17*j,left+181,y+17*j+1),color=None,fill=(0,0,0))
            for j in range(n):
                for k,v in enumerate(('004217','-0.1234')):
                    p.insert_text((left+10+k*90,y+12+j*17),v,fontsize=9)
            if i:continue
            if mark=='annotation':
                a=p.add_rect_annot((199,y+5,205,y+10));a.update()
            if mark=='painted-twice':p.insert_text((left+10,y+12),'004217',fontsize=9)
            if mark=='colour':p.draw_rect((200,y+5,205,y+10),color=None,fill=(1,0,0))
            if mark=='line':p.draw_line((199,y+5),(207,y+10),color=(0,0,0))
            if mark=='thin':p.draw_rect((199,y+5,206,y+6),color=None,fill=(0,0,0))
            if mark=='image':
                p.insert_image(fitz.Rect(192,y+4,205,y+13),stream=b'P6\n2 1\n255\n'+bytes([0,125,35,255,42,12]))
        # Force the regional path, and require a truly separate graphic to survive.
        p.insert_text((410,670),'Stamp',rotate=90)
        return pdf.tobytes()


def imported(raw):
    data,report=convert(raw)
    doc=Document(BytesIO(data));boxes=[]
    for shape in doc.inline_shapes:
        boxes.append(fitz.Rect(json.loads(shape._inline.docPr.get('descr'))['bbox']))
    return doc,report[0],boxes


class TableEcho(unittest.TestCase):
    def test_equal_but_independent_painted_grids_keep_each_editable_copy(self):
        for n in (1,2):
            with self.subTest(rows=n):
                doc,row,boxes=imported(painted_rows(n))
                self.assertEqual(len(doc.tables),4)
                for table in doc.tables:
                    self.assertEqual([[c.text for c in r.cells]for r in table.rows],[['004217','-0.1234']]*n)
                self.assertEqual(len(boxes),1)
                self.assertEqual(row['visual_reasons'],['rotated_text_region'])
                self.assertTrue(row['review_required'])
                self.assertEqual(row['redundant_grid_crops'],2)

    def test_unexplained_ink_or_image_must_not_be_dropped(self):
        for mark in ('colour','line','thin','image','annotation','painted-twice'):
            with self.subTest(mark=mark):
                doc,row,boxes=imported(painted_rows(2,mark))
                self.assertEqual(len(doc.tables),4)
                self.assertTrue(any(b.contains(fitz.Point(202,92)) for b in boxes))
                self.assertTrue(row['review_required'])
                self.assertEqual(row['redundant_grid_crops'],1)
                self.assertTrue(row['uncertain_table_overlay'])

    def test_mismatch_and_merge_cannot_certify_a_grid(self):
        from scripts.pdf_regions import _grid_only
        with fitz.open(stream=painted_rows(2),filetype='pdf') as pdf:
            page=pdf[0];clip=fitz.Rect(123,82,308,121)
            rows=[['004217','-0.1234']]*2
            self.assertTrue(_grid_only(page,clip,{'rows':rows}))
            for changes in ({'rows':rows[:1]}, {'rows':[rows[0],['004217','0.1234']]},
                            {'rows':[rows[0],['','-0.1234']]}, {'merges':[[0,0,1,0]]},
                            {'uncertain_cell_direction':True}, {'directions':[(0,1,'btLr',24)]}):
                self.assertFalse(_grid_only(page,clip,{'rows':rows,**changes}))

    def test_grid_without_editable_equivalent_remains_a_visual(self):
        doc,row,boxes=imported(painted_rows(2,offsets=(0,2.4,4.8,7.2)))
        self.assertTrue(any(b.contains(fitz.Point(202,92)) for b in boxes))
        self.assertTrue(any(b.contains(fitz.Point(202,455)) for b in boxes))
        self.assertFalse(row.get('redundant_grid_crops'))
        self.assertTrue(row['review_required'])
