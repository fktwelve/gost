"""Existing comparison labels are source text, not a licence to invent titles."""
import unittest

from engine_py.fkgost.acceptance import body, compare, repeat_signature, tables
from engine_py.fkgost.analyze import paragraph_style, text
from engine_py.fkgost.autonomous import format_docx
from engine_py.fkgost.fields import has_field
from engine_py.fkgost.opc import Package, W, children, first
from engine_py.fkgost.word import value
from scripts.stress_matrix import PROFILE, p, table
from tests.test_r4_hardening import make


def sample(title='Отличия прочности от удлинения', a='Прочность', b='Удлинение',
           *, bold=True, header=True, props='', gap=''):
    # Real-life spelling: separate plain run for the final colon.
    line = p(title, props, '<w:b/>' if bold else '').replace(
        '</w:p>', '<w:r><w:t>:</w:t></w:r></w:p>')
    grid = table([['Критерий', a, b], ['Проба А', '1,23', '0,012'], ['Проба Б', '9,87', '0,065']])
    if header:
        grid = grid.replace('<w:tr>', '<w:tr><w:trPr><w:tblHeader/></w:trPr>', 1)
    return line + gap + grid


def captions(data):
    return [n for n in children(body(Package(data)), W, 'p')
            if text(n).startswith('Таблица ')]


class ComparisonTableCaption(unittest.TestCase):
    def test_existing_label_reused_once_and_still_editable(self):
        for label, a, b in (
            ('Отличия прочности от удлинения', 'Прочность', 'Удлинение'),
            ('Сравнение нагрева и охлаждения', 'Нагрев', 'Охлаждение'),
        ):
            with self.subTest(label=label):
                source = make(sample(label, a, b))
                first_result = format_docx(source, PROFILE)
                one = first_result['bytes']
                two = format_docx(one, PROFILE)['bytes']
                for result in (one, two):
                    self.assertEqual([text(n) for n in captions(result)], ['Таблица 1 – ' + label + ':'])
                    caption = captions(result)[0]
                    self.assertTrue(has_field(caption, 'SEQ'))
                    self.assertEqual(paragraph_style(caption), 'FKTableCaption')
                    props = first(caption, W, 'pPr')
                    self.assertEqual(value(first(props, W, 'keepNext')), '1')
                    self.assertEqual(value(first(props, W, 'jc')), 'left')
                    self.assertEqual(text(body(Package(result))).count(label), 1)
                    self.assertEqual(tables(Package(source)), tables(Package(result)))
                    self.assertEqual(compare(source, result)['status'], 'PASS')
                    for run in children(caption, W, 'r'):
                        if text(run):
                            bold = value(first(first(run, W, 'rPr'), W, 'b'))
                            self.assertEqual(bold, '1' if text(run) in ('Таблица ', '1') else '0')
                self.assertEqual(compare(one, two)['status'], 'PASS')
                self.assertEqual(repeat_signature(one), repeat_signature(two))
                self.assertNotIn('table_caption_generated_review_title', first_result['warnings'])

    def test_ambiguous_intro_is_not_relabelled(self):
        base = sample()
        for case, xml in {
            'reversed': sample(a='Удлинение', b='Прочность'),
            'different': sample(b='Ускорение'),
            'duplicate': sample(a='Удлинение'),
            'paragraph': sample(bold=False),
            'ordinary intro': sample('Рассмотрим значения прочности и удлинения'),
            'missing header': sample(header=False),
            'explicitly disabled': base.replace('<w:tblHeader/>', '<w:tblHeader w:val="0"/>'),
            'not adjacent': sample(gap=p('Пояснение к таблице.')),
            'heading': sample(props='<w:outlineLvl w:val="0"/>'),
            'bookmark': base.replace('<w:p>', '<w:p><w:bookmarkStart w:id="1" w:name="X"/>', 1)
                            .replace('</w:p>', '<w:bookmarkEnd w:id="1"/></w:p>', 1),
            'competing metadata': base.replace('<w:tblPr/>', '<w:tblPr><w:tblCaption w:val="Сводка"/></w:tblPr>'),
            'split columns': base.replace('<w:tc>', '<w:tc><w:tcPr><w:vMerge w:val="restart"/></w:tcPr>', 1),
        }.items():
            with self.subTest(case=case):
                source = make(xml)
                result = format_docx(source, PROFILE)
                self.assertEqual([text(n) for n in captions(result['bytes'])], ['Таблица 1 – Расчётные данные'])
                self.assertIn('table_caption_generated_review_title', result['warnings'])
                self.assertIn('output_tokens_added_or_rewritten',
                              [i['code'] for i in compare(source, result['bytes'])['issues']])

    def test_options_and_literal_prefix(self):
        source = make(sample())
        disabled = format_docx(source, PROFILE, {'tables': False})['bytes']
        self.assertEqual(captions(disabled), [])
        self.assertIn('Отличия прочности от удлинения:', text(body(Package(disabled))))
        # References disabled: retain literal numbering, do not synthesize fields.
        literal = format_docx(source, PROFILE, {'references': False})['bytes']
        self.assertEqual([text(n) for n in captions(literal)], ['Таблица 1 – Отличия прочности от удлинения:'])
        self.assertFalse(has_field(captions(literal)[0], 'SEQ'))
        self.assertEqual(compare(source, literal)['status'], 'PASS')

    def test_normal_numbering_preserved_and_altered_label_rejected(self):
        source = make(sample() + p('Таблица 1 – Испытания') + table([['Имя'], ['А']]) + p('См. таблицу 1.'))
        result = format_docx(source, PROFILE)['bytes']
        self.assertEqual([text(n) for n in captions(result)],
                         ['Таблица 1 – Отличия прочности от удлинения:', 'Таблица 2 – Испытания'])
        self.assertIn('См. таблицу 2.', text(body(Package(result))))
        damaged = make(p('Таблица 1 – Отличия прочности от давления:') +
                       sample().split('</w:p>', 1)[1] + p('Таблица 1 – Испытания') +
                       table([['Имя'], ['А']]) + p('См. таблицу 1.'))
        self.assertIn('source_tokens_missing_or_rewritten', [i['code'] for i in compare(source, damaged)['issues']])
