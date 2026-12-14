import unittest

from engine_py.fkgost.acceptance import contents_inventory, repeat_signature
from engine_py.fkgost.analyze import visible_text
from engine_py.fkgost.autonomous import format_docx
from engine_py.fkgost.opc import Package, W, first
from engine_py.fkgost.word import value
from scripts.stress_matrix import PROFILE, fixture
from tests.test_r4_hardening import make, p


class ManualTocFirstPass(unittest.TestCase):
    def test_confirmed_typo_is_centered_on_first_pass_without_invented_targets(self):
        source=fixture(6)[0]
        results=[]
        for _ in range(2):
            r=format_docx(source,PROFILE)
            source=r['bytes']
            results.append(repeat_signature(source))
            package=Package(source)
            self.assertEqual(contents_inventory(package)[:3], ([0], [0], []))
            self.assertEqual(r['independent_acceptance']['status'],'REVIEW')
            self.assertIn('manual_contents_unverified',[x['code'] for x in r['independent_acceptance']['issues']])
            rows=package.document.getElementsByTagNameNS(W,'p')
            toc=next(n for n in rows if visible_text(n).strip()=='Содержание')
            properties=first(toc,W,'pPr')
            self.assertEqual(value(first(properties,W,'jc')),'center')
            indent=first(properties,W,'ind')
            self.assertIn('' if indent is None else indent.getAttributeNS(W,'firstLine'),('','0'))
            self.assertTrue(any(visible_text(n).strip().endswith('4') for n in rows))
            self.assertTrue(any(visible_text(n).strip().endswith('9') for n in rows))
        self.assertEqual(*results)

    def test_lone_similar_word_is_not_a_toc(self):
        source=make(p('Содержение')+p('В заметке нет указателя и нет номеров страниц.'))
        r=format_docx(source,PROFILE)
        self.assertEqual(contents_inventory(Package(r['bytes']))[:3],([],[],[]))
        self.assertNotIn('manual_contents_unverified',[x['code'] for x in r['independent_acceptance']['issues']])
