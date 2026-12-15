"""Public synthetic audit: grid boundaries are not ownership of all ink."""
from io import BytesIO, StringIO
from pathlib import Path
import tempfile
from contextlib import redirect_stderr
import unittest

from docx import Document
import fitz

from scripts.pdf_audit_next import import_evidence, independent_pdf_audit
from scripts.pdf_import import convert
from scripts.pdf_local import main as local_pdf


def fixture(style='lines', extra=None):
    rows = (('Sample','Value'),('005','-245.89'),('008','0.0012'))
    with fitz.open() as pdf:
        p = pdf.new_page(width=595,height=842)
        p.insert_text((60,65),'Measured sample results')
        if style == 'rectangles':
            for j in range(len(rows)):
                for col in range(2):
                    x,y = 60+165*col,96+30*j
                    p.draw_rect((x,y,x+165,y+30),width=.5)
        elif style == 'split':
            for x in (60,225,390):
                for i in range(len(rows)):
                    p.draw_line((x,96+30*i),(x,126+30*i),width=.5)
            for y in range(96,196,30):
                for x in (60,225):
                    p.draw_line((x,y),(x+165,y),width=.5)
        else:
            for x in (60,225,390):
                p.draw_line((x,96),(x,186),width=.5)
            for y in range(96,196,30):
                p.draw_line((60,y),(390,y),width=.5)
        for i,row in enumerate(rows):
            for j,text in enumerate(row):
                p.insert_text((68+165*j,115+30*i),text)
        if extra is not None:
            extra(p)
        p.insert_text((60,215),'End of sample results')
        return pdf.tobytes(), rows


class GridStrokeGuard(unittest.TestCase):
    def audit(self, source, rows):
        result, spans = convert(source)
        document = Document(BytesIO(result))
        self.assertEqual(len(document.tables),1)
        self.assertEqual(tuple(tuple(cell.text for cell in row.cells) for row in document.tables[0].rows),rows)
        a=independent_pdf_audit(source,result,ranges=[p['output_body_range'] for p in spans])
        e=import_evidence(source,result,spans)
        return a,e

    def test_normal_full_rectangular_and_segmented_borders_remain_text_only(self):
        for style in ('lines','rectangles','split'):
            with self.subTest(style=style):
                raw,rows=fixture(style)
                a,e=self.audit(raw,rows)
                convert(raw,delivery=True)
                self.assertEqual(a['status'],'HORIZONTAL_TEXT_MATCH_ONLY')
                self.assertNotIn('unassigned_grid_strokes',a['pages'][0])
                self.assertEqual(e['review_pages'],[])
                self.assertFalse(e['layout_verified'])

    def test_mark_inside_grid_is_not_its_border(self):
        for side in (((256,142),(270,143)),((258,148),(280,148)),((258,153),(280,153)),((280,132),(280,153))):
            with self.subTest(side=side):
                raw,rows=fixture(extra=lambda p:p.draw_line(*side,width=.5))
                a,e=self.audit(raw,rows)
                self.assertEqual(a['pages'][0]['table_projection']['cell_map'],'MATCH')
                self.assertGreaterEqual(a['pages'][0].get('unassigned_grid_strokes',0),1)
                with self.assertRaisesRegex(ValueError,'неподтверждённые штрихи'):
                    convert(raw,delivery=True)
                self.assertEqual(e['independent_review_pages'],[1])
                self.assertEqual(e['unassigned_grid_stroke_pages'],[1])
                self.assertEqual(e['status'],'REVIEW')
                self.assertFalse(e['layout_verified'])

    def test_adjacent_horizontal_zero_area_path_and_no_output(self):
        source,rows=fixture(extra=lambda p:p.draw_line((80,233),(122,233),width=.5))
        a,e=self.audit(source,rows)
        self.assertEqual(e.get('unassigned_grid_stroke_pages'),[1])
        self.assertEqual(e['status'],'REVIEW')
        with tempfile.TemporaryDirectory() as work:
            source_path=Path(work)/'source.pdf'; source_path.write_bytes(source)
            out=Path(work)/'formatted.docx'
            for args in ([],['--review-copy']):
                with redirect_stderr(StringIO()),self.assertRaises(SystemExit) as exc:
                    local_pdf([str(source_path),str(out),*args])
                self.assertEqual(exc.exception.code,2)
                self.assertFalse(out.exists())

    def test_completely_invisible_stroke_has_no_visible_ink(self):
        for op in (lambda p:p.draw_line((256,141),(275,142),width=.5,stroke_opacity=0),
                   lambda p:p.draw_line((620,141),(650,142),width=.5)):
            with self.subTest(op=op):
                a,e=self.audit(*fixture(extra=op))
                self.assertEqual(a['status'],'HORIZONTAL_TEXT_MATCH_ONLY')
                self.assertFalse(e['layout_verified'])


if __name__ == '__main__':
    unittest.main()
