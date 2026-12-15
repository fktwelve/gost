"""Section-scoped labels must not be interpreted as a SEQ prefix + title."""
from io import BytesIO
import unittest

from docx import Document
from engine_py.fkgost.acceptance import body, compare, repeat_signature, tables
from engine_py.fkgost.fields import field_instructions
from engine_py.fkgost.opc import Package, W, children, first
from engine_py.fkgost.word import value
from tests.test_caption_relocation_evidence import doc_picture_fixture
from tests.test_unresolved_table_reference import (
    PROFILE, captions, format_site_docx, grid, make, p, text,
)


def long_doc():
    d = Document()
    d.add_paragraph('См. таблицу 7.2.')
    label = d.add_paragraph('Таблица 7')
    label.add_run('.2')
    label.add_run(' – Давление')
    table = d.add_table(rows=75, cols=2)
    for i, row in enumerate(table.rows):
        row.cells[0].text = 'Замер ' + str(i)
        row.cells[1].text = str(i) + ',125'
    stream = BytesIO()
    d.save(stream)
    return stream.getvalue()


def lines(data):
    return [text(n) for n in children(body(Package(data)), W, 'p')]


class CompoundCaptionIdentifiers(unittest.TestCase):
    def passes(self, source, options=None):
        data = source
        for n in range(2):
            result = format_site_docx(data, PROFILE, options if not n else {})
            if n:
                self.assertEqual(repeat_signature(data), repeat_signature(result['bytes']))
            data = result['bytes']
            self.assertEqual(result['independent_acceptance']['status'], 'REVIEW')
            self.assertIn('Контроль: compound_caption_preserved', result['warnings'])
            self.assertEqual(compare(source, data)['status'], 'REVIEW')
            yield data

    def test_literal_table_numbers_and_citations_are_atomic_on_repeat(self):
        for label in ('7.2', 'А.7.2', '07.03.1', '7-2', '7а'):
            with self.subTest(label=label):
                citation = 'См. таблицу ' + label + '.'
                caption = 'Таблица ' + label + ' – Давление'
                source = make(p(citation) + p(caption) + grid())
                for data in self.passes(source):
                    self.assertIn(citation, lines(data))
                    self.assertEqual([text(n) for n in captions(data)], [caption])
                    self.assertEqual(tables(Package(source)), tables(Package(data)))
                    self.assertFalse(any(c.strip().startswith(('REF ', 'SEQ '))
                                         for c in field_instructions(Package(data).document)))
                    self.assertEqual([(text(run), value(first(first(run, W, 'rPr'), W, 'b')))
                                      for run in children(captions(data)[0], W, 'r') if text(run)],
                                     [('Таблица ' + label, '1'), (' – Давление', '0')])

    def test_number_only_caption_remains_unconfirmed_without_guessing_a_title(self):
        source = make(p('Описание опыта.') + p('Таблица 7.2') + grid())
        for data in self.passes(source, {'references': False}):
            self.assertEqual([text(n) for n in captions(data)], ['Таблица 7.2'])
            issues = compare(source, data)['issues']
            self.assertEqual([i['numbers'] for i in issues if i['code'] == 'table_title_unconfirmed'], [['7.2']])

    def test_figure_does_not_acquire_a_bogus_seq_or_lose_its_original_image(self):
        caption = 'Рисунок 4.12 – Схема'
        source = doc_picture_fixture(['На рисунке 4.12 показана схема.', (12, 14, 16), caption])
        for data in self.passes(source):
            self.assertEqual(lines(data).count(caption), 1)
            self.assertIn('На рисунке 4.12 показана схема.', lines(data))
            self.assertFalse(any('FKFigure' in c for c in field_instructions(Package(data).document)))

    def test_all_continuation_labels_use_the_full_id_and_preserve_every_row(self):
        source = long_doc()
        for data in self.passes(source):
            count = len(Package(data).document.getElementsByTagNameNS(W, 'tbl'))
            self.assertGreater(count, 1)
            self.assertIn('Таблица 7.2 – Давление', lines(data))
            self.assertEqual(lines(data).count('Продолжение таблицы 7.2'), count - 1)
            self.assertEqual(compare(source, data)['verified_headerless_continuations'], count - 1)

    def test_audit_rejects_loss_changed_prefix_and_wrong_kind(self):
        def doc(label):
            return make(p('См. таблицу 7.2.') + p(label + ' – Давление') + grid())
        source = doc('Таблица 7.2')
        for label in ('Таблица 1 – 2', 'Таблица 1.2', 'Таблица 7.3', 'Рисунок 7.2', 'Таблица 7'):
            with self.subTest(label=label):
                audit = compare(source, doc(label))
                self.assertEqual(audit['status'], 'FAIL')
                self.assertIn('caption_identifier_changed', [i['code'] for i in audit['issues']])

    def test_period_before_title_is_not_a_compound_number(self):
        source = make(p('См. таблицу 7.') + p('Таблица 7. Давление') + grid())
        result = format_site_docx(source, PROFILE)
        self.assertIn('Таблица 1 – Давление', lines(result['bytes']))
        self.assertIn('См. таблицу 1.', lines(result['bytes']))
        self.assertNotIn('Контроль: compound_caption_preserved', result['warnings'])

    def test_existing_bookmark_hyperlink_and_ref_are_preserved(self):
        for data in self.passes(linked_doc()):
            doc = Package(data).document
            self.assertIn('См. таблицу 7.2.', lines(data))
            self.assertIn('К таблице 7.2.', lines(data))
            self.assertIn('Таблица 7.2 – Давление', lines(data))
            self.assertEqual([c.strip() for c in field_instructions(doc) if c.strip().startswith('REF ')],
                             [r'REF AuthorTable72 \h'])
            links = doc.getElementsByTagNameNS(W, 'hyperlink')
            self.assertEqual([value(n, 'anchor') for n in links], ['AuthorTable72'])
            bookmark, = [n for n in doc.getElementsByTagNameNS(W, 'bookmarkStart')
                         if value(n, 'name') == 'AuthorTable72']
            self.assertEqual((value(bookmark, 'id'), text(bookmark.nextSibling)), ('18', '7.2'))
            end = bookmark.nextSibling.nextSibling
            self.assertEqual((end.localName, value(end, 'id')), ('bookmarkEnd', '18'))

    def test_no_partial_number_when_simple_and_compound_captions_coexist(self):
        source = make(p('См. таблицу 7 и таблицу 7.2.') + p('Таблица 7 – Итоги') + grid()
                      + p('Таблица 7.2 – Давление') + grid())
        for data in self.passes(source):
            self.assertIn('См. таблицу 7 и таблицу 7.2.', lines(data))
            self.assertEqual([text(n) for n in captions(data)], ['Таблица 7 – Итоги', 'Таблица 7.2 – Давление'])
            self.assertFalse(any('FKTable' in c for c in field_instructions(Package(data).document)))


def linked_doc():
    citation = ('<w:p><w:r><w:t xml:space="preserve">См. таблицу </w:t></w:r>'
                '<w:r><w:fldChar w:fldCharType="begin"/></w:r>'
                '<w:r><w:instrText xml:space="preserve"> REF AuthorTable72 \\h </w:instrText></w:r>'
                '<w:r><w:fldChar w:fldCharType="separate"/></w:r>'
                '<w:r><w:t>7.2</w:t></w:r><w:r><w:fldChar w:fldCharType="end"/></w:r>'
                '<w:r><w:t>.</w:t></w:r></w:p>')
    link = ('<w:p><w:hyperlink w:anchor="AuthorTable72">'
            '<w:r><w:t>К таблице 7.2.</w:t></w:r></w:hyperlink></w:p>')
    label = ('<w:p><w:r><w:t xml:space="preserve">Таблица </w:t></w:r>'
             '<w:bookmarkStart w:id="18" w:name="AuthorTable72"/>'
             '<w:r><w:t>7.2</w:t></w:r><w:bookmarkEnd w:id="18"/>'
             '<w:r><w:t xml:space="preserve"> – Давление</w:t></w:r></w:p>')
    return make(citation + link + label + grid())
