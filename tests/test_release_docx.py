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
