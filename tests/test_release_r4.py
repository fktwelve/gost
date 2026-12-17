"""R4 real-report regression: footer, TOC, bibliography, missing caption, merges."""
import os
from pathlib import Path
from unittest import TestCase, skipUnless
from engine_py.fkgost.opc import Package, W, REL, children, first
from engine_py.fkgost.word import value
from engine_py.fkgost.analyze import text, paragraph_style
from engine_py.fkgost.pipeline import format_docx
from engine_py.fkgost.bibliography import locate_entries
from engine_py.fkgost.integrity import fingerprint
from engine_py.fkgost.fields import has_field
from scripts.word_pages import continue_tables, mark_rows
from tests.test_styles import PROFILE

@skipUnless(os.environ.get('FKGOST_REGRESSION_DOCX'), 'private report fixture not supplied')
class RealReportR4(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = Path(os.environ['FKGOST_REGRESSION_DOCX']).read_bytes()
        cls.output = format_docx(cls.source, PROFILE)['bytes']

    def setUp(self):
        self.p = Package(self.output)
        self.body = first(self.p.document.documentElement, W, 'body')

    def test_footer_low_single_centered_page_field(self):
        for sec in self.p.document.getElementsByTagNameNS(W,'sectPr'):
            self.assertEqual(value(first(sec,W,'pgMar'),'footer'),'283')
            self.assertEqual(value(first(sec,W,'pgMar'),'bottom'),'1134')
        for typ,path,external in self.p.rels[self.p.main].values():
            if typ != REL+'footer' or external: continue
            footer = self.p.dom(path)
            if not has_field(footer,'PAGE'): continue
            paras = children(footer.documentElement,W,'p')
            self.assertEqual(len(paras),1)
            pr = first(paras[0],W,'pPr')
            self.assertEqual(value(first(pr,W,'jc')),'center')
            self.assertEqual(value(first(pr,W,'ind'),'firstLine'),'0')

    def test_toc_upright_styles_and_direct_runs(self):
        style_path = next(path for typ,path,ext in self.p.rels[self.p.main].values() if typ==REL+'styles')
        styles = {value(st,'styleId'):st for st in self.p.dom(style_path).getElementsByTagNameNS(W,'style')}
        rows = [p for p in children(self.body,W,'p') if any(value(l,'anchor').startswith('fk_toc_') for l in p.getElementsByTagNameNS(W,'hyperlink'))]
        self.assertEqual(len(rows),18)
        for row in rows:
            self.assertEqual(value(first(first(styles[paragraph_style(row)],W,'rPr'),W,'i')),'0')
            for run in row.getElementsByTagNameNS(W,'r'):
                self.assertEqual(value(first(first(run,W,'rPr'),W,'i')),'0')

    def test_bibliography_same_numbering_and_no_hanging_indent(self):
        entries = list(locate_entries(self.p).values()); self.assertEqual(len(entries),4)
        nums = set()
        for entry in entries:
            props = first(entry,W,'pPr'); ind=first(props,W,'ind')
            self.assertEqual([value(ind,k) for k in ('left','right','firstLine','hanging')],['0','0','709',''])
            self.assertEqual(value(first(props,W,'spacing'),'line'),'360')
            nums.add(value(first(first(props,W,'numPr'),W,'numId')))
        self.assertEqual(len(nums),1)
        self.assertNotIn('',nums)

    def test_all_table_captions_and_horizontal_merges_can_continue(self):
        tables=children(self.body,W,'tbl');self.assertEqual(len(tables),14)
        for i,table in enumerate(tables,1):
            self.assertTrue(text(table.previousSibling).startswith(f'Таблица {i}'), (i,text(table.previousSibling)))
        table=tables[12]; rows=children(table,W,'tr'); self.assertEqual(len(rows),9)
        self.assertTrue(table.getElementsByTagNameNS(W,'gridSpan'))
        ignore_borders = lambda node: node.localName == "tcBorders"
        original=[fingerprint(r, ignore_borders) for r in rows]
        mapping={i:f'a{i}' for i in range(len(rows))}
        pages={name:str(14 if i<5 else 15) for i,name in mapping.items()}
        self.assertTrue(continue_tables(self.body,[(table,rows,mapping)],pages))
        new_tables=children(self.body,W,'tbl'); self.assertEqual(len(new_tables),15)
        self.assertEqual(text(new_tables[13].previousSibling),'Продолжение таблицы 13')
        self.assertEqual([fingerprint(r, ignore_borders) for t in new_tables[12:14] for r in children(t,W,'tr')], original)

    def test_toc_bib_table_fixture_is_idempotent_enough(self):
        # Running the formatter again must not create another data-table caption.
        output=format_docx(self.output,PROFILE)['bytes']; p=Package(output)
        b=first(p.document.documentElement,W,'body')
        self.assertEqual(len(children(b,W,'tbl')),14)
        self.assertEqual(sum(text(x).startswith('Таблица ') for x in children(b,W,'p')),14)
