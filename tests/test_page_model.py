import json,unittest
from pathlib import Path
from engine_py.fkgost.page_model import Model,wrap,advance,estimate
from engine_py.fkgost.opc import Package,W,first
from engine_py.fkgost.pipeline import format_docx
from tests.synthetic import sample

PROFILE=json.loads((Path(__file__).resolve().parents[1]/'profiles/default.json').read_text())
class PageModelTests(unittest.TestCase):
    def setUp(self):self.source=format_docx(sample(),PROFILE)['bytes'];self.model=Model(Package(self.source),PROFILE)
    def test_geometry(self):
        g=next(iter(self.model.geometries.values()));self.assertEqual((g.width,g.height),(9639,14570))
    def test_glyph_width(self):self.assertGreater(advance('шшшш',280),advance('iiii',280))
    def test_line_wrap(self):
        self.assertEqual(wrap('word\nword',9000,280),2)
        self.assertGreater(wrap('Месторождение '*40,9639,280),wrap('Месторождение '*40,9639*2,280))
    def test_first_indent(self):self.assertGreaterEqual(wrap('word '*8,4000,280,709),wrap('word '*8,4000,280,0))
    def test_model_does_not_edit(self):
        before=self.model.p.document.toxml();plan=self.model.plan();self.assertEqual(before,self.model.p.document.toxml());self.assertEqual(plan['status'],'estimate_only');self.assertTrue(plan['pages']>=1)
    def test_table_rows(self):
        table=next(n for n in self.model.blocks if n.localName=='tbl');block=self.model.table(table,9639);self.assertEqual(len(block.row_heights),1);self.assertGreater(block.height,0)
    def test_determinism(self):self.assertEqual(estimate(self.source,PROFILE),estimate(self.source,PROFILE))
    def test_no_chart_resize(self):self.assertFalse(any(s['kind']=='scale_image' for s in self.model.plan(min_scale=.01)['suggestions']))
if __name__=='__main__':unittest.main()
