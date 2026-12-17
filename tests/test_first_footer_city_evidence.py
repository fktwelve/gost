"""The audit may recognize a proved layout-only cover move, not a transcription."""
from unittest import TestCase

from engine_py.fkgost.acceptance import Package, body, compare
from engine_py.fkgost.analyze import paragraph_style, visible_text
from engine_py.fkgost.fields import text_run
from engine_py.fkgost.opc import REL, W, children, first
from engine_py.fkgost.web_export import format_site_docx
from engine_py.fkgost.word import element, ensure, save, value
from scripts.stress_matrix import PROFILE, p
from tests.test_r4_hardening import make


def signed_cover():
    rows=['МИНИСТЕРСТВО ОБРАЗОВАНИЯ', 'Учебный институт испытаний',
          'Кафедра испытаний', 'Лабораторная работа', 'Описание опыта',
          'Выполнил: Петров П.П.', 'Проверил: Иванов И.И.', 'Москва, 2026']
    return make(''.join(map(p,rows))+p('Содержание')+p('Введение .... 3')
                +p('1. Методика .... 4')+p('Введение','<w:pStyle w:val="Heading1"/>')
                +p('Текст опыта.')+p('1. Методика','<w:pStyle w:val="Heading1"/>')
                +p('Измерено 101,25 кПа.'))


def bound_footer(pkg,kind='first'):
    sec=pkg.document.getElementsByTagNameNS(W,'sectPr')[0]
    ref=next(n for n in children(sec,W,'footerReference') if value(n,'type')==kind)
    path=pkg.rels[pkg.main][ref.getAttributeNS(REL[:-1],'id')][1]
    return path,pkg.dom(path)


def direct_paragraph(pkg,style):
    return next(n for n in children(body(pkg),W,'p') if paragraph_style(n)==style)


def commit(pkg):
    save(pkg,pkg.main,pkg.document)
    return pkg.write()


def append_line(pkg,doc,t):
    line=element(doc.documentElement,'p')
    line.appendChild(text_run(line,t))
    doc.documentElement.appendChild(line)


def legacy_footer(out):
    pkg=Package(out)
    city=direct_paragraph(pkg,'FKTitleCity')
    path,footer=bound_footer(pkg)
    old=first(footer.documentElement,W,'p')
    footer.documentElement.removeChild(old)
    body(pkg).removeChild(city)
    city.getElementsByTagNameNS(W,'t')[0].firstChild.data='Москва,      2026'
    footer.documentElement.appendChild(footer.importNode(city,True))
    save(pkg,path,footer)
    return commit(pkg)


class FirstFooterCityEvidence(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.target=format_site_docx(signed_cover(),PROFILE)['bytes']
        cls.legacy=legacy_footer(cls.target)

    def assert_refused(self,source,output):
        result=compare(source,output)
        self.assertNotEqual(result['status'],'PASS',result)
        self.assertNotIn('verified_first_footer_city_relocation',result)

    def test_native_export_preserves_literal_city_in_unique_active_first_footer(self):
        result=format_site_docx(self.legacy,PROFILE)
        audit=result['independent_acceptance']
        self.assertEqual(audit['status'],'PASS',audit)
        self.assertTrue(audit['verified_first_footer_city_relocation'])
        self.assertEqual(audit['rendered_layout'],'UNVERIFIED')
        final=Package(result['bytes'])
        self.assertEqual(visible_text(direct_paragraph(final,'FKTitleCity')),'Москва, 2026')
        self.assertEqual(visible_text(bound_footer(final)[1].documentElement),'')
        self.assertEqual(format_site_docx(result['bytes'],PROFILE)['bytes'],result['bytes'])

    def test_exact_role_line_split_also_preserves_the_full_authored_title(self):
        pkg=Package(self.legacy)
        ps=children(body(pkg),W,'p')
        for i,label in list(enumerate(ps)):
            if visible_text(label) in ('Выполнил:','Проверил:'):
                detail=ps[i+1]
                label.appendChild(text_run(label,' '+visible_text(detail)))
                body(pkg).removeChild(detail)
        combined=commit(pkg)
        result=format_site_docx(combined,PROFILE)
        self.assertEqual(result['independent_acceptance']['status'],'PASS',result['independent_acceptance'])
        self.assertTrue(result['independent_acceptance']['verified_first_footer_city_relocation'])

    def test_changed_year_or_city_punctuation_is_not_an_exact_move(self):
        for replacement in ('Москва, 2027','Москва 2026'):
            with self.subTest(replacement=replacement):
                pkg=Package(self.target)
                direct_paragraph(pkg,'FKTitleCity').getElementsByTagNameNS(W,'t')[0].firstChild.data=replacement
                self.assert_refused(self.legacy,commit(pkg))

    def test_first_footer_is_not_assumed_to_be_single_or_empty(self):
        for source_extra in (True,False):
            with self.subTest(source_extra=source_extra):
                pkg=Package(self.legacy if source_extra else self.target)
                path,footer=bound_footer(pkg)
                append_line(pkg,footer,'Авторская отметка')
                save(pkg,path,footer)
                self.assert_refused(pkg.write() if source_extra else self.legacy,
                                    self.target if source_extra else pkg.write())

    def test_another_footer_must_not_change(self):
        pkg=Package(self.target)
        path,footer=bound_footer(pkg,'default')
        append_line(pkg,footer,'Другая отметка')
        save(pkg,path,footer)
        self.assert_refused(self.legacy,pkg.write())

    def test_first_footer_must_be_active_and_not_inherited_later(self):
        pkg=Package(self.legacy)
        section=pkg.document.getElementsByTagNameNS(W,'sectPr')[0]
        ensure(section,'titlePg',{'val':0})
        self.assert_refused(commit(pkg),self.target)

        copies=[]
        for raw in (self.legacy,self.target):
            pkg=Package(raw)
            doc=body(pkg)
            section=pkg.document.getElementsByTagNameNS(W,'sectPr')[0]
            anchor=children(doc,W,'p')[-1]
            ensure(anchor,'pPr').appendChild(section)
            ensure(ensure(doc,'sectPr'),'titlePg',{'val':1})
            copies.append(commit(pkg))
        self.assert_refused(*copies)

    def test_cover_or_body_text_change_still_requires_review(self):
        for phrase in ('Петров','101,25'):
            with self.subTest(phrase=phrase):
                pkg=Package(self.target)
                raw=next(n.firstChild for n in pkg.document.getElementsByTagNameNS(W,'t')
                         if n.firstChild and phrase in n.firstChild.data)
                raw.data=raw.data.replace(phrase,'Подмена' if phrase=='Петров' else '101,26')
                result=compare(self.legacy,commit(pkg))
                self.assertNotEqual(result['status'],'PASS',result)
                if phrase=='Петров':
                    self.assertNotIn('verified_first_footer_city_relocation',result)
