"""Public controls for page-local, labelled table order (not a layout PASS)."""
from io import BytesIO
import unittest
import fitz
from docx import Document
from docx.oxml.ns import qn
from scripts.pdf_import import convert
from scripts.pdf_audit_next import independent_pdf_audit


def sample(copies=1, split=False, repeat_external=False, shared_pages=False):
    with fitz.open() as pdf:
        for i in range(2 if shared_pages else 1):
            p=pdf.new_page()
            p.insert_text((60,65),'Context 004217')
            for n in range(copies):
                y=100+140*n
                for x in (60,200,340,480):p.draw_line((x,y),(x,y+90))
                for dy in (0,45,90):p.draw_line((60,y+dy),(480,y+dy))
                p.insert_text((70,y+27),'Code')
                if split:
                    p.insert_text((210,y+14),'Gross')
                    p.insert_text((210,y+33),'rate')
                else:p.insert_text((210,y+27),'Rate')
                p.insert_text((70,y+70),'004217')
                p.insert_text((210,y+70),'-004217')
                p.insert_text((350,y+70),'004217')
            p.insert_text((60,160+140*copies),'Code Rate 004217 -004217 004217' if repeat_external else 'End of data')
        return pdf.tobytes()


def imported(src):
    data,native=convert(src)
    return Document(BytesIO(data)),[row['output_body_range'] for row in native]


def audit(src,doc,ranges):
    buf=BytesIO();doc.save(buf)
    return independent_pdf_audit(src,buf.getvalue(),ranges=ranges)['pages']


class PdfTableProjection(unittest.TestCase):
    def test_exact_grid_with_empty_cell_is_not_a_full_acceptance(self):
        src=sample()
        doc,r=imported(src)
        page=audit(src,doc,r)[0]
        self.assertEqual(page['table_projection']['cell_map'],'MATCH')
        self.assertEqual(page['table_projection']['cell_count'],6)
        self.assertEqual(page['table_projection']['external_flow'],'MATCH')
        self.assertFalse(page['review_required'])

    def test_raw_order_diagnostics_are_retained_even_if_explained(self):
        src=sample(split=True)
        doc,r=imported(src)
        page=audit(src,doc,r)[0]
        self.assertTrue(page['out_of_order_or_repeated'])
        self.assertFalse(page['token_sequence_match'])
        self.assertTrue(page['review_required'])
        self.assertTrue(page['table_projection']['raw_order_explained'])

    def test_move_table_across_identical_prose_keeps_token_stream_but_is_wrong(self):
        src=sample(repeat_external=True)
        doc,r=imported(src)
        node=doc.tables[0]._tbl
        doc.paragraphs[-1]._p.addnext(node)
        page=audit(src,doc,r)[0]
        self.assertTrue(page['token_sequence_match'])
        self.assertFalse(page['table_mismatch'])
        self.assertTrue(page['review_required'])
        self.assertEqual(page['table_projection']['external_flow'],'CONFLICT')

    def test_indistinguishable_neighbours_are_ambiguous_even_after_swap(self):
        src=sample(copies=2)
        doc,r=imported(src)
        a,b=[t._tbl for t in doc.tables]
        gap=a.getnext()
        for swapped in (False,True):
            if swapped:
                gap.addprevious(b);gap.addnext(a)
            page=audit(src,doc,r)[0]
            self.assertTrue(page['review_required'])
            self.assertEqual(page['table_projection']['identity'],'NONUNIQUE')
            self.assertFalse(page['table_projection']['raw_order_explained'])

    def test_repeated_table_on_another_page_is_not_a_unique_anchor(self):
        src=sample(shared_pages=True)
        doc,r=imported(src)
        pages=audit(src,doc,r)
        self.assertEqual(len(pages),2)
        self.assertTrue(all(p['review_required'] for p in pages))
        self.assertEqual([p['table_projection']['identity'] for p in pages],['NONUNIQUE']*2)

    def test_mutations_remain_review(self):
        src=sample()
        for action in ('lose_repeat','sign','leading_zero','swap','empty','grid','duplicate','bad_range'):
            with self.subTest(action=action):
                doc,r=imported(src)
                t=doc.tables[0]
                if action=='lose_repeat':t.cell(1,2).text=''
                if action=='sign':t.cell(1,1).text='+004217'
                if action=='leading_zero':t.cell(1,1).text='-4217'
                if action=='swap':t.cell(1,0).text,t.cell(1,1).text=t.cell(1,1).text,t.cell(1,0).text
                if action=='empty':t.cell(0,2).text='004217'
                if action=='grid':t._tbl.tblGrid.remove(t._tbl.tblGrid[-1])
                if action=='duplicate':t.cell(1,2).text='004217 004217'
                if action=='bad_range':r[0][1]-=1
                page=audit(src,doc,r)[0]
                self.assertTrue(page['review_required'])
                self.assertFalse(page.get('table_projection',{}).get('raw_order_explained'))

    def test_damaged_copy_does_not_make_another_source_page_unique(self):
        src=sample(shared_pages=True)
        doc,r=imported(src)
        doc.tables[1].cell(0,0).text='Changed'
        p,q=audit(src,doc,r)
        self.assertTrue(q['table_mismatch'])
        self.assertTrue(p['review_required'])
        self.assertEqual(p['table_projection']['identity'],'NONUNIQUE')
        self.assertEqual(p['table_projection']['external_flow'],'UNRESOLVED')

    def test_repeated_line_or_deleted_break_is_not_a_match(self):
        src=sample(split=True)
        for text in ('Gross rate','Gross\nrate\n','Gross\nrate\nrate'):
            with self.subTest(replacement=text):
                doc,r=imported(src)
                doc.tables[0].cell(0,1).text=text
                page=audit(src,doc,r)[0]
                self.assertTrue(page['review_required'])
                self.assertFalse(page['table_projection']['raw_order_explained'])
