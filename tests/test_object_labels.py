"""Ambiguous labels remain intact; a REVIEW is not an export failure."""
from base64 import b64decode
from io import BytesIO
import json
from pathlib import Path
from unittest import TestCase

from docx import Document
from docx.oxml import OxmlElement
from docx.shared import Mm

from engine_py.fkgost.web_export import format_site_docx

PROFILE = json.loads((Path(__file__).resolve().parents[1] / 'profiles/default.json').read_text())


def export(doc):
    payload = BytesIO()
    doc.save(payload)
    result = format_site_docx(payload.getvalue(), PROFILE)
    return Document(BytesIO(result['bytes'])), result['independent_acceptance']


def picture(doc):
    stream = BytesIO(b64decode('iVBORw0KGgoAAAANSUhEUgAAACAAAAAYCAIAAAAUMWhjAAAAJklEQVR4nO3NMQEAAAjDMMC/52ECvlRA00nqs3m9AwAAAAAAAJy1C7oDLV5LB/0AAAAASUVORK5CYII='))
    doc.add_picture(stream, width=Mm(36))


def equation(doc, label, content='x=1'):
    p = doc.add_paragraph()
    math = OxmlElement('m:oMath')
    run = OxmlElement('m:r')
    value = OxmlElement('m:t')
    value.text = content
    run.append(value)
    math.append(run)
    p._p.append(math)
    p.add_run(label)


class ObjectLabels(TestCase):
    def test_duplicates_are_explicit_and_preserved(self):
        doc = Document()
        doc.add_heading('Введение', 1)
        doc.add_paragraph('См. рисунок 5 и формулу (4).')
        for title in ('Первый график', 'Второй график'):
            picture(doc)
            doc.add_paragraph('Рисунок 5 – ' + title)
        equation(doc, '(4)')
        equation(doc, '(4)', 'y=2')
        result, audit = export(doc)
        self.assertEqual(audit['status'], 'REVIEW')
        labels = {i['code']: i.get('numbers') for i in audit['issues']}
        self.assertEqual(labels['duplicate_figure_number'], ['5'])
        self.assertEqual(labels['duplicate_equation_number'], ['4'])
        visible = [p.text.strip() for p in result.paragraphs]
        self.assertEqual(sum(t.startswith('Рисунок 5 – ') for t in visible), 2)
        self.assertEqual(visible.count('(4)'), 2)
        self.assertIn('См. рисунок 5 и формулу (4).', visible)

    def test_leading_reference_does_not_replace_later_caption(self):
        doc = Document()
        doc.add_heading('Введение', 1)
        sentence = 'Рисунок 1 показывает изменение расхода.'
        doc.add_paragraph(sentence)
        picture(doc)
        doc.add_paragraph('Используем измеренные значения.')
        doc.add_paragraph('Рисунок № 1 — Расчётная зависимость')
        result, audit = export(doc)
        self.assertNotEqual(audit['status'], 'FAIL')
        captions = [p for p in result.paragraphs if p.style.style_id.endswith('FKFigureCaption')]
        self.assertEqual(len(captions), 1)
        self.assertEqual(captions[0].text, 'Рисунок 1 – Расчётная зависимость')
        self.assertTrue(captions[0]._p.getprevious().xpath('.//w:drawing'))
        matches = [p for p in result.paragraphs if p.text == sentence]
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0].style.style_id, 'Normal')
        self.assertNotIn('duplicate_figure_number', [i['code'] for i in audit['issues']])

    def test_dash_in_consecutive_equations(self):
        doc = Document()
        doc.add_heading('Введение', 1)
        for label in ('(1)', '№ 2', '[3]', ' — 4', 'форм. 5'):
            equation(doc, label)
            doc.add_paragraph('Пояснение к формуле.')
        result, audit = export(doc)
        self.assertEqual([p.text.strip() for p in result.paragraphs if p._p.xpath('.//m:oMath')],
                         ['(1)', '(2)', '(3)', '(4)', '(5)'])
        self.assertFalse({'duplicate_equation_number', 'equation_label_changed',
                          'source_tokens_missing_or_rewritten'} & {i['code'] for i in audit['issues']})
        self.assertNotEqual(audit['status'], 'FAIL')

    def test_ambiguous_dash_and_mathematical_minus_are_not_labels(self):
        doc = Document()
        doc.add_heading('Введение', 1)
        for raw in (' — 4', ' − 4', ' - 4'):
            equation(doc, raw)
        result, _ = export(doc)
        self.assertEqual([p.text.strip() for p in result.paragraphs if p._p.xpath('.//m:oMath')],
                         ['— 4', '− 4', '- 4'])

    def test_repeat_does_not_change_preserved_appendix_number(self):
        doc = Document()
        doc.add_heading('Введение', 1)
        picture(doc)
        doc.add_paragraph(' ').paragraph_format.page_break_before = True
        doc.add_paragraph('Рисунок 1 – Схема')
        doc.add_heading('Приложение А', 1)
        doc.add_paragraph('Зависимость представлена на рисунке 2.')
        picture(doc)
        doc.add_paragraph('Рисунок 2 – Зависимость')
        first, _ = export(doc)
        second, _ = export(first)
        for out in first, second:
            paragraphs = [p.text.strip() for p in out.paragraphs]
            self.assertIn('Рисунок 2 – Зависимость', paragraphs)
            self.assertIn('Зависимость представлена на рисунке 2.', paragraphs)
