"""Real source regression and a genuine pagination integration gate."""
import os,re
from pathlib import Path
from unittest import TestCase,skipUnless
from engine_py.fkgost.opc import Package,W,WP,REL,children,first
from engine_py.fkgost.word import value
from engine_py.fkgost.analyze import text
from engine_py.fkgost.objects import rounded_table_number,extent_size
from engine_py.fkgost.bibliography import locate_entries
from engine_py.fkgost.pipeline import format_docx
from scripts.word_pages import generated_fields,mark_rows,mark_layout
from tests.test_styles import PROFILE

FIXTURE=os.environ.get('FKGOST_REGRESSION_DOCX')

def data_tables(p):
    body=first(p.document.documentElement,W,'body')
    return children(body,W,'tbl')

def nonempty_rows(table,normalize=False):
    return [[rounded_table_number(text(c)) if normalize else text(c) for c in children(r,W,'tc') if text(c).strip()] for r in children(table,W,'tr')]

@skipUnless(FIXTURE,'private fixture not supplied')
class R5Regression(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source=Path(FIXTURE).read_bytes(); cls.base=format_docx(cls.source,PROFILE)['bytes']
    def test_invisible_columns_removed_no_data_lost(self):
        original=Package(self.source); p=Package(self.base); before=data_tables(original); after=data_tables(p)
        self.assertEqual(len(before),len(after))
        for a,b in zip(before,after):self.assertEqual(nonempty_rows(a,True),nonempty_rows(b))
        t=after[12]; widths=[int(value(c,'w')) for c in children(first(t,W,'tblGrid'),W,'gridCol')]
        self.assertEqual(sum(widths),9638); self.assertEqual(len(widths),5)
        self.assertFalse(any(value(first(first(r,W,'trPr'),W,'gridAfter')) for r in children(t,W,'tr')))
        for r in children(t,W,'tr'):
            self.assertEqual(sum(int(value(first(first(c,W,'tcPr'),W,'tcW'),'w')) for c in children(r,W,'tc')),9638)
    def test_bibliography_and_footer(self):
        p=Package(self.base)
        for entry in locate_entries(p).values():
            props=first(entry,W,'pPr');self.assertEqual(value(first(props,W,'spacing'),'line'),'360');self.assertEqual(value(first(props,W,'ind'),'firstLine'),'709')
        self.assertEqual(len(locate_entries(p)),4)
        for section in p.document.getElementsByTagNameNS(W,'sectPr'):
            self.assertEqual(value(first(section,W,'pgMar'),'footer'),'397')
    @skipUnless(os.environ.get('FKGOST_REAL_LAYOUT')=='lo','real LibreOffice pagination is opt-in')
    def test_real_layout_not_mocked(self):
        from scripts.process import process
        from scripts.layout_backend import LibreOffice
        result,_=process(self.source,'lo');p=Package(result);body=first(p.document.documentElement,W,'body')
        original=Package(self.source)
        self.assertEqual({k:v for k,v in original.parts.items() if '/media/' in k},{k:v for k,v in p.parts.items() if '/media/' in k})
        # Native current entry point must preserve printed precision verbatim.
        # The legacy helper's intentional rounding is checked separately above.
        self.assertEqual([nonempty_rows(t) for t in data_tables(original)],[nonempty_rows(t) for t in data_tables(p)])
        tables,markers=mark_rows(body,p.document);groups,_=mark_layout(body,p.document)
        with LibreOffice() as office:pages=office.measure(p)
        self.assertLessEqual(pages.total,18)
        for idx in (9,12):
            table,rows,names=tables[idx];self.assertEqual(len({pages[n] for n in names.values()}),1)
        for kind,names,_ in groups:self.assertEqual(len({pages[n] for n in names}),1)
        for parent,_,name in generated_fields(p.document):self.assertTrue(text(parent).rstrip().endswith(pages[name]))
        # Figure 1 and preceding paragraph actually share page 7 in the regression fixture.
        cap=next(n for n in children(body,W,'p') if text(n).startswith('Рисунок 1 '))
        marks=[value(m,'name') for m in cap.getElementsByTagNameNS(W,'bookmarkStart') if value(m,'name').startswith('fk_layout_')]
        self.assertTrue(marks);self.assertEqual(pages[marks[0]],'7')
