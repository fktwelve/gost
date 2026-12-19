import unittest
from scripts.release_gate import evaluate

class ReleaseAdmissionTests(unittest.TestCase):
    def evidence(self):
        keys=('python_full_suite','docx_private_corpus','docx_repeat','docx_render','word_native','safari_browser','production_build','browser_engine','synthetic_matrix')
        return dict.fromkeys(keys,'PASS')|{'core_sha256':'test','pdf_enabled':False,'pdf_full_acceptance':'REVIEW','synthetic_operations':600,'unique_inputs':30,'expected_unique_inputs':30}
    def test_strict_gate(self):
        e=self.evidence();r=evaluate(e,'test');self.assertTrue(r['ready']);self.assertFalse(r['pdf_ready'])
        for key in ('word_native','docx_render','docx_private_corpus','synthetic_matrix'):
            with self.subTest(key=key):
                b=e|{key:'REVIEW'};self.assertFalse(evaluate(b,'test')['ready'])
    def test_incomplete_or_wrong_hash_blocked(self):
        e=self.evidence();self.assertFalse(evaluate(e,'other')['ready']);self.assertFalse(evaluate(e|{'unique_inputs':29},'test')['ready']);self.assertFalse(evaluate(e|{'synthetic_operations':499},'test')['ready'])
    def test_pdf_enabled_requires_own_pass(self):
        self.assertFalse(evaluate(self.evidence()|{'pdf_enabled':True},'test')['ready'])
