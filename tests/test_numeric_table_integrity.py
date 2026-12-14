import unittest

from engine_py.fkgost.acceptance import compare
from scripts.stress_matrix import p, table
from tests.test_r4_hardening import make


def document(value):
    return make(p('Введение')+p('Таблица 1 – Параметры')+table([['Значение'],[value]]))


class NumericCellIntegrity(unittest.TestCase):
    def test_padding_and_explicit_sign_are_not_discarded(self):
        for before, after in (('004217','4217'),('0005,20','5,2'),('+5','5'),('-0','0'),('196,981','196,98')):
            with self.subTest(before=before,after=after):
                result=compare(document(before),document(after))
                self.assertEqual(result['status'],'FAIL',result)
                self.assertIn('table_cells_or_order_changed',[i['code'] for i in result['issues']])

    def test_decimal_equivalence_keeps_value(self):
        for before,after in (('196,980','196,98'),('0,50','0.5'),('+196,980','+196,98')):
            with self.subTest(before=before,after=after):
                self.assertEqual(compare(document(before),document(after))['status'],'PASS')
