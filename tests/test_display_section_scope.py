"""Separate Word section boundaries from genuine same-chapter evidence."""
import unittest
from engine_py.fkgost.analyze import analyze
from scripts.stress_matrix import p, table
from tests.test_r4_hardening import make


def display(s):
    return ('<w:p><w:pPr><w:jc w:val="center"/></w:pPr>'
            f'<w:r><w:rPr><w:b/></w:rPr><w:t>{s}</w:t></w:r></w:p>')


def item(n, extra=''):
    return p('Выполнить расчёт.', f'<w:numPr><w:numId w:val="{n}"/></w:numPr>{extra}')


def chapter(label='Раздел расчётов'):
    return p(label, '<w:outlineLvl w:val="0"/>')


def labels(text):
    blocks = analyze(make(text))['blocks']
    return [(b['kind'], b['level']) for b in blocks if b['preview'].startswith('Метод ')]


A, B = display('Метод первый'), display('Метод второй')
H, C = ('heading', 2), ('candidate_heading', None)


class DisplaySectionScope(unittest.TestCase):
    def test_same_section_repeated_evidence_is_preserved(self):
        self.assertEqual(labels(chapter()+A+p('')+item(4)+B+item(5,'<w:sectPr/>')), [H, H])

    def test_no_group_through_blank_or_attached_section_end(self):
        for earlier in (item(4)+p('', '<w:sectPr/>'), item(4,'<w:sectPr/>')):
            with self.subTest(earlier=earlier):
                self.assertEqual(labels(chapter()+A+earlier+B+item(5)), [C, C])

    def test_no_association_across_boundary_within_evidence(self):
        for boundary in (p('', '<w:sectPr/>'), '<w:p><w:r><w:br w:type="page"/></w:r></w:p>'):
            with self.subTest(boundary=boundary):
                self.assertEqual(labels(chapter()+A+boundary+item(4)+B+item(5)), [C, C])
        caption1 = p('Таблица 1 – Параметры', '<w:sectPr/>')
        caption2 = p('Таблица 2 – Параметры')
        self.assertEqual(labels(chapter()+A+caption1+table([['x']])+B+caption2+table([['y']])), [C, C])

    def test_next_chapter_can_establish_its_own_pattern(self):
        doc = chapter()+A+item(4,'<w:sectPr/>')+chapter('Новый раздел')+A+item(5)+B+item(6)
        self.assertEqual(labels(doc), [C, H, H])
