"""Public synthetic PDF cells: exact vertical axes, mixed directions and wraps."""
from io import BytesIO
import unittest
import fitz
from docx import Document
from docx.oxml.ns import qn
from scripts.pdf_import import convert
from scripts.pdf_audit_next import independent_pdf_audit


def grid(mixed=False, stamp=False):
    with fitz.open() as pdf:
        page=pdf.new_page()
        for x in (60,175,290,405):
            page.draw_line((x,100),(x,360))
        for y in (100,230,360):
            page.draw_line((60,y),(405,y))
        page.insert_text((100,200),'Limit',rotate=90)
        page.insert_text((240,120),'Flow',rotate=270)
        page.insert_text((310,160),'Value')
        page.insert_text((100,255),'004217',rotate=270)
        page.insert_text((240,330),'004217',rotate=90)
        if mixed:
            page.insert_text((140,135),'Other')
        if stamp:
            page.insert_text((510,210),'Stamp',rotate=90)
        return pdf.tobytes()


def directions(table):
    return [[c._tc.tcPr.find(qn('w:textDirection')).get(qn('w:val'))
             if c._tc.tcPr.find(qn('w:textDirection')) is not None else None
             for c in r.cells] for r in table.rows]


class PdfCellGeometry(unittest.TestCase):
    def test_axes_are_per_cell_not_per_page_or_column(self):
        src=grid()
        out,report=convert(src)
        doc=Document(BytesIO(out))
        self.assertEqual(len(doc.tables),1)
        table=doc.tables[0]
        self.assertEqual([[c.text for c in r.cells] for r in table.rows],
                         [['Limit','Flow','Value'],['004217','004217','']])
        self.assertEqual(directions(table),[['btLr','tbRl',None],['tbRl','btLr',None]])
        self.assertTrue(report[0]['review_required'])
        self.assertEqual(report[0]['vertical_cells'],4)
        self.assertFalse(report[0].get('uncertain_cell_direction'))
        page=independent_pdf_audit(src,out)['pages'][0]
        self.assertTrue(page['review_required'])
        self.assertFalse(page['table_mismatch'])

    def test_ambiguous_mixed_cell_and_detached_stamp_are_not_directions(self):
        out,report=convert(grid(mixed=True,stamp=True))
        doc=Document(BytesIO(out));table=doc.tables[0]
        self.assertEqual(directions(table),[[None,'tbRl',None],['tbRl','btLr',None]])
        self.assertEqual(report[0]['vertical_cells'],3)
        self.assertTrue(report[0]['uncertain_cell_direction'])
        self.assertTrue(report[0]['review_required'])
        self.assertIn('Other',table.cell(0,0).text)
        self.assertNotIn('Stamp',table.cell(0,0).text)
        self.assertIn('rotated_text_region',report[0]['visual_reasons'])

    def test_audit_catches_direction_reversal_removal_and_spurious_rotation(self):
        src=grid();out,_=convert(src)
        for i,j,changed in ((0,0,'tbRl'),(1,1,None),(0,2,'btLr'),(1,2,'tbRl')):
            with self.subTest(cell=(i,j)):
                from docx.oxml import OxmlElement
                doc=Document(BytesIO(out))
                tcPr=doc.tables[0].cell(i,j)._tc.tcPr
                for direction in list(tcPr.findall(qn('w:textDirection'))):
                    tcPr.remove(direction)
                if changed:
                    tag=OxmlElement('w:textDirection');tag.set(qn('w:val'),changed);tcPr.append(tag)
                mutated=BytesIO();doc.save(mutated)
                self.assertTrue(independent_pdf_audit(src,mutated.getvalue())['pages'][0]['table_mismatch'])

    def test_vertical_minimum_survives_two_passes(self):
        from engine_py.fkgost.autonomous import format_docx
        from tests.test_styles import PROFILE
        data,_=convert(grid())
        for step in range(3):
            with self.subTest(step=step):
                table=Document(BytesIO(data)).tables[0]
                self.assertEqual(directions(table),[['btLr','tbRl',None],['tbRl','btLr',None]])
                self.assertEqual([round(r.height.pt) if r.height else None for r in table.rows],[130,130])
                self.assertEqual([r._tr.trPr.trHeight.get(qn('w:hRule')) for r in table.rows],['atLeast']*2)
            if step<2:data=format_docx(data,PROFILE)['bytes']

    def test_no_height_exception_for_horizontal_empty_exact_or_unbounded_rows(self):
        from docx.shared import Pt
        from docx.enum.table import WD_ROW_HEIGHT_RULE
        from docx.oxml import OxmlElement
        from engine_py.fkgost.autonomous import format_docx
        from tests.test_styles import PROFILE
        doc=Document()
        table=doc.add_table(rows=5,cols=2)
        for i,row in enumerate(table.rows):
            row.height=Pt(360 if i==3 else 92)
            row.height_rule=WD_ROW_HEIGHT_RULE.EXACTLY if i==2 else WD_ROW_HEIGHT_RULE.AT_LEAST
            if i!=1:row.cells[0].text='Cell'+str(i)
            if i:
                direction=OxmlElement('w:textDirection');direction.set(qn('w:val'),'btLr')
                row.cells[0]._tc.get_or_add_tcPr().append(direction)
        buf=BytesIO();doc.save(buf)
        result=Document(BytesIO(format_docx(buf.getvalue(),PROFILE)['bytes']))
        self.assertEqual([round(r.height.pt) if r.height else None for r in result.tables[0].rows],
                         [None,None,None,None,92])

    def test_header_word_boundary_and_possible_split_preserve_actual_breaks(self):
        from engine_py.fkgost.autonomous import format_docx
        from tests.test_styles import PROFILE
        with fitz.open() as pdf:
            page=pdf.new_page()
            page.insert_font(fontname='fixture',fontbuffer=fitz.Font('tiro').buffer)
            for x in (60,220,380,540):page.draw_line((x,100),(x,210))
            for y in (100,155,210):page.draw_line((60,y),(540,y))
            headers=[('Давление','на'),('Обозначе','ние'),('Потери','за')]
            for i,(a,b) in enumerate(headers):
                for y,s in ((119,a),(138,b),(175,'004217')):
                    page.insert_text((75+160*i,y),s,fontname='fixture')
            source=pdf.tobytes()
        data,_=convert(source)
        for step in range(3):
            with self.subTest(step=step):
                doc=Document(BytesIO(data))
                self.assertEqual(len(doc.tables),1)
                table=doc.tables[0]
                self.assertEqual([[c.text for c in r.cells] for r in table.rows],
                                 [['\n'.join(pair) for pair in headers],['004217']*3])
                self.assertEqual(len(list(table._tbl.iter(qn('w:br')))),3)
                self.assertEqual(directions(table),[[None]*3]*2)
                if step==0:
                    self.assertFalse(independent_pdf_audit(source,data)['pages'][0]['table_mismatch'])
                    table.cell(0,0).text='Давлениена'
                    mutation=BytesIO();doc.save(mutation)
                    self.assertTrue(independent_pdf_audit(source,mutation.getvalue())['pages'][0]['table_mismatch'])
            if step<2:data=format_docx(data,PROFILE)['bytes']
