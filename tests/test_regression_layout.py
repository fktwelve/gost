"""Layout regressions: synthetic checks plus optional private real-report fixture."""
import os
from pathlib import Path
import unittest
from engine_py.fkgost.analyze import text
from engine_py.fkgost.opc import Package, W, WP, children, first
from engine_py.fkgost.pipeline import analyze, format_docx
from engine_py.fkgost.word import value
from engine_py.fkgost.objects import rounded_table_number
from scripts.word_pages import continue_tables
from tests.test_styles import PROFILE, input_with_paragraphs


class RegressionTests(unittest.TestCase):
    def test_direct_outline_and_bold_list_headings(self):
        source = input_with_paragraphs('''
<w:p><w:pPr><w:outlineLvl w:val="0"/><w:numPr><w:numId w:val="7"/></w:numPr></w:pPr><w:r><w:t>Основной раздел</w:t></w:r></w:p>
<w:p><w:pPr><w:jc w:val="both"/></w:pPr><w:r><w:rPr><w:b/></w:rPr><w:t>Метод расчёта</w:t></w:r></w:p>
<w:p><w:pPr><w:numPr><w:numId w:val="9"/></w:numPr></w:pPr><w:r><w:t>Вычислить значение.</w:t></w:r></w:p>
<w:p><w:r><w:t>Приложение</w:t></w:r></w:p>''')
        a = analyze(source, PROFILE)
        self.assertEqual([(b['kind'], b['level']) for b in a['blocks'][:4]], [('heading', 1), ('heading', 2), ('list', None), ('appendix', 1)])
        d = Package(format_docx(source, PROFILE)['bytes']).document
        for label in ('Основной раздел', 'Метод расчёта', 'Приложение'):
            heading = next(p for p in d.getElementsByTagNameNS(W, 'p') if text(p) == label and value(first(first(p, W, 'pPr'), W, 'outlineLvl')) in {'0', '1'})
            props = first(heading, W, 'pPr')
            self.assertEqual(value(first(props, W, 'jc')), 'center')
            self.assertEqual(value(first(props, W, 'ind'), 'firstLine'), '0')

    def test_rebuild_structured_toc(self):
        source = input_with_paragraphs('''
<w:p><w:r><w:t>Содержание</w:t></w:r></w:p>
<w:sdt><w:sdtContent><w:p><w:r><w:fldChar w:fldCharType="begin"/></w:r><w:r><w:instrText>TOC \\o "1-2" \\h</w:instrText></w:r><w:r><w:fldChar w:fldCharType="separate"/></w:r><w:hyperlink w:anchor="_Toc1"><w:r><w:t>Старое название</w:t></w:r><w:r><w:fldChar w:fldCharType="begin"/></w:r><w:r><w:instrText>PAGEREF _Toc1 \\h</w:instrText></w:r><w:r><w:fldChar w:fldCharType="separate"/></w:r><w:r><w:t>9</w:t></w:r><w:r><w:fldChar w:fldCharType="end"/></w:r></w:hyperlink><w:r><w:fldChar w:fldCharType="end"/></w:r></w:p></w:sdtContent></w:sdt>
<w:p/><w:p/><w:p><w:pPr><w:outlineLvl w:val="0"/></w:pPr><w:bookmarkStart w:id="1" w:name="_Toc1"/><w:r><w:t>Новый раздел</w:t></w:r><w:bookmarkEnd w:id="1"/></w:p>
<w:p><w:pPr><w:outlineLvl w:val="1"/></w:pPr><w:r><w:t>Подраздел</w:t></w:r></w:p>''')
        result = format_docx(source, PROFILE)
        d = Package(result['bytes']).document
        self.assertEqual(result['audit']['status'], 'PASS')
        self.assertEqual([text(x) for x in d.getElementsByTagNameNS(W, 'hyperlink') if value(x, 'anchor').startswith('fk_toc_')], ['1. Новый раздел', '1.1. Подраздел'])
        self.assertNotIn('Старое название', text(d))
        self.assertEqual(format_docx(result['bytes'], PROFILE)['audit']['status'], 'PASS')

    def test_continuation_does_not_invent_caption_or_duplicate_data(self):
        # One explicit header, two data rows. A continuation repeats only the header.
        source = input_with_paragraphs('''<w:p><w:r><w:t>Таблица 7 - Проверка</w:t></w:r></w:p>
<w:tbl><w:tr><w:trPr><w:tblHeader/></w:trPr><w:tc><w:p><w:r><w:t>Шапка</w:t></w:r></w:p></w:tc></w:tr>
<w:tr><w:tc><w:p><w:r><w:t>12</w:t></w:r></w:p></w:tc></w:tr><w:tr><w:tc><w:p><w:r><w:t>13</w:t></w:r></w:p></w:tc></w:tr></w:tbl>''')
        p = Package(source); b = first(p.document.documentElement, W, 'body'); t = children(b, W, 'tbl')[0]; rows = children(t, W, 'tr')
        self.assertTrue(continue_tables(b, [(t, rows, {0:'a',1:'b',2:'c'})], {'a':'1','b':'1','c':'2'}))
        self.assertEqual([text(x) for x in children(b, W, 'tbl')[:2]], ['Шапка12', 'Шапка13'])
        self.assertIn('Продолжение таблицы 7', text(b))
        p = Package(source); b = first(p.document.documentElement, W, 'body'); b.removeChild(children(b, W, 'p')[0]); t = children(b, W, 'tbl')[0]
        self.assertFalse(continue_tables(b, [(t, children(t, W, 'tr'), {0:'a',1:'b',2:'c'})], {'a':'1','b':'1','c':'2'}))

    @unittest.skipUnless(os.environ.get('FKGOST_REGRESSION_DOCX'), 'private report fixture not supplied')
    def test_real_report(self):
        data = Path(os.environ['FKGOST_REGRESSION_DOCX']).read_bytes()
        a = analyze(data, PROFILE)
        self.assertEqual(sum(b['kind']=='heading' and b['level']==1 for b in a['blocks']), 3)
        self.assertEqual(sum(b['kind']=='heading' and b['level']==2 for b in a['blocks']), 12)
        result = format_docx(data, PROFILE)
        self.assertEqual(result['audit']['status'], 'PASS')
        old, new = Package(data), Package(result['bytes'])
        self.assertEqual({k:v for k,v in old.parts.items() if '/media/' in k}, {k:v for k,v in new.parts.items() if '/media/' in k})
        self.assertEqual(len(new.document.getElementsByTagNameNS(WP, 'extent')), 13)
        first_photo = new.document.getElementsByTagNameNS(WP, 'extent')[0]
        self.assertLessEqual(int(first_photo.getAttribute('cy')), 8200000)
        links = [text(x) for x in new.document.getElementsByTagNameNS(W, 'hyperlink') if value(x, 'anchor').startswith('fk_toc_')]
        self.assertEqual(len(links), 18)
        self.assertIn('2. Алгоритм расчета', links)
        self.assertIn('3. Определение коэффициента сверхсжимаемости', links)
        cell_texts = [text(x) for x in new.document.getElementsByTagNameNS(W, 'tc')]
        for number in ('0,00975', '0,0206', '0,0445', '-0,0821', '0,000899'):
            self.assertIn(number, cell_texts)
