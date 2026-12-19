"""Generated PAGEREF result runs should already meet the repeat-pass contract."""
import unittest
from engine_py.fkgost.analyze import text
from engine_py.fkgost.autonomous import _fill_cache
from engine_py.fkgost.fields import append_field
from engine_py.fkgost.opc import Package, W, children, first
from engine_py.fkgost.web_export import format_site_docx
from engine_py.fkgost.word import ensure, value
from tests.test_auto_report_toc import fixture
from tests.test_styles import input_with_paragraphs, PROFILE


class GeneratedTocRepeat(unittest.TestCase):
    def test_six_generated_pages_match_after_reupload(self):
        first_export = format_site_docx(fixture(), PROFILE)['bytes']
        document = Package(first_export).document
        rows = [p for p in document.getElementsByTagNameNS(W, 'p')
                if any(value(h, 'anchor').startswith('fk_toc_') for h in children(p, W, 'hyperlink'))]
        self.assertEqual(len(rows), 6)
        numbers = []
        for row in rows:
            page, = [r for r in children(row, W, 'r') if text(r).isdigit()]
            numbers.append(text(page))
            for tag in ('strike', 'dstrike'):
                self.assertEqual(value(first(first(page, W, 'rPr'), W, tag)), '0')
        self.assertEqual(numbers, ['3', '4', '4', '4', '5', '6'])
        self.assertEqual(first_export, format_site_docx(first_export, PROFILE)['bytes'])

    def test_valid_cached_page_and_ordinary_reference_retain_their_own_properties(self):
        package = Package(input_with_paragraphs(
            '<w:p><w:pPr><w:pStyle w:val="TOC1"/></w:pPr><w:hyperlink w:anchor="fk_toc_7">'
            '<w:r><w:t>Раздел</w:t></w:r></w:hyperlink></w:p><w:p/>'))
        row, prose = package.document.getElementsByTagNameNS(W, 'p')[:2]
        for p in (row, prose):
            append_field(p, r'PAGEREF fk_toc_7 \h', '3')
            page, = [r for r in children(p, W, 'r') if text(r).isdigit()]
            ensure(ensure(page, 'rPr'), 'strike', {'val': 1})
        original = [n.toxml() for n in (row, prose)]
        self.assertEqual(_fill_cache(package, {'fk_toc_7': 3}, PROFILE), 0)
        self.assertEqual([n.toxml() for n in (row, prose)], original)

    def test_only_linked_generated_entries_even_with_protected_style_prefixes(self):
        for style, anchor, generated in (
            ('TOC1', 'fk_toc_4', True),
            ('FK_R6_TOC2', 'fk_toc_4', True),
            ('FK_FK_R6_TOC1', 'fk_toc_4', True),
            ('FK_R6_TOC1', 'fk_toc_5', False),
            ('Normal', 'fk_toc_4', False),
        ):
            with self.subTest(style=style, anchor=anchor):
                package = Package(input_with_paragraphs(
                    f'<w:p><w:pPr><w:pStyle w:val="{style}"/></w:pPr><w:hyperlink w:anchor="{anchor}">'
                    '<w:r><w:t>Раздел</w:t></w:r></w:hyperlink></w:p>'))
                row = package.document.getElementsByTagNameNS(W, 'p')[0]
                append_field(row, r'PAGEREF fk_toc_4 \h')
                self.assertEqual(_fill_cache(package, {'fk_toc_4': 8}, PROFILE), 1)
                page, = [r for r in children(row, W, 'r') if text(r) == '8']
                for tag in ('strike', 'dstrike'):
                    self.assertEqual(value(first(first(page, W, 'rPr'), W, tag)), '0' if generated else '')

    def test_numeric_id_needs_the_actual_paragraph_style_name(self):
        from engine_py.fkgost.word import element, rel_part
        package = Package(fixture())
        styles = package.dom(rel_part(package, 'styles')).documentElement
        body = first(package.document.documentElement, W, 'body')
        rows = []
        for i, (kind, name, protected) in enumerate((
            ('paragraph', 'Содержание 1', True),
            ('paragraph', 'TOC 2', True),
            ('paragraph', 'Обычный', False),
            ('character', 'Содержание 1', False),
        ), 1):
            ident = str(i * 10)
            style = element(styles, 'style', {'type': kind, 'styleId': ident})
            styles.appendChild(style)
            ensure(style, 'name', {'val': name})
            row = element(body, 'p')
            body.insertBefore(row, body.firstChild)
            ensure(ensure(row, 'pPr'), 'pStyle', {'val': ident})
            row.appendChild(element(row, 'hyperlink', {'anchor': 'fk_toc_7'}))
            append_field(row, r'PAGEREF fk_toc_7 \h')
            rows.append((row, protected))
        self.assertEqual(_fill_cache(package, {'fk_toc_7': 7}, PROFILE), len(rows))
        for row, protected in rows:
            page, = [r for r in children(row, W, 'r') if text(r) == '7']
            for tag in ('strike', 'dstrike'):
                self.assertEqual(value(first(first(page, W, 'rPr'), W, tag)), '0' if protected else '')
