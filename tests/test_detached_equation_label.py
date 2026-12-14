"""Regression for a standalone label immediately after a native OMML block."""
import json
from pathlib import Path
import unittest

from engine_py.fkgost.autonomous import format_docx
from engine_py.fkgost.acceptance import compare
from engine_py.fkgost.analyze import text
from engine_py.fkgost.fields import field_instructions
from engine_py.fkgost.opc import M, W, Package
from tests.test_styles import input_with_paragraphs

PROFILE=json.loads((Path(__file__).resolve().parents[1]/'profiles/default.json').read_text())
FORMULA='<w:p><m:oMath><m:r><m:t>x=0,00750</m:t></m:r></m:oMath></w:p>'
LABEL='<w:p><w:r><w:t xml:space="preserve">  форм. 17</w:t></w:r></w:p>'
REF='<w:p><w:r><w:t>Подстановка по формуле (17) подтверждает результат.</w:t></w:r></w:p>'

def result(*blocks):
    src=input_with_paragraphs(''.join(blocks))
    out=format_docx(src,PROFILE)
    p=Package(out['bytes'])
    return src,out,p

class DetachedEquationLabel(unittest.TestCase):
    def test_explicit_adjacent_marker_linked(self):
        src,out,p=result(FORMULA,LABEL,REF)
        ps=p.document.getElementsByTagNameNS(W,'p')
        formula=p.document.getElementsByTagNameNS(M,'oMath')[0].parentNode
        reference=next(x for x in ps if text(x).startswith('Подстановка'))
        self.assertIn('detached_equation_label_joined',out['warnings'])
        self.assertEqual(text(formula),'(1)')
        self.assertTrue(any(x.strip().startswith('SEQ FKEquation') for x in field_instructions(formula)))
        self.assertTrue(any(x.strip().startswith('REF fk_FKEquation') for x in field_instructions(reference)))
        self.assertIn('(1)',text(reference))
        self.assertFalse(any('форм. 17' in text(x) for x in ps))
        again=format_docx(out['bytes'],PROFILE)['bytes']
        self.assertEqual(compare(out['bytes'],again)['status'],'PASS')

    def test_unrelated_number_not_a_label(self):
        src,out,p=result(FORMULA,'<w:p><w:r><w:t>17</w:t></w:r></w:p>',REF)
        self.assertNotIn('detached_equation_label_joined',out['warnings'])
        self.assertTrue(any(text(p0)=='17' for p0 in p.document.getElementsByTagNameNS(W,'p')))

    def test_duplicate_equations_never_link_by_guess(self):
        src,out,p=result(FORMULA,LABEL,FORMULA,LABEL,REF)
        ps=p.document.getElementsByTagNameNS(W,'p')
        reference=next(x for x in ps if text(x).startswith('Подстановка'))
        self.assertTrue('ambiguous_references_preserved' in out['warnings'])
        self.assertFalse(any(x.strip().startswith('REF ') for x in field_instructions(reference)))
        self.assertIn('(17)',text(reference))
        self.assertEqual(sum(text(x)=='(17)' for x in ps),2)

    def test_preceding_automatic_equation_does_not_duplicate_cached_labels(self):
        src,out,p=result(FORMULA,FORMULA,LABEL,REF)
        ps=p.document.getElementsByTagNameNS(W,'p')
        fields=[text(x) for x in ps if any(c.strip().startswith('SEQ FKEquation') for c in field_instructions(x))]
        self.assertEqual(fields[:2],['(1)','(2)'])
        reference=next(x for x in ps if text(x).startswith('Подстановка'))
        self.assertTrue(any(x.strip().startswith('REF fk_FKEquation') for x in field_instructions(reference)))
        self.assertIn('(2)',text(reference))
