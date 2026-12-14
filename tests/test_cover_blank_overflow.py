"""Only untouched empty title gaps may be shortened to fit a long cover."""
import unittest
from engine_py.fkgost.analyze import find_cover,paragraph_style,visible_text
from engine_py.fkgost.autonomous import _place_cover_city
from engine_py.fkgost.cover_contract import set_line
from engine_py.fkgost.opc import Package,children,first,W
from engine_py.fkgost.page_model import Model
from engine_py.fkgost.word import ensure,element,value
from scripts.stress_matrix import PROFILE,p
from tests.test_r4_hardening import make


def spacing(n):
    return first(first(n,W,'pPr'),W,'spacing')


def fixture(extra=420,kind='plain'):
    content=[('Министерство образования','University'),('Тестовый университет','University'),
             ('','Blank'),('Кафедра экспериментов','Main'),('','Blank'),
             ('Отчёт о наблюдениях','Work'),('Выполнил: Тестовый Автор','Person'),
             ('Проверил: Тестовый Проверяющий','Person'),('Москва, 2026','City')]
    if kind=='protected':content[3]=('Оценка: ___ Рейтинг: ___','Main')
    pkg=Package(make(''.join(p(x) for x,_ in content)+p('Содержание')))
    body=first(pkg.document.documentElement,W,'body')
    cover=children(body,W,'p')[:len(content)]
    for n,(s,role) in zip(cover,content):set_line(n,s,PROFILE,'FKTitle'+role)
    if kind=='field':
        field=element(cover[3],'fldSimple');field.setAttributeNS(W,'w:instr','REF field')
        cover[3].appendChild(field)
    if kind=='anchor':cover[2].appendChild(element(cover[2],'bookmarkStart'))
    if kind=='section':ensure(first(cover[2],W,'pPr'),'sectPr')
    if kind=='other_style':ensure(first(cover[2],W,'pPr'),'pStyle',{'val':'Normal'})
    if kind=='custom_line':ensure(first(cover[2],W,'pPr'),'spacing',{'line':280})
    if kind=='visible':
        set_line(cover[2],'Данные измерений',PROFILE,'FKTitleBlank')
        set_line(cover[4],'Дополнительная запись',PROFILE,'FKTitleBlank')
    m=Model(pkg,PROFILE);g=m.geometries[cover[-1]]
    # Deliberately move the final line beyond the estimator's lower boundary.
    gap=g.height-sum(m.para(n,g.width).height for n in cover)+extra
    assert gap>0
    ensure(first(cover[6],W,'pPr'),'spacing',{'before':gap})
    return pkg,cover


class CoverOverflow(unittest.TestCase):
    def test_only_the_two_empty_spacers_change(self):
        pkg,cover=fixture()
        before=[n.toxml() for n in cover]
        self.assertTrue(_place_cover_city(pkg,PROFILE))
        self.assertEqual([i for i,n in enumerate(cover) if before[i]!=n.toxml()],[2,4])
        for i in (2,4):
            self.assertEqual(visible_text(cover[i]),'')
            self.assertEqual(value(spacing(cover[i]),'lineRule'),'exact')
            self.assertGreaterEqual(int(value(spacing(cover[i]),'line')),30)
        m=Model(pkg,PROFILE);g=m.geometries[cover[-1]]
        self.assertLessEqual(sum(m.para(n,g.width).height for n in cover),g.height-160)

    def test_untouched_protected_complex_short_or_impossible_covers(self):
        for kind,extra in (('protected',420),('field',420),('anchor',420),('section',420),('visible',420),
                           ('other_style',420),('custom_line',420),('plain',-360),('plain',1800)):
            with self.subTest(kind=kind,extra=extra):
                pkg,cover=fixture(extra,kind)
                before=[n.toxml() for n in cover[:-1]]
                _place_cover_city(pkg,PROFILE)
                self.assertEqual(before,[n.toxml() for n in cover[:-1]])
