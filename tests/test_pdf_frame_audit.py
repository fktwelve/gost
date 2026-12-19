"""A second ink-and-word diagnostic cannot clear a raw table mismatch."""
from io import BytesIO
import unittest
from docx import Document
from scripts.pdf_import import convert
from scripts.pdf_audit_next import independent_pdf_audit
from tests.test_pdf_touching_panels import fixture


def audit(source,data):
    return independent_pdf_audit(source,data)['pages'][0]


class FrameAudit(unittest.TestCase):
    def test_two_visible_lattices_still_require_review(self):
        src=fixture();data,_=convert(src)
        row=audit(src,data)
        self.assertTrue(row['review_required'])
        self.assertTrue(row['table_mismatch'])
        e=row['rendered_frame_evidence']
        self.assertEqual(e['status'],'TWO_RENDERED_GRIDS_MATCH')
        self.assertFalse(e['external_order_verified'])
        self.assertEqual(e['frames'],[
            dict(rows=2,columns=5,cells=10,empty=0,digits=18),
            dict(rows=2,columns=3,cells=6,empty=2,digits=10)])

    def test_changed_blank_sign_repetition_or_order_cannot_match(self):
        src=fixture();data,_=convert(src)
        for change in ('fill','sign','repeat','swap','reverse','merged','between','zero'):
            with self.subTest(change=change):
                doc=Document(BytesIO(data));a,b=doc.tables
                if change=='fill':b.cell(0,1).text='0'
                elif change=='sign':b.cell(1,0).text='+0.123'
                elif change=='repeat':a.cell(1,4).text=''
                elif change=='zero':a.cell(1,0).text='4217'
                elif change=='swap':
                    a.cell(1,0).text='0';a.cell(1,2).text='004217'
                elif change=='reverse':a._tbl.addprevious(b._tbl)
                elif change=='merged':b.cell(0,1).merge(b.cell(1,1))
                elif change=='between':a._tbl.addnext(doc.add_paragraph('New label')._p)
                out=BytesIO();doc.save(out)
                row=audit(src,out.getvalue())
                self.assertTrue(row['review_required'])
                self.assertNotIn('rendered_frame_evidence',row)

    def test_wrong_grid_side_note_or_mark_cannot_be_explained(self):
        data,_=convert(fixture())
        for change in ('unclipped','common-frame','merged','flush-left','side-note','mark'):
            with self.subTest(change=change):
                row=audit(fixture(change),data)
                self.assertTrue(row['review_required'])
                self.assertNotIn('rendered_frame_evidence',row)
