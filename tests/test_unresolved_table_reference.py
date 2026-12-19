"""A missing cross-reference must not gain an invented target on resubmission."""
import unittest

from engine_py.fkgost.acceptance import compare, repeat_signature, tables
from engine_py.fkgost.fields import field_instructions
from engine_py.fkgost.opc import Package, W
from engine_py.fkgost.references import map_references, public_links
from engine_py.fkgost.web_export import format_site_docx
from tests.test_comparison_table_caption import PROFILE, captions, make, p, table, text


def numbers(data):
    return [text(n).split()[1] for n in captions(data)]


def table_refs(data):
    return [i for i in field_instructions(Package(data).document)
            if i.strip().startswith('REF fk_FKTable_')]


def grid():
    return table([['Время'], ['60']])


class UnresolvedTableReference(unittest.TestCase):
    def assert_unresolved(self, xml, expected, *, references=True):
        source=make(xml)
        options={'references': references}
        one=format_site_docx(source, PROFILE, options)
        two=format_site_docx(one['bytes'], PROFILE)
        self.assertEqual(repeat_signature(one['bytes']), repeat_signature(two['bytes']))
        for i, result in enumerate((one, two)):
            data=result['bytes']
            self.assertEqual(numbers(data), expected)
            self.assertFalse(table_refs(data))
            self.assertEqual(tables(Package(source)), tables(Package(data)))
            self.assertEqual(compare(source, data)['status'], 'REVIEW')
            if i or references:
                self.assertIn('ambiguous_references_preserved', result['warnings'])
            self.assertTrue(any('table_title_unconfirmed:' in w for w in result['warnings']))

    def test_unmatched_citation_never_matches_generated_caption(self):
        for citation in ('См. таблицу 1.', 'В таблице (1) дана погрешность.',
                         'Номер таблицы 01 приведён в приложении.'):
            with self.subTest(citation=citation):
                self.assert_unresolved(p(citation)+grid(), ['2'])

    def test_reserve_all_and_only_cited_numbers_even_with_existing_title(self):
        self.assert_unresolved(p('См. таблицу 2, а также таблицу 4 и таблицу 99999.')+
                               p('Таблица 1 – Измерения')+grid()+p('Опыт.')+grid()+
                               p('Сравнение.')+grid(), ['1','3','5'])

    def test_disabling_references_does_not_seed_one_on_reupload(self):
        self.assert_unresolved(p('См. таблицу 1.')+grid(), ['2'], references=False)

    def test_confirmed_title_and_reference_still_renumber_together(self):
        source=make(p('См. таблицу 7.')+p('Таблица 7 – Измерения')+grid()+p('Второй опыт.')+grid())
        one=format_site_docx(source, PROFILE)
        self.assertEqual(numbers(one['bytes']), ['1','2'])
        self.assertEqual(len(table_refs(one['bytes'])), 1)
        self.assertNotIn('ambiguous_references_preserved', one['warnings'])
        self.assertIn('См. таблицу 1.', text(Package(one['bytes']).document))

    def test_other_kinds_and_appendix_numbers_do_not_reserve_plain_labels(self):
        source=make(p('См. рисунок 1, формулу (1) и таблицу А.1.')+grid())
        one=format_site_docx(source, PROFILE)
        self.assertEqual(numbers(one['bytes']), ['1'])
        self.assertFalse(table_refs(one['bytes']))

    def test_past_output_with_a_matching_blank_title_does_not_authorize_ref(self):
        for label in ('Таблица 1 – [Название таблицы]', 'Таблица 1 - [Название таблицы]'):
            with self.subTest(label=label):
                source=make(p('См. таблицу 1.')+p(label)+grid())
                self.assertEqual(public_links(map_references(Package(source)))[0]['state'], 'review')
                self.assert_unresolved(p('См. таблицу 1.')+p(label)+grid(), ['1'])

    def test_duplicate_existing_ids_never_supply_proof_or_lose_their_number(self):
        source=make(p('См. таблицу 1.')+p('Таблица 1 – Опыт А')+grid()
                    +p('Таблица 1 – Опыт Б')+grid()+p('Третий опыт.')+grid())
        for _ in range(2):
            result=format_site_docx(source, PROFILE)
            source=result['bytes']
            self.assertEqual(numbers(source), ['1','1','2'])
            self.assertFalse(table_refs(source))
            self.assertIn('ambiguous_references_preserved', result['warnings'])

    def test_matching_real_title_with_brackets_is_not_a_placeholder(self):
        source=make(p('См. таблицу 7.')+p('Таблица 7 – [Название таблицы] в интерфейсе')+grid())
        self.assertEqual(public_links(map_references(Package(source)))[0]['state'], 'mapped')
        result=format_site_docx(source, PROFILE)
        self.assertEqual(numbers(result['bytes']), ['1'])
        self.assertEqual(len(table_refs(result['bytes'])), 1)
        self.assertNotIn('ambiguous_references_preserved', result['warnings'])

    def test_native_author_reference_survives_alongside_unverified_placeholder(self):
        # Even if the source has one unsupported or unresolved link, never
        # discard, renumber or retarget another author's existing Word field.
        instruction = r' REF AuthorTable7 \h '
        citation = ('<w:p><w:r><w:t xml:space="preserve">См. таблицу </w:t></w:r>'
                    '<w:r><w:fldChar w:fldCharType="begin"/></w:r>'
                    '<w:r><w:instrText xml:space="preserve">'+instruction+'</w:instrText></w:r>'
                    '<w:r><w:fldChar w:fldCharType="separate"/></w:r>'
                    '<w:r><w:t>7</w:t></w:r><w:r><w:fldChar w:fldCharType="end"/></w:r>'
                    '<w:r><w:t>.</w:t></w:r></w:p>')
        authored = ('<w:p><w:r><w:t xml:space="preserve">Таблица </w:t></w:r>'
                    '<w:bookmarkStart w:id="18" w:name="AuthorTable7"/>'
                    '<w:r><w:t>7</w:t></w:r><w:bookmarkEnd w:id="18"/>'
                    '<w:r><w:t xml:space="preserve"> – Точный замер</w:t></w:r></w:p>')
        source = make(citation + authored + grid() + p('См. таблицу 1.')
                      + p('Таблица 1 – [Название таблицы]') + grid())
        data = source
        for _ in range(2):
            result = format_site_docx(data, PROFILE)
            data = result['bytes']
            doc = Package(data).document
            instructions = [c for c in field_instructions(doc) if c.strip().startswith('REF ')]
            self.assertEqual(instructions, [instruction])
            self.assertIn('См. таблицу 7.', text(doc))
            self.assertIn('См. таблицу 1.', text(doc))
            self.assertEqual(numbers(data), ['7','1'])
            self.assertEqual(tables(Package(source)), tables(Package(data)))
            self.assertEqual(compare(source, data)['status'], 'REVIEW')
            self.assertIn('ambiguous_references_preserved', result['warnings'])
            starts = [n for n in doc.getElementsByTagNameNS(W, 'bookmarkStart')
                      if n.getAttributeNS(W, 'name') == 'AuthorTable7']
            self.assertEqual([n.getAttributeNS(W, 'id') for n in starts], ['18'])
            self.assertEqual(text(starts[0].nextSibling), '7')
            end = starts[0].nextSibling.nextSibling
            self.assertEqual((end.localName, end.getAttributeNS(W, 'id')), ('bookmarkEnd', '18'))

    def test_reserved_boundary_wraps_only_to_unused_plain_numbers(self):
        self.assert_unresolved(p('См. таблицу 99999, таблицу 1 и таблицу 3.')
                               + p('Таблица 2 – Датчик') + grid()
                               + p('Таблица 99998 – Опыт') + grid()
                               + p('Запись.') + grid() + p('Конец.') + grid(),
                               ['2', '99998', '4', '5'])
        self.assert_unresolved(p('См. таблицу 1.') + p('Таблица 99999 – Итоги')
                               + grid() + p('Запись.') + grid(), ['99999','2'])

    def test_full_range_does_not_invent_an_id_or_duplicate_marker(self):
        # Exercise the production allocator with all 99,999 valid IDs already
        # cited, without asking Word to lay out a 1.5-million-character line.
        from engine_py.fkgost.objects import add_missing_table_captions
        from engine_py.fkgost.references import Reference
        from engine_py.fkgost.styles import apply_styles
        from engine_py.fkgost.objects import apply_objects
        original=make(p('См. таблицу 1.')+grid())
        pkg=Package(original)
        ids=apply_styles(pkg, PROFILE)
        apply_objects(pkg, PROFILE, ids)
        refs=[Reference(None, 'table', str(n), 0, 0, 0, 0) for n in range(1,100000)]
        add_missing_table_captions(pkg,ids,([],refs,set()),placeholders=True)
        data=pkg.write()
        for _ in range(2):
            self.assertFalse(captions(data))
            self.assertEqual(text(Package(data).document).count('[Название таблицы]'), 1)
            self.assertEqual(tables(Package(original)), tables(Package(data)))
            self.assertFalse(table_refs(data))
            audit=compare(data,data)
            self.assertEqual(audit['status'], 'REVIEW')
            self.assertIn('table_caption_missing',[x['code'] for x in audit['issues']])
            data=format_site_docx(data, PROFILE)['bytes']
