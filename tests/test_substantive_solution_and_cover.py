import unittest
from engine_py.fkgost.acceptance import Package, body, compare, heading_number_controls, paragraphs
from engine_py.fkgost.analyze import assignment_solution_roles
from engine_py.fkgost.autonomous import format_docx
from engine_py.fkgost.opc import children
from scripts.stress_matrix import PROFILE, p
from tests.test_r4_hardening import make
from tests.test_first_pass_content_controls import formula


def bold(s):
    return '<w:p><w:r><w:rPr><w:b/></w:rPr><w:t>'+s+'</w:t></w:r></w:p>'


class SolutionAndCover(unittest.TestCase):
    def test_whitespace_between_list_items_is_not_a_solution_section(self):
        src=make(bold('Задание')+p('Вычислить результат')+bold('Решение')+
                 bold('1) Первый пункт')+p('')+bold('2) Второй пункт'))
        roles=assignment_solution_roles(children(body(Package(src))))
        self.assertNotIn(3,roles)
        self.assertNotIn(5,roles)

    def test_formula_is_a_substantive_solution_step_even_without_plain_prose(self):
        src=make(bold('Задание')+p('Вычислить результат')+bold('Решение')+
                 bold('1) Первый этап')+formula('')+bold('2) Второй этап')+
                 formula('')+bold('3) Третий этап')+p('Текст результата'))
        src_pkg=Package(src)
        roles=assignment_solution_roles(children(body(src_pkg)))
        self.assertEqual([roles[i][1] for i in [3,5,7]],[2,2,2])
        out_pkg=Package(format_docx(src,PROFILE)['bytes'])
        self.assertEqual(heading_number_controls(src_pkg,out_pkg,paragraphs(src_pkg),
                                                 paragraphs(out_pkg))[2],0)

    def test_explicit_inline_assignment_retains_exact_prose(self):
        start='<w:p><w:r><w:rPr><w:b/></w:rPr><w:t>Задание.</w:t></w:r>'
        end='<w:r><w:t xml:space="preserve"> Рассчитать 7 единиц.</w:t></w:r></w:p>'
        src=make(start+end+bold('Решение')+p('Вычисление.'))
        dst=format_docx(src,PROFILE)['bytes']
        self.assertEqual(compare(src,dst)['status'],'PASS')
        edited=make(start+end.replace('7 единиц','8 единиц')+bold('Решение')+p('Вычисление.'))
        self.assertNotEqual(compare(edited,dst)['status'],'PASS')

    def test_only_exact_ministry_cover_boundary_can_split(self):
        min1='МИНИСТЕРСТВО НАУКИ И ВЫСШЕГО ОБРАЗОВАНИЯ'
        min2='РОССИЙСКОЙ ФЕДЕРАЦИИ'
        uni='ФЕДЕРАЛЬНОЕ ГОСУДАРСТВЕННОЕ УЧРЕЖДЕНИЕ'
        title='«УЧЕБНЫЙ УНИВЕРСИТЕТ»'
        tail=p('Лабораторная работа')+p('Измерения')+p('Москва, 2026')+p('Введение')
        src=make(p(' '.join([min1,min2,uni,title]))+tail)
        self.assertEqual(compare(src,make(p(min1)+p(min2)+p(uni)+p(title)+tail))['status'],'PASS')
        self.assertEqual(compare(src,make(p(min1)+p(min2)+p(title)+p(uni)+tail))['status'],'REVIEW')
        self.assertEqual(compare(src,make(p(min1)+p(min2)+p(uni)+p('«ИНОЙ УНИВЕРСИТЕТ»')+tail))['status'],'REVIEW')
