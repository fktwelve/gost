"""Public vector grids with distinct clipping scopes vs a merged frame."""
from io import BytesIO
import unittest
import fitz
from docx import Document
from docx.oxml.ns import qn
from scripts.pdf_import import convert

TOP=[['Key','Reading','Flow','Other','End'],['004217','-1.234','0','0','004217']]
BOTTOM=[['Next','','Total'],['-0.123','','004217']]


def fixture(mode='pair'):
    with fitz.open() as pdf:
        p=pdf.new_page()
        def panel(xx,y,values):
            x0,x1=xx[0],xx[-1];lower=y>100
            start=len(p.get_contents())
            for x in xx:
                if lower and mode=='merged' and x==xx[1]:
                    p.draw_rect((x,y+20,x+1,y+41),color=None,fill=(0,0,0))
                else:p.draw_rect((x,y,x+1,y+41),color=None,fill=(0,0,0))
            for yy in (y,y+20,y+40):
                p.draw_rect((x0,yy,x1+1,yy+1),color=None,fill=(0,0,0))
            if lower and mode=='mark':p.draw_rect((x0+20,y+16,x0+35,y+17),color=None,fill=(0,0,0))
            for i,row in enumerate(values):
                for j,v in enumerate(row):
                    if v:p.insert_text((xx[j]+5,y+14+20*i),v,fontsize=9)
            if mode not in ('unclipped','common-frame'):
                first,*_,last=p.get_contents()[start:]
                clip=f'q {x0} {p.rect.height-y-41} {x1+1-x0} 41 re W n\n'.encode()
                pdf.update_stream(first,clip+pdf.xref_stream(first))
                pdf.update_stream(last,pdf.xref_stream(last)+b'\nQ')
        p.insert_text((60,65),'Before panels')
        start=len(p.get_contents())
        panel([60,146,232,318,404,490],100,TOP)
        lower=[111,203,285,381]
        if mode=='aligned':lower=[146,232,318,404]
        if mode=='flush-left':lower=[60,203,285,381]
        panel(lower,141,BOTTOM)
        if mode=='common-frame':
            # Real outer side cells continue down across two rows.
            for x in (60,490):
                p.draw_rect((x,141,x+1,182),color=None,fill=(0,0,0))
            p.draw_rect((60,181,491,182),color=None,fill=(0,0,0))
            first,*_,last=p.get_contents()[start:]
            clip=f'q 60 {p.rect.height-182} 431 82 re W n\n'.encode()
            pdf.update_stream(first,clip+pdf.xref_stream(first))
            pdf.update_stream(last,pdf.xref_stream(last)+b'\nQ')
        if mode=='side-note':p.insert_text((69,157),'note',fontsize=8)
        p.insert_text((60,210),'After panels')
        return pdf.tobytes()


def matrix(t):
    return [[c.text.strip() for c in r.cells]for r in t.rows]


class TouchingPanels(unittest.TestCase):
    def test_two_frames_keep_repeats_empty_column_and_values_after_two_passes(self):
        from engine_py.fkgost.autonomous import format_docx
        from tests.test_styles import PROFILE
        data,meta=convert(fixture())
        self.assertEqual(meta[0].get('independent_grid_frames'),2)
        self.assertTrue(meta[0]['review_required'])
        for step in range(3):
            doc=Document(BytesIO(data))
            self.assertEqual([matrix(t)for t in doc.tables],[TOP,BOTTOM])
            self.assertFalse(doc.inline_shapes)
            self.assertNotEqual(doc.tables[0]._tbl.getnext().tag,qn('w:tbl'))
            for v in ('Before panels','After panels'):
                self.assertEqual(sum(p.text==v for p in doc.paragraphs),1)
            if step<2:data=format_docx(data,PROFILE)['bytes']

    def test_no_guessing_from_empty_cells_or_width(self):
        for mode in ('unclipped','common-frame','merged','aligned','flush-left','side-note','mark'):
            with self.subTest(mode=mode):
                data,meta=convert(fixture(mode))
                self.assertFalse(meta[0].get('independent_grid_frames'))
                doc=Document(BytesIO(data))
                if mode=='common-frame':
                    self.assertEqual(len(doc.tables),1)
                    self.assertTrue(doc.tables[0]._tbl.xpath('.//w:vMerge'))
                if mode=='merged':
                    self.assertTrue(any(t._tbl.xpath('.//w:gridSpan') for t in doc.tables))
