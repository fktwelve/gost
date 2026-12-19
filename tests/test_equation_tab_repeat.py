"""Idempotent numbered formula tabs without deleting authored runs."""
import unittest

from engine_py.fkgost.fields import field_instructions
from engine_py.fkgost.opc import M, W, Package, children, first
from engine_py.fkgost.strict import visual_contract
from engine_py.fkgost.web_export import format_site_docx
from engine_py.fkgost.word import element, ensure, save
from tests.test_detached_equation_label import FORMULA, LABEL, PROFILE, REF
from tests.test_styles import input_with_paragraphs


def annotated():
    src = input_with_paragraphs(FORMULA + LABEL + REF)
    return format_site_docx(src, PROFILE)['bytes']


def tabs(p):
    return [r for r in children(p, W, 'r') if first(r, W, 'tab') is not None]


class EquationTabs(unittest.TestCase):
    def test_site_export_has_no_growing_empty_runs(self):
        original = data = annotated()
        for _ in range(3):
            pkg = Package(data)
            math = pkg.document.getElementsByTagNameNS(M, 'oMath')[0]
            para = math.parentNode
            self.assertEqual(tabs(para), [math.previousSibling, math.nextSibling])
            self.assertFalse([r for r in children(para, W, 'r')
                              if all(c.localName == 'rPr' for c in children(r))])
            fields = field_instructions(pkg.document)
            self.assertEqual(sum(f.strip().startswith('SEQ FKEquation') for f in field_instructions(para)), 1)
            self.assertEqual(sum(f.strip().startswith('REF fk_FKEquation') for f in fields), 1)
            data = format_site_docx(data, PROFILE)['bytes']
            self.assertEqual(original, data)

    def test_authored_empty_and_custom_runs_remain(self):
        pkg = Package(annotated())
        doc = pkg.document
        math = doc.getElementsByTagNameNS(M, 'oMath')[0]
        para = math.parentNode
        custom = math.previousSibling
        custom.setAttributeNS(W, 'w:rsidR', 'AA123456')
        ensure(ensure(custom, 'rPr'), 'vanish')
        authored = element(para, 'r')
        authored.setAttributeNS(W, 'w:rsidR', 'AB123456')
        para.insertBefore(authored, custom)
        save(pkg, pkg.main, doc)
        snapshot = None
        for _ in range(2):
            visual_contract(pkg, PROFILE)
            math = pkg.document.getElementsByTagNameNS(M, 'oMath')[0]
            para = math.parentNode
            self.assertEqual(tabs(para), [math.previousSibling, math.nextSibling])
            self.assertFalse(any(r.getElementsByTagNameNS(W, 'vanish') for r in tabs(para)))
            self.assertEqual([r.getAttributeNS(W, 'rsidR') for r in children(para, W, 'r')
                              if r.hasAttributeNS(W, 'rsidR')], ['AB123456', 'AA123456'])
            if snapshot is not None:
                self.assertEqual(snapshot, para.toxml())
            snapshot = para.toxml()
