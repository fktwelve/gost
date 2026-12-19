"""Measured pagination must not add hidden tables around existing OMML."""
import unittest
from engine_py.fkgost.acceptance import compare,tables,equation_labels
from engine_py.fkgost.autonomous import format_docx
from engine_py.fkgost.opc import Package,W
from engine_py.fkgost.word import value
from scripts.stress_matrix import PROFILE
from scripts.word_pages import fill_pages
from tests.test_release_native_toc_cache import fixture

class MeasuredEquationPreservation(unittest.TestCase):
    def test_pagination_preserves_real_table_and_equation_label(self):
        source=format_docx(fixture(),PROFILE)['bytes']
        pkg=Package(source)
        self.assertTrue(tables(pkg));self.assertIn('1',equation_labels(pkg))
        # Unit-test measurement stub. Real Writer pagination is a separate
        # integration check; no claim of page accuracy from these values.
        def measure(p):
            return {value(n,'name'):'2' for n in p.document.getElementsByTagNameNS(W,'bookmarkStart')}
        output=fill_pages(source,measure_pages=measure,optimize=False)
        result=Package(output)
        self.assertEqual(tables(pkg),tables(result))
        self.assertEqual(equation_labels(pkg),equation_labels(result))
        self.assertNotEqual(compare(source,output)['status'],'FAIL')
