"""Automatic editable cover: exact placeholders, no replacing submitted title."""
from unittest import TestCase

from engine_py.fkgost.acceptance import Package, body, compare, tables
from engine_py.fkgost.analyze import visible_text
from engine_py.fkgost.autonomous import analyze, format_docx
from engine_py.fkgost.opc import W,children
from engine_py.fkgost.title import blank_title_prefix, UNIVERSITY
from scripts.stress_matrix import PROFILE, p, table
from tests.test_r4_hardening import make
from tests.test_opc import replace


def rendered(source):
    return format_docx(source,PROFILE,{'blank_title':True})


class BlankTitleTemplate(TestCase):
    def test_exact_placeholders_and_repeat_without_a_second_cover(self):
        src=make(p('Введение', '<w:outlineLvl w:val="0"/>')+p('Исходное значение 196,980.'))
        dst=rendered(src)
        pkg=Package(dst['bytes'])
        self.assertIsNotNone(blank_title_prefix(body(pkg)))
        self.assertEqual(analyze(src,PROFILE)['cover_state'],'absent')
        self.assertEqual(analyze(dst['bytes'],PROFILE)['cover_state'],'present')
        self.assertEqual(dst['independent_acceptance']['status'],'PASS',dst['independent_acceptance'])
        self.assertIn('blank_title_template_added',dst['warnings'])
        repeat=rendered(dst['bytes'])
        self.assertNotIn('blank_title_template_added',repeat['warnings'])
        for output in (dst['bytes'],repeat['bytes']):
            lines=[visible_text(n) for n in children(body(Package(output)),W,'p')]
            for line in ('[Тема работы]','Вариант: [номер варианта]','[ФИО студента]','[Должность и учёная степень]','[ФИО проверяющего]','Москва, [год]','Исходное значение 196,980.'):
                self.assertEqual(lines.count(line),1)

    def test_custom_source_cover_is_never_replaced_or_duplicated(self):
        src=make(p('УЧЕБНЫЙ УНИВЕРСИТЕТ')+p('Лабораторная работа')+p('Выполнил: Учебный Автор')+
                 p('Москва, 2019')+p('Введение', '<w:outlineLvl w:val="0"/>')+p('Исходный текст.'))
        dst=rendered(src)
        lines=[visible_text(n) for n in children(body(Package(dst['bytes'])),W,'p')]
        self.assertEqual(analyze(src,PROFILE)['cover_state'],'present')
        self.assertEqual(lines.count('Москва, 2019'),1)
        self.assertNotIn('Москва, [год]',lines)
        self.assertIn('Учебный Автор',lines)

    def test_unusual_academic_cover_is_left_without_a_second_title(self):
        src=make(p('Институт прикладных измерений')+p('Лабораторная работа № 4')+
                 p('Выполнил: Учебный Автор')+p('Казань, 2022')+
                 p('Введение','<w:outlineLvl w:val="0"/>'))
        self.assertEqual(analyze(src,PROFILE)['cover_state'],'uncertain')
        dst=rendered(src)
        self.assertIn('source_cover_ambiguous',dst['warnings'])
        self.assertIn('Казань, 2022',visible_text(Package(dst['bytes']).document))
        self.assertIsNone(blank_title_prefix(body(Package(dst['bytes']))))

    def test_only_exact_template_is_authorized_and_table_values_are_unchanged(self):
        src=make(p('Таблица 1 – Измерения')+table([['Температура'],['196,980']]))
        dst=rendered(src)['bytes']
        pkg=Package(dst)
        self.assertEqual(tables(Package(src)),tables(pkg))
        self.assertIsNotNone(blank_title_prefix(body(pkg)))
        mut=replace(dst,{pkg.main:pkg.parts[pkg.main].replace('[Тема работы]'.encode(),'Тема сочинена'.encode())})
        self.assertIn('output_tokens_added_or_rewritten',[x['code'] for x in compare(src,mut)['issues']])

    def test_only_ministry_and_university_are_16_on_generated_title(self):
        src=make(p('Введение', '<w:outlineLvl w:val="0"/>')+p('Исходные значения.'))
        dst=rendered(src)['bytes']
        for result in (dst,rendered(dst)['bytes']):
            self.assertTitleFonts(result,{'МИНИСТЕРСТВО НАУКИ И ВЫСШЕГО ОБРАЗОВАНИЯ','РОССИЙСКОЙ ФЕДЕРАЦИИ',
                UNIVERSITY})

    def test_existing_title_only_institution_at_16_not_course_or_topic(self):
        src=make(p('МИНИСТЕРСТВО ОБРАЗОВАНИЯ И НАУКИ')+p('УЧЕБНЫЙ УНИВЕРСИТЕТ')+
                 p('Кафедра образовательных систем')+p('Лабораторная работа № 4')+
                 p('«Университет и образовательное учреждение»')+
                 p('Выполнил: Учебный Автор')+p('Москва, 2019')+p('Введение','<w:outlineLvl w:val="0"/>'))
        self.assertTitleFonts(rendered(src)['bytes'],{'МИНИСТЕРСТВО ОБРАЗОВАНИЯ И НАУКИ','УЧЕБНЫЙ УНИВЕРСИТЕТ'})

    def assertTitleFonts(self,data,large):
        from engine_py.fkgost.analyze import find_cover
        from engine_py.fkgost.opc import first
        from engine_py.fkgost.word import value
        pkg=Package(data);b=body(pkg);end=find_cover(b)[0]
        seen=set()
        for par in children(b)[:end+1]:
            label=visible_text(par).strip()
            if not label:continue
            size='32' if label in large else '28'
            if size=='32':seen.add(label)
            for run in par.getElementsByTagNameNS(W,'r'):
                if not visible_text(run).strip():continue
                with self.subTest(label=label):
                    prop=first(run,W,'rPr')
                    self.assertIsNotNone(prop)
                    self.assertEqual(value(first(prop,W,'sz')),size)
                    self.assertEqual(value(first(prop,W,'szCs')),size)
                    self.assertEqual(value(first(prop,W,'rFonts'),'ascii'),'Times New Roman')
        self.assertEqual(seen,large)

    def test_site_adds_one_contents_section_on_the_first_pass(self):
        from engine_py.fkgost.acceptance import repeat_signature
        from engine_py.fkgost.web_export import format_site_docx

        def run(data, **options):
            return format_site_docx(data, PROFILE, options)['bytes']

        one = make(p('Испытания', '<w:outlineLvl w:val="0"/>')+p('Текст.'))
        first = run(one)
        second = run(first)
        self.assertIsNotNone(blank_title_prefix(body(Package(first))))
        self.assertEqual(repeat_signature(first)['toc_fields'], 1)
        self.assertEqual(repeat_signature(first),repeat_signature(second))

        # Any edited title is no longer the exact empty system template.
        pkg = Package(first)
        edited = replace(first, {pkg.main: pkg.parts[pkg.main].replace(
            'Москва, [год]'.encode(), 'Москва, 2026'.encode())})
        self.assertIsNone(blank_title_prefix(body(Package(edited))))
        self.assertEqual(repeat_signature(run(edited))['toc_fields'], 1)
        self.assertEqual(repeat_signature(run(edited,toc=False))['toc_fields'], 1)
        self.assertEqual(repeat_signature(run(one,toc=False))['toc_fields'], 0)
        self.assertEqual(repeat_signature(run(first,force_toc=True))['toc_fields'], 1)
        two = make(p('Испытания','<w:outlineLvl w:val="0"/>')+p('Текст.')+
                   p('Результаты','<w:outlineLvl w:val="0"/>')+p('Выводы исследования.'))
        with_toc = run(two)
        self.assertEqual(repeat_signature(with_toc)['toc_fields'], 1)
        self.assertEqual(repeat_signature(run(with_toc))['toc_fields'], 1)

        plain = run(make(p('Исходные значения 000421,0007.')))
        nodes = children(body(Package(plain)))
        self.assertEqual([visible_text(n) for n in nodes].count('Содержание'), 1)
        self.assertEqual(repeat_signature(plain)['toc_fields'], 1)
        self.assertEqual(repeat_signature(run(plain)), repeat_signature(plain))
