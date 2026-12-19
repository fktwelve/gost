"""Cross-page PDF regressions. All data are synthetic; no stored private inputs."""
import io
import unittest
import fitz
from docx import Document
from scripts.pdf_import import convert
from scripts.pdf_audit_next import independent_pdf_audit


def docx(doc):
    output = io.BytesIO()
    doc.save(output)
    return output.getvalue()


def pages(*rows):
    with fitz.open() as pdf:
        for strings in rows:
            page = pdf.new_page()
            for i, t in enumerate(strings):
                page.insert_text((60,65+i*30), t)
        return pdf.tobytes()


def table_pdf():
    with fitz.open() as pdf:
        pdf.new_page().insert_text((60,65), "Start of report")
        for n in (1,2):
            page = pdf.new_page()
            for x in (60, 220, 380):
                page.draw_line((x,150), (x,240))
            for y in (150,180,210,240):
                page.draw_line((60,y), (380,y))
            for row, vals in enumerate([('Index','Value'),(str(2*n-1),'12.34567'),(str(2*n),'009876')]):
                for col, value in enumerate(vals):
                    page.insert_text((68+160*col,170+30*row), value, fontsize=10)
        return pdf.tobytes()


class PdfPageScope(unittest.TestCase):
    def test_numeric_continuity_does_not_authorize_losing_a_table_header(self):
        raw=table_pdf()
        data, report=convert(raw)
        tables=Document(io.BytesIO(data)).tables
        self.assertEqual([r['tables'] for r in report],[0,1,1])
        self.assertEqual([len(t.rows) for t in tables],[3,3])
        self.assertEqual([t.cell(0,0).text for t in tables],['Index','Index'])
        self.assertEqual([t.cell(2,1).text for t in tables],['009876','009876'])
        self.assertEqual([t.cell(2,0).text for t in tables],['2','4'])

    def test_equal_global_token_stream_on_wrong_page_is_not_a_match(self):
        source=pages(['Reference 1'],['Reference 2'])
        bad=Document()
        bad.add_paragraph('Reference 1')
        bad.add_paragraph('Reference 2')
        bad.add_page_break()
        bad.add_paragraph('Unrelated')
        audit=independent_pdf_audit(source,docx(bad))
        self.assertEqual(audit['status'],'REVIEW')
        self.assertIn('Reference 2',audit['pages'][1]['missing_or_visual_lines'])

    def test_missing_and_extra_repetitions_localized_without_cascade(self):
        source=pages(['Control 4217','Control 4217'],['Control 4217'],['End 007'])
        bad=Document()
        bad.add_paragraph('Control 4217')
        bad.add_page_break()
        bad.add_paragraph('Control 4217')
        bad.add_paragraph('Control 4217')
        bad.add_page_break()
        bad.add_paragraph('End 007')
        report=independent_pdf_audit(source,docx(bad))['pages']
        self.assertEqual([p['review_required'] for p in report],[True,True,False])
        self.assertEqual(report[0]['missing_token_count'],2)
        self.assertEqual(report[1]['extra_token_count'],2)

    def test_inserted_token_and_signed_identifier_detected(self):
        raw=pages(['Control 004217'])
        for line in ('Control 004217 extra','Control 004217 004217','Control 4217','Control -004217'):
            with self.subTest(line=line):
                bad=Document();bad.add_paragraph(line)
                self.assertEqual(independent_pdf_audit(raw,docx(bad))['status'],'REVIEW')

    def test_unambiguous_table_geometry_detects_extra_empty_column(self):
        raw=table_pdf()
        data, report=convert(raw)
        original=Document(io.BytesIO(data))
        from docx.shared import Cm
        original.tables[0].add_column(Cm(1))
        audit=independent_pdf_audit(raw,docx(original),ranges=[r['output_body_range'] for r in report])
        self.assertTrue(audit['pages'][1]['table_mismatch'])
        self.assertTrue(audit['pages'][1]['review_required'])
        self.assertFalse(audit['pages'][2]['table_mismatch'])

    def test_clean_text_is_not_full_pdf_acceptance(self):
        from scripts.stress_parallel_corpus import full_pass
        record={'complete':True,'type':'.pdf','operations':[{'status':'PASS','step_status':'PASS','stable':None},{'status':'PASS','step_status':'PASS','stable':True}]}
        for data in ({},{'status':'HORIZONTAL_TEXT_MATCH_ONLY','review_pages':[]},
                     {'status':'PASS','review_pages':[1]}, {'status':'PASS','review_pages':[],'raster_pages':[1]}):
            self.assertFalse(full_pass(dict(record,pdf_import=data)))
        self.assertTrue(full_pass(dict(record,type='.docx')))

    def test_no_trust_in_invalid_page_spans(self):
        source=pages(['Control 4217'],['Control 4217'])
        good=Document();good.add_paragraph('Control 4217');good.add_paragraph('Control 4217')
        for spans in ([[0,1],[0,1]],[[0,1],[1,3]], [[0,1]], []):
            self.assertEqual(independent_pdf_audit(source,docx(good),ranges=spans)['status'],'REVIEW')

    def test_intermediate_glyphs_are_not_a_column_gutter(self):
        from scripts.pdf_import import _inspect_page_strict
        with fitz.open() as pdf:
            page=pdf.new_page()
            x=50
            for t in ('Measurements','pressure','temperature','correction','comparison'):
                page.insert_text((x,65),t,fontsize=12)
                x+=fitz.get_text_length(t,fontsize=12)+14
            parsed=_inspect_page_strict(page)
            self.assertEqual(parsed['kind'],'editable')
            self.assertEqual(len(parsed['blocks']),1)

    def test_single_grid_with_merged_header_retains_empty_column(self):
        from docx.oxml.ns import qn
        with fitz.open() as pdf:
            page=pdf.new_page()
            for y in (100,130,160,190,220):
                page.draw_line((60,y),(460,y))
            for x in (60,160,260,460):
                page.draw_line((x,100),(x,220))
            page.draw_line((360,160),(360,220))
            for i,y in enumerate((120,150,180,210)):
                for x,s in [(70,'A'),(270,'B')]+([(370,'C')] if i>=2 else []):
                    page.insert_text((x,y),s)
            data,_=convert(pdf.tobytes())
        doc=Document(io.BytesIO(data))
        self.assertEqual([(len(t.rows),len(t.columns)) for t in doc.tables],[(4,4)])
        grid=doc.tables[0]
        self.assertEqual([r.cells[1].text for r in grid.rows],['']*4)
        self.assertEqual([e.get(qn('w:val')) for e in grid._tbl.iter(qn('w:gridSpan'))],['2','2'])
        self.assertEqual([c.text for c in grid.rows[-1].cells],['A','','B','C'])
