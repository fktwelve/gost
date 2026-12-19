"""Check actual PDF destinations even when only the heading label is linked."""
import tempfile,unittest
from pathlib import Path
import fitz
from scripts.check_rendered_toc_links import check

class RenderedContentsAudit(unittest.TestCase):
    def fixture(self, path, displayed=2, link=True, conflicting=False):
        d=fitz.open();d.new_page();d.new_page();d.new_page();p=d[0]
        p.insert_text((60,65),'Contents');p.insert_text((60,100),'Introduction........................'+str(displayed))
        if link:p.insert_link({'kind':fitz.LINK_GOTO,'from':fitz.Rect(59,86,125,103),'page':1})
        if conflicting:p.insert_link({'kind':fitz.LINK_GOTO,'from':fitz.Rect(140,86,230,103),'page':2})
        d.save(path);d.close()
    def test_label_only_link(self):
        with tempfile.TemporaryDirectory() as t:
            path=Path(t)/'check.pdf';self.fixture(path)
            self.assertEqual(check(path,1,1,1)['status'],'PASS')
    def test_wrong_number_or_link_fails(self):
        with tempfile.TemporaryDirectory() as t:
            path=Path(t)/'check.pdf'
            for params in ({'displayed':3},{'link':False},{'conflicting':True}):
                self.fixture(path,**params);self.assertEqual(check(path,1,1,1)['status'],'REVIEW')
