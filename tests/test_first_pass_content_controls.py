"""First-pass audit and ordering controls; no real user documents."""
import io
import unittest

from docx import Document
from engine_py.fkgost.acceptance import Package, body, compare, paragraphs, visible_text
from engine_py.fkgost.autonomous import format_docx
from engine_py.fkgost.opc import W,children
from scripts.stress_matrix import PROFILE, p, table
from tests.test_r4_hardening import make


def formula(label):
    return '<w:p><m:oMath><m:r><m:t>x=y</m:t></m:r></m:oMath><w:r><w:t>'+label+'</w:t></w:r></w:p>'


class FirstPassContentControls(unittest.TestCase):
    def test_explicit_cover_line_breaks_are_equivalent_but_new_splits_are_not(self):
        prefix=p('Учебный институт')+p('Лабораторная работа')
        suffix=p('Москва, 2026')+p('Введение', '<w:outlineLvl w:val="0"/>')+p('Текст введения.')
        role='<w:p><w:r><w:t>Выполнил:</w:t><w:br/><w:t>Учебный автор</w:t></w:r></w:p>'
        expected=make(prefix+p('Выполнил:')+p('Учебный автор')+suffix)
        self.assertEqual(compare(make(prefix+role+suffix),expected)['status'],'PASS')
        self.assertEqual(compare(make(prefix+p('Выполнил: Учебный автор')+suffix),expected)['status'],'REVIEW')
        changed=make(prefix+p('Выполнил:')+p('Другой автор')+suffix)
        self.assertEqual(compare(make(prefix+role+suffix),changed)['status'],'REVIEW')

    def test_explicit_cover_role_label_can_split_without_reordering(self):
        prefix=p('Учебный институт')+p('Лабораторная работа')
        suffix=p('Москва, 2026')+p('Введение', '<w:outlineLvl w:val="0"/>')
        before=make(prefix+'<w:p><w:r><w:t>Проверил: Учебный проверяющий</w:t><w:br/>'
                           '<w:t>Исполнитель: Учебный автор</w:t></w:r></w:p>'+suffix)
        expected=make(prefix+p('Проверил:')+p('Учебный проверяющий')+p('Исполнитель:')+p('Учебный автор')+suffix)
        wrong=make(prefix+p('Исполнитель:')+p('Учебный автор')+p('Проверил:')+p('Учебный проверяющий')+suffix)
        self.assertEqual(compare(before,expected)['status'],'PASS')
        self.assertEqual(compare(before,wrong)['status'],'REVIEW')

    def test_only_exact_embedded_chart_title_can_be_reused_in_caption(self):
        from tests.synthetic import parts,sample
        from tests.test_opc import replace
        original=sample()
        chart='word/charts/chart1.xml'
        tag=('<c:title><c:tx><c:rich xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
             '<a:p><a:r><a:t>Измеренная кривая</a:t></a:r></a:p></c:rich></c:tx></c:title>').encode()
        xml=parts(io.BytesIO(original))[chart].replace(b'<c:chart>',b'<c:chart>'+tag,1)
        source=replace(original,{chart:xml})
        result=format_docx(source,PROFILE)['bytes']
        path='word/document.xml'
        data=parts(io.BytesIO(result))[path]
        self.assertIn('Измеренная кривая'.encode(),data)
        disputed=lambda result: [x for x in compare(source,result)['issues'] if x['code']=='output_tokens_added_or_rewritten']
        self.assertFalse(any('измеренная' in x.get('examples',[]) for x in disputed(result)))
        mutated=replace(result,{path:data.replace('Измеренная кривая'.encode(),'Добавлено недостоверное'.encode(),1)})
        self.assertTrue(any('недостоверное' in x.get('examples',[]) for x in disputed(mutated)))

    def test_missing_table_title_is_not_inferred_from_section_topic(self):
        marked='<w:outlineLvl w:val="0"/>'
        source=make(p('Определение давления',marked)+p('Данные калибровки датчика.')+
                    table([['Канал','Поправка'],['A','0,20']]))
        result=format_docx(source,PROFILE)
        texts=[visible_text(n) for n in children(body(Package(result['bytes'])),W,'p')]
        labels=[s for s in texts if s.startswith('Таблица ')]
        self.assertEqual(len(labels),1)
        self.assertIn('Расчётные данные',labels[0])
        self.assertNotIn('Результаты расчёта давления',labels[0])
        self.assertIn('table_caption_generated_review_title',result['warnings'])

    def test_literal_heading_number_is_never_silently_discarded(self):
        marked='<w:outlineLvl w:val="0"/>'
        original=make(p('7. Результаты',marked))
        for replacement in ('8. Результаты','Результаты'):
            outcome=compare(original,make(p(replacement,marked)))
            self.assertEqual(outcome['status'],'REVIEW')
            self.assertIn('heading_identifier_changed',[i['code'] for i in outcome['issues']])

    def test_identical_literal_heading_number_does_not_count_as_a_loss(self):
        marked='<w:outlineLvl w:val="0"/><w:numPr><w:numId w:val="0"/></w:numPr>'
        original=make(p('7) Результаты'))
        output=make(p('7. Результаты',marked))
        self.assertEqual(compare(original,output)['status'],'PASS')

    def test_equivalent_label_on_same_formula_remains_content_equal(self):
        for label in ('[2]', '№2', '2.', '2)', '(2)', 'форм. 2'):
            with self.subTest(label=label):
                self.assertEqual(compare(make(formula(label)),make(formula('(2)')))['status'],'PASS')

    def test_formula_label_change_and_adjacent_plain_label_are_detected(self):
        for changed in ('(3)', ''):
            audit=compare(make(formula('(2)')),make(formula(changed)))
            self.assertEqual(audit['status'],'REVIEW')
            self.assertIn('equation_label_changed',[i['code'] for i in audit['issues']])
        audit=compare(make(formula('(2)')+p('№5')),make(formula('(2)')))
        self.assertIn('source_tokens_missing_or_rewritten',[i['code'] for i in audit['issues']])

    def test_toc_adjacent_note_keeps_its_position_and_words(self):
        d=Document()
        d.add_paragraph('Учебный институт')
        d.add_paragraph('Расчётная работа')
        d.add_paragraph('Тема')
        d.add_paragraph('Москва, 2026')
        d.add_page_break()
        for row in ('Содержание','Введение ........ 3','1. Модель ........ 4',
                    'Примечание: расчёт приведён для учебного условного объекта. Оглавление набрано вручную.'):
            d.add_paragraph(row)
        d.add_heading('Введение',1)
        d.add_paragraph('Текст введения.')
        d.add_heading('1. Модель',1)
        d.add_paragraph('Текст модели.')
        out=io.BytesIO()
        d.save(out)
        result=format_docx(out.getvalue(),PROFILE)
        texts=[visible_text(n).strip() for n in children(body(Package(result['bytes'])),W,'p')]
        note='Примечание: расчёт приведён для учебного условного объекта. Оглавление набрано вручную.'
        self.assertEqual(texts.count(note),1)
        self.assertLess(texts.index(note),texts.index('Введение'))
