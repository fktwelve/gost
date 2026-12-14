"""Explicit numbering is evidence, not disposable decoration of a TOC label."""
import unittest
from engine_py.fkgost.normalize_input import normalize
from engine_py.fkgost.acceptance import contents_inventory, paragraphs, repeat_signature, compare
from engine_py.fkgost.autonomous import format_docx
from engine_py.fkgost.analyze import visible_text
from engine_py.fkgost.opc import Package,W
from scripts.stress_matrix import PROFILE
from tests.test_r4_hardening import make,p


def fixture(number):
    return make(p('Содержание')+p('1. Методика .... 3')+p(f'{number}. Выводы .... 9')+
                p('1. Методика')+p('Контрольное значение 4217.')+
                p('2. Выводы')+p('Результат расчёта сохранён.'))


class ManualNumberConflict(unittest.TestCase):
    def test_conflict_preserved_and_audited(self):
        src=fixture(4)
        normalized,changes=normalize(src)
        self.assertIn('manual_toc_unmatched_preserved',changes)
        self.assertTrue(any('4. выводы' in t for _,t in paragraphs(Package(src))))
        signatures=[]
        for _ in range(2):
            r=format_docx(src,PROFILE); src=r['bytes']; pkg=Package(src)
            self.assertTrue(any(visible_text(n).strip()=='4. Выводы .... 9' for n in pkg.document.getElementsByTagNameNS(W,'p')))
            self.assertFalse(pkg.document.getElementsByTagNameNS(W,'hyperlink'))
            self.assertIn('manual_contents_unverified',[x['code'] for x in r['independent_acceptance']['issues']])
            signatures.append(repeat_signature(src))
        self.assertEqual(*signatures)

    def test_exact_numbers_can_match(self):
        _,changes=normalize(fixture(2))
        self.assertIn('manual_toc_matched_to_headings',changes)
        src=fixture(2)
        for _ in range(2):
            r=format_docx(src,PROFILE);src=r['bytes'];pkg=Package(src)
            self.assertEqual(contents_inventory(pkg)[:3],([0],[],[1]))
            bookmarks={b.getAttributeNS(W,'name'):visible_text(b.parentNode).strip() for b in pkg.document.getElementsByTagNameNS(W,'bookmarkStart')}
            links={visible_text(h).strip():bookmarks.get(h.getAttributeNS(W,'anchor')) for h in pkg.document.getElementsByTagNameNS(W,'hyperlink')}
            self.assertEqual(len(links),2)
            self.assertTrue(all(target and label.endswith(target) for label,target in links.items()),links)

    def test_conflict_cannot_become_match_after_live_numbering(self):
        from docx import Document
        from io import BytesIO
        d=Document();d.add_paragraph('Содержание');d.add_paragraph('1. Методика .... 3');d.add_paragraph('4. Выводы .... 9')
        d.add_heading('1. Методика',1);d.add_paragraph('Контрольное значение 4217.')
        d.add_heading('2. Выводы',1);d.add_paragraph('Результат расчёта сохранён.')
        b=BytesIO();d.save(b);src=b.getvalue();signatures=[]
        for _ in range(2):
            r=format_docx(src,PROFILE);src=r['bytes'];pkg=Package(src)
            self.assertEqual(contents_inventory(pkg)[:3],([0],[0],[]))
            self.assertFalse(pkg.document.getElementsByTagNameNS(W,'hyperlink'))
            self.assertTrue(any('4. Выводы .... 9' in visible_text(n) for n in pkg.document.getElementsByTagNameNS(W,'p')))
            self.assertEqual(r['independent_acceptance']['status'],'REVIEW')
            signatures.append(repeat_signature(src))
        self.assertEqual(*signatures)

    def test_independent_audit_catches_discarded_conflict(self):
        src=fixture(4)
        bad=format_docx(fixture(2),PROFILE)['bytes']
        self.assertNotEqual(compare(src,bad)['status'],'PASS')
