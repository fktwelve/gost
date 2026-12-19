"""A list-style prefix is not permission to drop the verified caption style."""
import unittest
from engine_py.fkgost.acceptance import body, compare, tables
from engine_py.fkgost.analyze import paragraph_style
from engine_py.fkgost.opc import Package, W, children, first
from engine_py.fkgost.word import value
from tests.test_unresolved_table_reference import PROFILE, format_site_docx, grid, make, p, text


def labels(data):
    return [n for n in children(body(Package(data)), W, 'p')
            if paragraph_style(n).endswith('FKTableCaption')]


def signature(node):
    pp = first(node, W, 'pPr')
    return (value(first(pp, W, 'jc')), value(first(pp, W, 'ind'), 'firstLine'),
            value(first(pp, W, 'spacing'), 'line'), value(first(pp, W, 'keepNext')))


def bold_text(node):
    return ''.join(text(r) for r in children(node, W, 'r')
                   if value(first(first(r, W, 'rPr'), W, 'b')) == '1')


def sample():
    cap = ('<w:p><w:r><w:t xml:space="preserve">4. Таблица </w:t></w:r>'
           '<w:r><w:t>II</w:t></w:r><w:r><w:t>-1 – Показания</w:t></w:r></w:p>')
    return make(p('Результаты измерений.') + cap + grid() + p('5. Таблица II-2 – Расчёт') + grid())


class PrefixedTableLabel(unittest.TestCase):
    def test_explicit_captions_before_tables_keep_properties_across_runs(self):
        source = data = sample()
        for _ in range(2):
            data = format_site_docx(data, PROFILE)['bytes']
            named = labels(data)
            self.assertEqual([text(n) for n in named], ['4. Таблица II-1 – Показания', '5. Таблица II-2 – Расчёт'])
            self.assertEqual([signature(n) for n in named], [('left', '0', '240', '1')] * 2)
            self.assertEqual([bold_text(n) for n in named], ['4. Таблица II-1', '5. Таблица II-2'])
            self.assertEqual(tables(Package(source)), tables(Package(data)))
            self.assertEqual(compare(source, data)['status'], 'PASS')

    def test_prose_or_distant_table_is_not_enough(self):
        for phrase, after in (('4. Таблица II-1 содержит результаты.', grid()),
                              ('4. Таблица II-1 – Показания', p('Независимый абзац.') + grid())):
            with self.subTest(phrase=phrase):
                src = make(p('Ввод.') + p(phrase) + after)
                data = format_site_docx(src, PROFILE)['bytes']
                node, = [x for x in children(body(Package(data)), W, 'p') if text(x) == phrase]
                self.assertEqual(signature(node)[:3], ('both', str(PROFILE['first_line_twips']), '360'))
                self.assertFalse(bold_text(node))
