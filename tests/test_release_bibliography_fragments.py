"""Bibliography fragments and exact source labels must survive repeated formatting."""
import unittest
from engine_py.fkgost.autonomous import format_docx
from engine_py.fkgost.acceptance import compare,repeat_signature
from engine_py.fkgost.bibliography import locate_entries
from engine_py.fkgost.opc import Package,W,children,first
from engine_py.fkgost.analyze import text
from engine_py.fkgost.word import value
from tests.test_r4_hardening import make
from scripts.stress_matrix import p,PROFILE


class BibliographyFragments(unittest.TestCase):
    def test_fragment_does_not_end_bibliography_or_become_entry(self):
        src=make(p('Введение')+p('Текст исследования.')+p('Список источников')+
                 p('1. Учебное издание имени А.')+p('Б. Автора, 2025.')+
                 p('2. Второй источник, 2026.')+p('3. ГОСТ 1234–2020.')+
                 p('Приложение А')+p('Отдельное пояснение.'))
        first_pass=format_docx(src,PROFILE)['bytes']
        second_pass=format_docx(first_pass,PROFILE)['bytes']
        for raw in (first_pass,second_pass):
            pkg=Package(raw); entries=list(locate_entries(pkg).values())
            self.assertEqual([text(n) for n in entries],['Учебное издание имени А.','Второй источник, 2026.','ГОСТ 1234–2020.'])
            self.assertEqual(len({value(first(first(first(n,W,'pPr'),W,'numPr'),W,'numId')) for n in entries}),1)
            self.assertTrue(all(value(first(first(first(n,W,'pPr'),W,'numPr'),W,'numId')) not in ('','0') for n in entries))
            fragment=next(n for n in pkg.document.getElementsByTagNameNS(W,'p') if text(n)=='Б. Автора, 2025.')
            self.assertIn(value(first(first(first(fragment,W,'pPr'),W,'numPr'),W,'numId')),('','0'))
        self.assertEqual(repeat_signature(first_pass),repeat_signature(second_pass))
        self.assertEqual(compare(src,first_pass)['status'],'PASS',compare(src,first_pass))
        self.assertEqual(compare(first_pass,second_pass)['status'],'PASS')

    def test_missing_source_after_fragment_detected(self):
        src=make(p('Список литературы')+p('1. Первая запись')+p('Продолжение первой записи')+p('2. Вторая запись'))
        dst=make(p('Список литературы')+p('1. Первая запись')+p('Продолжение первой записи'))
        self.assertNotEqual(compare(src,dst)['status'],'PASS')
