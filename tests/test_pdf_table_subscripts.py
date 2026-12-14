"""Public geometry fixtures for scripts pulled below their formula by grid extraction."""
from io import BytesIO
import unittest
import fitz
from docx import Document
from scripts.pdf_import import convert
from scripts.pdf_audit_next import independent_pdf_audit


def make_grid(shift=1,gap=0,base='F',size=8):
    with fitz.open() as pdf:
        page=pdf.new_page()
        for x in (60,245,425):page.draw_line((x,100),(x,216))
        for y in (100,158,216):page.draw_line((60,y),(425,y))
        for x in (74,259):
            start=x
            for value,lower in ((base,False),('0',True),('=V',False),('1',True),('/T',False)):
                font_size=size if lower else 12
                if lower:x+=gap
                page.insert_text((x,119+shift if lower else 119),value,fontsize=font_size)
                x+=fitz.get_text_length(value,fontsize=font_size)
            page.insert_text((start,145),'(units)',fontsize=12)
        page.insert_text((75,180),'004217',fontsize=12)
        return pdf.tobytes()


def matrix(data):
    t=Document(BytesIO(data)).tables[0]
    return [[c.text for c in r.cells]for r in t.rows]


class TableSubscripts(unittest.TestCase):
    def test_exact_indexes_survive_in_place_and_after_reformat(self):
        from engine_py.fkgost.autonomous import format_docx
        from tests.test_styles import PROFILE
        src=make_grid()
        data,meta=convert(src)
        self.assertEqual(meta[0].get('table_subscripts'),4)
        self.assertTrue(meta[0]['review_required'])
        for step in range(3):
            self.assertEqual(matrix(data),[['F0=V1/T\n(units)']*2,['004217','']])
            for c in Document(BytesIO(data)).tables[0].rows[0].cells:
                runs=c.paragraphs[0].runs
                self.assertEqual([r.text for r in runs if r.font.subscript],['0','1'])
                self.assertEqual(''.join(r.text for r in runs if not r.font.subscript),'F=V/T\n(units)')
            if step<2:data=format_docx(data,PROFILE)['bytes']

    def test_moved_index_still_fails_the_independent_cell_check(self):
        src=make_grid()
        data,_=convert(src);doc=Document(BytesIO(data))
        self.assertFalse(independent_pdf_audit(src,data)['pages'][0]['table_mismatch'])
        doc.tables[0].cell(0,0).text='F1=V0/T\n(units)'
        changed=BytesIO();doc.save(changed)
        page=independent_pdf_audit(src,changed.getvalue())['pages'][0]
        self.assertTrue(page['table_mismatch'])
        self.assertTrue(page['review_required'])

    def test_ordinary_labels_gaps_superscripts_and_mixed_sizes_are_not_rewritten(self):
        for opts in ({'shift':0},{'shift':-3},{'shift':11},{'gap':5},
                     {'base':'Ordinary'},{'size':11.5}):
            with self.subTest(**opts):
                src=make_grid(**opts)
                data,meta=convert(src)
                self.assertFalse(meta[0].get('table_subscripts'))
                with fitz.open(stream=src,filetype='pdf')as pdf:
                    page=pdf[0];self.assertEqual(matrix(data),page.find_tables().tables[0].extract())
