"""Regression for a short academic cover with a glued numeric course."""
from io import BytesIO
import json
from pathlib import Path
from unittest import TestCase

from docx import Document

from engine_py.fkgost.acceptance import compare
from engine_py.fkgost.analyze import find_cover, visible_text
from engine_py.fkgost.cover_contract import GUBKIN_LINES, MINISTRY_LINES, _DEPARTMENT_SPLIT
from engine_py.fkgost.opc import Package, W, children, first
from engine_py.fkgost.web_export import format_site_docx
from engine_py.fkgost.word import value
PROFILE = json.loads((Path(__file__).resolve().parents[1] / "profiles" / "default.json").read_text())


class CompactGubkinCover(TestCase):
    def test_site_expands_gubkin_aliases_on_the_cover_only(self):
        for institution in ('РГУ', 'РГУНГ', 'РГУНиГ', 'Губкина', 'Губкинский университет',
                            'Университет им Губкина',
                            'РГУ нефти и газа (НИУ) имени И.М. Губкина'):
            with self.subTest(institution=institution):
                source=Document()
                for line in (institution, 'Кафедра независимых измерений', 'Отчёт',
                             'Проверка точности', 'Выполнил: Волков Н. В.', 'Москва, 2026'):
                    source.add_paragraph(line)
                source.add_heading('Введение',1)
                source.add_paragraph('В тексте РГУНГ и Губкина остаются в исходном виде.')
                raw=BytesIO();source.save(raw)
                result=format_site_docx(raw.getvalue(),PROFILE)
                output=Document(BytesIO(result['bytes']))
                self.assertEqual([p.text for p in output.paragraphs[:7]],list(MINISTRY_LINES+GUBKIN_LINES))
                self.assertEqual(result['independent_acceptance']['status'],'PASS')
                self.assertIn('В тексте РГУНГ и Губкина остаются в исходном виде.',
                              [p.text for p in output.paragraphs])
                self.assertEqual(format_site_docx(result['bytes'],PROFILE)['bytes'],result['bytes'])

    def test_site_adds_ministry_and_centers_the_authored_institution(self):
        source = Document()
        institution = 'Учебный институт технических измерений'
        for line in (institution, 'Кафедра независимых измерений', 'Отчёт',
                     'Проверка точности', 'Выполнил: Волков Н. В.', 'Москва, 2026'):
            source.add_paragraph(line)
        source.add_heading('Введение', 1)
        source.add_paragraph('Контрольное значение 0,0012300.')
        source.add_paragraph('Литература')
        source.add_paragraph('1. Справочник по измерениям. Москва, 2021.')
        raw = BytesIO()
        source.save(raw)

        result = format_site_docx(raw.getvalue(), PROFILE)
        self.assertEqual(result['independent_acceptance']['status'], 'PASS')
        package = Package(result['bytes'])
        body = first(package.document.documentElement, W, 'body')
        paragraphs = children(body, W, 'p')
        rows = [visible_text(node) for node in paragraphs]
        self.assertEqual(rows[:3], [*MINISTRY_LINES, institution])
        props = first(paragraphs[2], W, 'pPr')
        self.assertEqual(value(first(props, W, 'jc')), 'center')
        run = first(paragraphs[2], W, 'r')
        self.assertEqual(value(first(first(run, W, 'rPr'), W, 'caps')), '1')
        self.assertEqual(rows.count('Содержание'), 1)
        self.assertIn('Список литературы', rows)
        margin = first(first(body, W, 'sectPr'), W, 'pgMar')
        self.assertEqual({side: int(value(margin, side)) for side in PROFILE['margins_twips']},
                         PROFILE['margins_twips'])
        self.assertEqual(format_site_docx(result['bytes'], PROFILE)['bytes'], result['bytes'])
        self.assertIn('Выполнил:', rows)
        edited = Document(BytesIO(result['bytes']))
        author = next(paragraph for paragraph in edited.paragraphs if paragraph.text == 'Волков Н. В.')
        author.text = 'Волков Н. Г.'
        changed = BytesIO()
        edited.save(changed)
        self.assertIn('source_tokens_missing_or_rewritten',
                      [issue['code'] for issue in compare(raw.getvalue(), changed.getvalue())['issues']])

    def test_combined_ministry_and_gubkin_header_only_proves_the_exact_cover(self):
        source = Document()
        source.add_paragraph(' '.join((*MINISTRY_LINES, *GUBKIN_LINES)).replace(
            'УЧРЕЖДЕНИЕ', 'УЧРЕЖДНИЕ'))
        for line in ('Кафедра независимых измерений', 'Отчёт', 'Проверка точности',
                     'Выполнил: Волков Н. В.', 'Проверил: Павлова Т. Н.', 'Москва, 2026'):
            source.add_paragraph(line)
        source.add_heading('Введение', 1)
        source.add_paragraph('Контрольное значение 0,0012300.')
        raw = BytesIO()
        source.save(raw)

        result = format_site_docx(raw.getvalue(), PROFILE)
        self.assertEqual(result['independent_acceptance']['status'], 'PASS')
        edited = Document(BytesIO(result['bytes']))
        edited.paragraphs[-1].text = 'Контрольное значение 0,0012301.'
        changed = BytesIO()
        edited.save(changed)
        self.assertIn('source_tokens_missing_or_rewritten',
                      [issue['code'] for issue in compare(raw.getvalue(), changed.getvalue())['issues']])

    def test_numeric_course_requires_metadata_boundary(self):
        for glued in ('Кафедра независимых измерений Курс 4',
                      'Кафедра независимых измерений Курс: Измерения'):
            self.assertEqual(len(_DEPARTMENT_SPLIT.split(glued)), 2)
        for label in ('Кафедра изучает курс развития отрасли',
                      'Кафедра исследует курс 4 семестра'):
            self.assertEqual(_DEPARTMENT_SPLIT.split(label), [label])

    def test_exact_short_cover_contract(self):
        source=Document()
        for row in ('Министерство науки и высшего образования','Российской Федерации',
                    'Российский государственный университет нефти и газа','имени И. М. Губкина',' ',
                    'Факультет вычислительных моделей','Кафедра независимых измерений   Курс 4',' ',
                    'ДОМАШНЕЕ    ЗАДАНИЕ № 8','Проверка результатов','лабораторных измерений',
                    'Вариант   2','Выполнила:\tстудентка Волкова Н. В.','Группа РГ-23-20',
                    'Проверила: доцент Павлова Т. Н.','Москва  2026'):
            source.add_paragraph(row)
        source.add_heading('Введение',1)
        source.add_paragraph('Исходные значения.')
        source.add_heading('Выводы',1)
        source.add_paragraph('Измерения выполнены.')
        raw=BytesIO();source.save(raw)
        output=format_site_docx(raw.getvalue(),PROFILE)['bytes']
        pkg=Package(output); body=first(pkg.document.documentElement,W,'body')
        i,city=find_cover(body); nodes=children(body)[:i+1]
        rows=[visible_text(n) for n in nodes]
        self.assertEqual(rows,[*MINISTRY_LINES,
            *GUBKIN_LINES,'',
            'Факультет вычислительных моделей','Кафедра независимых измерений','Дисциплина: [название дисциплины]','',
            'Домашнее задание № 8','Проверка результатов лабораторных измерений','Вариант 2',
            'Выполнила:','студентка группы РГ-23-20','Волкова Н. В.','Проверила:',
            'доцент','Павлова Т. Н.','Москва, 2026'])
        for index,n in enumerate(nodes):
            pp=first(n,W,'pPr')
            self.assertEqual(value(first(pp,W,'jc')),'right' if 15<=index<=20 else 'center')
            self.assertEqual(value(first(first(pp,W,'rPr'),W,'sz')),'32' if index<7 else '28')
            self.assertEqual(value(first(pp,W,'spacing'),'line'),'240' if index in (7,11) else '360')
        self.assertEqual(format_site_docx(output,PROFILE)['bytes'],output)

    def test_calculation_task_canonical_header_and_ordinary_academic_case(self):
        source=Document()
        for row in ('МИНИСТЕРСТВО НАУКИ И ВЫСШЕГО ОБРАЗОВАНИЯ РФ',
                    'РОССИЙСКИЙ ГОСУДАРСТВЕННЫЙ УНИВЕРСИТЕТ НЕФТИ И ГАЗА',
                    '(НАЦИОНАЛЬНЫЙ ИССЛЕДОВАТЕЛЬСКИЙ УНИВЕРСИТЕТ) ИМЕНИ И.М. ГУБКИНА',
                    'ФАКУЛЬТЕТ РАЗРАБОТКИ НЕФТЯНЫХ И ГАЗОВЫХ МЕСТОРОЖДЕНИЙ',
                    'КАФЕДРА НЕФТЕГАЗОВОЙ И ПОДЗЕМНОЙ ГИДРОМЕХАНИКИ',
                    'Расчетное задание на тему:','Проверка точности',
                    'Студент группы РФ-23-09','Иванов И.И.',
                    'Проверил:','Доцент','Петров П.П.','Москва, 2026'):
            source.add_paragraph(row)
        source.add_heading('Введение',1)
        source.add_paragraph('Исходные значения.')
        source.add_heading('Выводы',1)
        source.add_paragraph('Расчёт выполнен.')
        raw=BytesIO();source.save(raw)
        result=format_site_docx(raw.getvalue(),PROFILE)
        package=Package(result['bytes']);body=first(package.document.documentElement,W,'body')
        index,_=find_cover(body);rows=[visible_text(n) for n in children(body)[:index+1]]
        self.assertEqual(rows[:7],[*MINISTRY_LINES,*GUBKIN_LINES])
        self.assertIn('Факультет разработки нефтяных и газовых месторождений',rows)
        self.assertIn('Кафедра нефтегазовой и подземной гидромеханики',rows)
        self.assertNotIn('source_tokens_missing_or_rewritten',
                         [issue['code'] for issue in result['independent_acceptance']['issues']])
        self.assertEqual(format_site_docx(result['bytes'],PROFILE)['bytes'],result['bytes'])

    def test_explicit_discipline_preserved_numeric_year_omitted_and_body_kept(self):
        for institution in ('РГУ нефти и газа (НИУ) имени И. М. Губкина','Институт технических измерений'):
            with self.subTest(institution=institution):
                source=Document()
                for row in (*MINISTRY_LINES,institution,
                            'Кафедра независимых измерений Курс обучения: IV',
                            'Курс: «Гидравлика»','Домашнее задание № 8','Проверка результатов',
                            'Выполнила: Волкова Н. В.','Проверила: Павлова Т. Н.','Москва, 2026'):
                    source.add_paragraph(row)
                source.add_heading('Введение',1)
                source.add_paragraph('Курс 4 упоминается здесь как часть исходного текста.')
                source.add_heading('Выводы',1)
                source.add_paragraph('Исходные значения.')
                raw=BytesIO();source.save(raw)
                output=format_site_docx(raw.getvalue(),PROFILE)['bytes']
                pkg=Package(output); body=first(pkg.document.documentElement,W,'body')
                index,_=find_cover(body)
                rows=[visible_text(n) for n in children(body)]
                self.assertIn('Курс: «Гидравлика»',rows[:index])
                self.assertIn('Кафедра независимых измерений',rows[:index])
                self.assertFalse(any('Курс обучения: IV' in r for r in rows[:index]))
                self.assertIn('Курс 4 упоминается здесь как часть исходного текста.',rows[index:])
                if institution.startswith('РГУ'):
                    self.assertEqual(rows[:7],[*MINISTRY_LINES,*GUBKIN_LINES])
                else:
                    self.assertEqual(rows[2],institution)
                    self.assertNotIn(GUBKIN_LINES[0],rows[:index])


class CoverLabelCase(TestCase):
    def test_site_normalizes_only_cover_labels(self):
        doc = Document()
        for line in ('РГУНГ', 'Кафедра измерений', 'ЛАБОРАТОРНАЯ РАБОТА №2',
                     'Измерение ЭДС', 'ВЫПОЛНИЛ:', 'Студент группы РФ-23-09',
                     'Петров А. А.', 'ПРОВЕРИЛ:', 'Иванов И. И.', 'Москва, 2025'):
            doc.add_paragraph(line)
        doc.add_heading('Введение', 1)
        doc.add_paragraph('ПРОВЕРИЛ: контрольная строка')
        raw = BytesIO()
        doc.save(raw)
        data = raw.getvalue()
        for _ in range(2):
            data = format_site_docx(data, PROFILE)['bytes']
            lines = [p.text for p in Document(BytesIO(data)).paragraphs]
            self.assertEqual(lines[:7], list(MINISTRY_LINES + GUBKIN_LINES))
            for expected in ('Лабораторная работа №2', 'Выполнил:', 'Проверил:',
                             'Измерение ЭДС', 'ПРОВЕРИЛ: контрольная строка'):
                self.assertIn(expected, lines)

    def test_initials_and_separate_chapters(self):
        doc = Document()
        for line in ('РГУНГ','Кафедра измерений','Отчёт','Проверка точности',
                     'Выполнил:', 'Студент группы РФ-23-09','Иванов Пётр Сергеевич',
                     'Проверила:', 'Петрова Анна Ивановна','Москва, 2025'):
            doc.add_paragraph(line)
        for label in ('1. Цель работы','2. План эксперимента'):
            doc.add_heading(label,1)
            doc.add_paragraph('Иванов Пётр Сергеевич проводит измерения.')
        stream=BytesIO()
        doc.save(stream)
        data=stream.getvalue()
        for _ in range(2):
            result=format_site_docx(data,PROFILE)
            data=result['bytes']
            out=Document(BytesIO(data))
            lines=[p.text for p in out.paragraphs]
            self.assertEqual(lines.count('Факультет: [название факультета]'),1)
            self.assertEqual(lines[8:11],['Факультет: [название факультета]','Кафедра измерений','Дисциплина: [название дисциплины]'])
            self.assertIn('Иванов П. С.',lines)
            self.assertIn('Петрова А. И.',lines)
            self.assertEqual(lines.count('Иванов Пётр Сергеевич проводит измерения.'),2)
            chapters=[p for p in out.paragraphs if p.style.style_id=='Heading1']
            self.assertEqual(len(chapters),2)
            self.assertTrue(all(p.paragraph_format.page_break_before for p in chapters))
            self.assertEqual(result['independent_acceptance']['status'],'PASS')

    def test_lab_data_caption_and_manual_breaks(self):
        doc=Document()
        for line in ('Министерство образования и науки Российской Федерации',
                     'Федеральное государственное бюджетное образовательное учреждение высшего образования',
                     '«Российский государственный университет нефти и газа (НИУ) имени И.М. Губкина»',
                     'Кафедра измерений','Отчёт','Выполнил: Иванов А. Б.','Москва, 2025'):
            doc.add_paragraph(line)
        doc.add_heading('1. Цель работы',1)
        doc.add_paragraph('1. Замерить давление.\n2. Сравнить результаты.')
        doc.add_paragraph("Проверить показания\nизмерительного прибора.")
        doc.add_heading('2. Исходные данные (Вариант №15)',1)
        table=doc.add_table(rows=2,cols=2)
        for c,v in zip(table._cells,['Скорость','110 / 70','Глубина','0.7 / 0.4']):
            c.text=v
        stream=BytesIO()
        doc.save(stream)
        data=stream.getvalue()
        for _ in range(2):
            data=format_site_docx(data,PROFILE)['bytes']
            out=Document(BytesIO(data))
            lines=[p.text for p in out.paragraphs]
            self.assertEqual(lines[:7],list(MINISTRY_LINES+GUBKIN_LINES))
            self.assertIn('Таблица 1 – Исходные данные (Вариант №15)',lines)
            self.assertEqual([c.text for c in out.tables[0]._cells],['Скорость','110 / 70','Глубина','0.7 / 0.4'])
            self.assertTrue(out.settings.element.xpath('w:compat/w:doNotExpandShiftReturn'))
            self.assertTrue(out.tables[0]._tbl.xpath('w:tblPr/w:tblCellMar/w:left[@w:w="108"]'))
