"""Known academic cover: separate authored group with no 'студентка' on input."""
from io import BytesIO
from unittest import TestCase

from docx import Document
from docx.shared import Cm
from PIL import Image

from engine_py.fkgost.acceptance import unchanged_cover_lines
from engine_py.fkgost.analyze import find_cover, visible_text
from engine_py.fkgost.cover_contract import GUBKIN_LINES, MINISTRY_LINES
from engine_py.fkgost.opc import Package, W, children, first
from engine_py.fkgost.title import blank_title_prefix
from engine_py.fkgost.web_export import format_site_docx
from tests.test_cover_compact_gubkin import PROFILE

NAME = 'Волкова Н. В.'
GROUP = 'РГ-23-20'
REVIEWER = 'Павлова Т. Н.'


def report(person_lines=(), *, compact=True, picture=False):
    d = Document()
    if person_lines:
        institution = 'РГУ нефти и газа имени И. М. Губкина' if compact else 'Институт технических измерений'
        for line in (*MINISTRY_LINES, institution, 'Кафедра лабораторных исследований',
                     'Домашнее задание № 8', 'Результаты измерений'):
            d.add_paragraph(line)
        if picture:
            png = BytesIO()
            Image.new('RGB',(16,16),'blue').save(png,format='PNG')
            png.seek(0)
            d.add_picture(png,width=Cm(1))
        for line in (*person_lines,'Москва, 2026'):
            d.add_paragraph(line)
    d.add_heading('Введение',1)
    d.add_paragraph('Контрольное значение 0,06420 сохранено.')
    d.add_heading('Выводы',1)
    d.add_paragraph('Исходные значения.')
    handle = BytesIO()
    d.save(handle)
    return handle.getvalue()


def normalized(raw):
    result = format_site_docx(raw, PROFILE)
    package = Package(result['bytes'])
    body = first(package.document.documentElement, W, 'body')
    idx, _ = find_cover(body)
    return result, body, children(body)[:idx+1]


class CoverStudentGroup(TestCase):
    def test_existing_singular_role_with_name_then_labelled_group(self):
        for role, expected in (('Выполнила', 'студентка'), ('Выполнил', 'студент')):
            with self.subTest(role=role):
                raw = report((f'{role}: {NAME}', f'Группа {GROUP}', f'Проверила: доцент {REVIEWER}'))
                result, body, nodes = normalized(raw)
                texts = [visible_text(n) for n in nodes]
                idx = texts.index(role+':')
                self.assertEqual(texts[idx:], [role+':', f'{expected} группы {GROUP}', NAME,
                                              'Проверила:', 'доцент', REVIEWER, 'Москва, 2026'])
                self.assertEqual(result['independent_acceptance']['status'], 'PASS')
                self.assertNotIn('Группа '+GROUP, texts)
                self.assertIn('Контрольное значение 0,06420 сохранено.', visible_text(body))
                self.assertEqual(format_site_docx(result['bytes'],PROFILE)['bytes'], result['bytes'])

    def test_group_not_inferred_for_missing_unlabelled_or_ambiguous_student(self):
        for people in (
            (f'Выполнила: {NAME}', f'Проверила: {REVIEWER}'),
            (f'Выполнила: {NAME}', GROUP, f'Проверила: {REVIEWER}'),
            (f'Выполнила: {NAME}', f'Группа {GROUP}', 'Группа РГ-23-21', f'Проверила: {REVIEWER}'),
            (f'Выполнили: {NAME}', f'Группа {GROUP}', f'Проверила: {REVIEWER}'),
            (f'Выполнила: {NAME}', f'Группа {GROUP}', f'Проверила: {REVIEWER}', 'Выполнил: Серов Т. Н.'),
        ):
            with self.subTest(people=people):
                result, _, nodes = normalized(report(people))
                self.assertFalse(any('студентка группы' in visible_text(n).casefold() for n in nodes))
                cover = ' '.join(visible_text(n) for n in nodes)
                self.assertIn(NAME, cover)
                self.assertIn(REVIEWER, cover)
                self.assertNotIn('(укажи', cover.casefold())

    def test_unrelated_institution_is_not_forced_into_approved_cover(self):
        _, _, nodes = normalized(report((f'Выполнила: {NAME}', f'Группа {GROUP}', f'Проверила: {REVIEWER}'), compact=False))
        self.assertIn('Институт технических измерений', [visible_text(n) for n in nodes])
        self.assertFalse(any('студентка группы' in visible_text(n).casefold() for n in nodes))

    def test_picture_cover_does_not_reflow_people(self):
        raw = report((f'Выполнила: {NAME}', f'Группа {GROUP}', f'Проверила: {REVIEWER}'), picture=True)
        result = format_site_docx(raw, PROFILE)
        before, after = Package(raw), Package(result['bytes'])
        self.assertEqual({k:v for k,v in before.parts.items() if '/media/' in k},
                         {k:v for k,v in after.parts.items() if '/media/' in k})
        body = first(after.document.documentElement,W,'body')
        self.assertIn(f'Группа {GROUP}',visible_text(body))
        self.assertNotIn(f'студентка группы {GROUP}',visible_text(body))

    def test_edited_group_is_not_proved_as_the_same_cover(self):
        raw = report((f'Выполнила: {NAME}', f'Группа {GROUP}', f'Проверила: {REVIEWER}'))
        result, _, _ = normalized(raw)
        before, after = Package(raw), Package(result['bytes'])
        self.assertIsNotNone(unchanged_cover_lines(before,after))
        line, = [n for n in after.document.getElementsByTagNameNS(W,'t')
                 if visible_text(n.parentNode)==f'студентка группы {GROUP}']
        line.firstChild.data = f'студентка группы РГ-23-21'
        self.assertIsNone(unchanged_cover_lines(before,after))

    def test_blank_cover_keeps_existing_layout_and_exact_editable_prefix(self):
        result, body, nodes = normalized(report())
        prefix = blank_title_prefix(body)
        self.assertEqual(prefix, 19)
        self.assertEqual([visible_text(n) for n in nodes[:4]],
                         [*MINISTRY_LINES, ' '.join(GUBKIN_LINES), ''])
        self.assertEqual(format_site_docx(result['bytes'],PROFILE)['bytes'],result['bytes'])
