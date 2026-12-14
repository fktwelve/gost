"""A valid bookmark is not necessarily the correct TOC destination."""
import unittest
from engine_py.fkgost.acceptance import compare, contents_inventory
from engine_py.fkgost.autonomous import format_docx
from engine_py.fkgost.opc import Package,W
from engine_py.fkgost.word import value,attr,save
from scripts.stress_matrix import PROFILE,fixture

class TocTargetAudit(unittest.TestCase):
    def result(self):
        return format_docx(fixture(2)[0],PROFILE)['bytes']

    def mutate(self, mode):
        before=self.result();pkg=Package(before)
        links=list(pkg.document.getElementsByTagNameNS(W,'hyperlink'))
        self.assertEqual(len(links),2)
        a,b=[value(h,'anchor') for h in links]
        attr(links[0],'anchor',b)
        if mode=='both':
            for n in links[0].parentNode.getElementsByTagNameNS(W,'instrText'):
                for t in n.childNodes:
                    if t.nodeType==t.TEXT_NODE:t.data=t.data.replace('PAGEREF '+a,'PAGEREF '+b)
        save(pkg,pkg.main,pkg.document)
        return before,pkg.write()

    def test_wrong_valid_bookmark_disagrees_with_page_field(self):
        good,bad=self.mutate('link')
        self.assertFalse(contents_inventory(Package(good))[3])
        self.assertTrue(contents_inventory(Package(bad))[3])
        self.assertEqual(compare(good,bad)['status'],'FAIL')

    def test_both_link_and_field_point_to_wrong_valid_section(self):
        good,bad=self.mutate('both')
        self.assertTrue(contents_inventory(Package(bad))[3])
        self.assertEqual(compare(good,bad)['status'],'FAIL')
