from io import BytesIO
import json
from pathlib import Path
import unittest
from docx import Document
from engine_py.fkgost.analyze import text
from engine_py.fkgost.autonomous import _fill_cache, format_docx
from engine_py.fkgost.fields import append_field, text_run
from engine_py.fkgost.opc import W, Package, children, first
from engine_py.fkgost.word import element, value

PROFILE = json.loads((Path(__file__).resolve().parents[1] / 'profiles/default.json').read_text())

def package(doc):
    fp = BytesIO()
    doc.save(fp)
    return fp.getvalue()

class ReportReleaseRegression(unittest.TestCase):
    def test_existing_cover_uses_16pt_and_keeps_name_rows(self):
        doc = Document()
        for row in ['МИНИСТЕРСТВО НАУКИ И ВЫСШЕГО ОБРАЗОВАНИЯ', 'РОССИЙСКОЙ ФЕДЕРАЦИИ',
                    'Условный институт', 'Факультет моделей', 'Кафедра расчёта', 'Курс: Газовые сети',
                    'Лабораторная работа № 3', 'Модель трубопровода', 'Вариант 20']:
            doc.add_paragraph(row)
        doc.add_paragraph('Выполнил:\nстудент группы РГ-42-99\nТестов Д.А.\nПроверил:\nассистент кафедры расчёта\nПетров Р.А.')
        doc.add_paragraph('Москва, 2026')
        doc.add_page_break()
        doc.add_heading('Введение', 1)
        doc.add_paragraph('Синтетический контрольный текст.')
        result = Package(format_docx(package(doc), PROFILE)['bytes'])
        nodes = children(first(result.document.documentElement, W, 'body'), W, 'p')
        rows = [text(node) for node in nodes]
        i = rows.index('Выполнил:')
        self.assertEqual(rows[i:i+7], ['Выполнил:', 'студент группы РГ-42-99', 'Тестов Д.А.',
                                       'Проверил:', 'ассистент кафедры расчёта', 'Петров Р.А.', 'Москва, 2026'])
        for node in nodes[:3]:
            self.assertEqual(value(first(first(first(node, W, 'pPr'), W, 'rPr'), W, 'sz')), '32')

    def test_native_toc_numeric_hyperlink_cache(self):
        doc = Document()
        for row in ['Содержание', '', 'Текст']:
            doc.add_paragraph(row)
        result = Package(package(doc))
        toc, row, body = children(first(result.document.documentElement, W, 'body'), W, 'p')
        append_field(toc, 'TOC')
        pp = element(row, 'pPr')
        pp.appendChild(element(pp, 'pStyle', {'val': 'TOC1'}))
        row.appendChild(pp)
        for parent, items in [(row, ('Выводы', '11')), (body, ('Обычная ссылка', '11'))]:
            for label in items:
                h = element(parent, 'hyperlink', {'anchor': '_TocTest'})
                h.appendChild(text_run(h, label))
                parent.appendChild(h)
        self.assertEqual(_fill_cache(result, {'_TocTest': 12}, {}), 1)
        self.assertEqual([text(n) for n in children(row, W, 'hyperlink')], ['Выводы', '12'])
        self.assertTrue(text(body).endswith('11'))

    def test_native_toc_pageref_inside_hyperlink(self):
        doc = Document()
        for line in ('Содержание', '', '', ''):
            doc.add_paragraph(line)
        result = Package(package(doc))
        toc, row, cross_ref, protected = children(first(result.document.documentElement, W, 'body'), W, 'p')
        append_field(toc, 'TOC')
        for p, title, display in [(row, 'Выводы', '11'), (cross_ref, 'Ссылка в обычном абзаце', '11'),
                                  (protected, 'Ссылка с нечисловым результатом', 'не изменять')]:
            if p is not cross_ref:
                pp = element(p, 'pPr')
                pp.appendChild(element(pp, 'pStyle', {'val': 'TOC1'}))
                p.appendChild(pp)
            h = element(p, 'hyperlink', {'anchor': '_TocTest'})
            h.appendChild(text_run(h, title))
            r = element(h, 'r')
            r.appendChild(element(r, 'tab'))
            h.appendChild(r)
            append_field(h, r'PAGEREF _TocTest \h', display)
            p.appendChild(h)
        self.assertEqual(_fill_cache(result, {'_TocTest': 12}, PROFILE), 1)
        self.assertEqual(text(row), 'Выводы12')
        self.assertEqual(text(cross_ref), 'Ссылка в обычном абзаце11')
        self.assertEqual(text(protected), 'Ссылка с нечисловым результатомне изменять')
        self.assertEqual(_fill_cache(result, {'_TocTest': 12}, PROFILE), 0)

    def test_native_toc_pageref_end_to_end_and_repeat(self):
        from tests.test_styles import input_with_paragraphs

        source = input_with_paragraphs(
            '<w:p><w:r><w:fldChar w:fldCharType="begin"/></w:r>'
            r'<w:r><w:instrText>TOC \h</w:instrText></w:r>'
            '<w:r><w:fldChar w:fldCharType="separate"/></w:r></w:p>'
            '<w:p><w:pPr><w:pStyle w:val="TOC1"/></w:pPr>'
            '<w:hyperlink w:anchor="_Toc123"><w:r><w:t>Раздел</w:t></w:r>'
            '<w:r><w:tab/></w:r><w:r><w:fldChar w:fldCharType="begin"/></w:r>'
            r'<w:r><w:instrText>PAGEREF _Toc123 \h</w:instrText></w:r>'
            '<w:r><w:fldChar w:fldCharType="separate"/></w:r><w:r><w:t>99</w:t></w:r>'
            '<w:r><w:fldChar w:fldCharType="end"/></w:r></w:hyperlink></w:p>'
            '<w:p><w:r><w:fldChar w:fldCharType="end"/></w:r></w:p>'
            '<w:p><w:pPr><w:outlineLvl w:val="0"/><w:pageBreakBefore/></w:pPr>'
            '<w:bookmarkStart w:id="1" w:name="_Toc123"/><w:r><w:t>Раздел</w:t></w:r>'
            '<w:bookmarkEnd w:id="1"/></w:p>'
        )
        for _ in range(2):
            output = format_docx(source, PROFILE)
            source = output['bytes']
            pkg = Package(source)
            links = [h for h in pkg.document.getElementsByTagNameNS(W, 'hyperlink')
                     if value(h, 'anchor') == '_Toc123']
            self.assertEqual([text(h) for h in links], ['Раздел2'])
            self.assertEqual(output['field_update_state'], 'estimated')
