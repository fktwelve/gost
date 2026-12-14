"""Only proved title headers may be enlarged. Keep form controls untouched."""
from io import BytesIO
import unittest
from docx import Document
from docx.shared import Pt
from engine_py.fkgost.acceptance import compare,repeat_signature
from engine_py.fkgost.cover_contract import enforce_title_sizes
from engine_py.fkgost.opc import Package,children,first,W
from engine_py.fkgost.analyze import visible_text
from engine_py.fkgost.word import value
from scripts.stress_matrix import PROFILE

SHORT=['МИНОБРНАУКИ РОССИИ','РГУ нефти и газа (НИУ) имени И.М. Губкина']
LONG=['МИНИСТЕРСТВО НАУКИ И ВЫСШЕГО ОБРАЗОВАНИЯ','РОССИЙСКОЙ ФЕДЕРАЦИИ',
      'УЧЕБНЫЙ ИНСТИТУТ ПРИКЛАДНОЙ ЭНЕРГЕТИКИ']
FORM=['Кафедра испытаний','ОТЧЁТ ПО ПРАКТИКЕ','Выполнил: А.Б. Вымышленный']

def sample(head=LONG,mode='footer'):
    d=Document()
    for s in head+FORM:
        r=d.add_paragraph().add_run(s)
        r.font.size=Pt(16 if s==FORM[1] else 14)
    if mode=='footer':
        d.sections[0].different_first_page_header_footer=True
        d.sections[0].first_page_footer.paragraphs[0].text='Москва, 2026'
    elif mode=='city':
        d.add_paragraph('Москва, 2026')
    elif mode=='protected':
        d.add_paragraph('Оценка: ___ Рейтинг: ___')
        d.add_paragraph('Москва, 2026')
    elif mode=='form':
        tab=d.add_table(rows=1,cols=2)
        tab.cell(0,0).text='Москва, 20';tab.cell(0,1).text='26'
        d.add_section()
        for s in SHORT+['ЗАДАНИЕ НА ПРАКТИКУ','Российской Федерации']:
            d.add_paragraph().add_run(s).font.size=Pt(12)
    d.add_heading('Введение',1)
    for s in SHORT+['Российской Федерации','Тема: Университет']:
        d.add_paragraph().add_run(s).font.size=Pt(14)
    b=BytesIO();d.save(b);return b.getvalue()

def clear(data):
    p=Package(data)
    enforce_title_sizes(p,PROFILE)
    return p.write()

def labels(data):
    doc=Package(data)
    rows=children(first(doc.document.documentElement,W,'body'),W,'p')
    return [(visible_text(n),[(value(first(first(r,W,'rPr'),W,'sz')),
           value(first(first(r,W,'rPr'),W,'szCs'))) for r in children(n,W,'r')
           if visible_text(r).strip()]) for n in rows if visible_text(n).strip()]


class TitleInstitutionBoundaries(unittest.TestCase):
    def test_irregular_structures(self):
        for head,mode in ((SHORT,'protected'),(SHORT,'form'),(LONG,'footer'),(SHORT,'city')):
            with self.subTest(mode=mode):
                source=sample(head,mode)
                one=clear(source);two=clear(one)
                self.assertEqual([s for s,_ in labels(source)],[s for s,_ in labels(one)])
                self.assertEqual(labels(one),labels(two))
                self.assertEqual(repeat_signature(one),repeat_signature(two))
                for i,(s,sz) in enumerate(labels(one)):
                    if i<len(head):self.assertEqual(sz,[('32','32')])
                    elif s==FORM[1]:self.assertEqual(sz,[('28','28')])
                    elif mode=='form' and i>=len(head)+len(FORM):
                        self.assertEqual((s,sz),labels(source)[i])
                    elif i>=len(head)+len(FORM) and s not in ('Москва, 2026','Введение'):
                        self.assertNotIn('32',[v for v,_ in sz])
                if mode=='form':
                    self.assertIn('protected_cover_requires_layout_review',
                                  [t['code'] for t in compare(source,one)['issues']])

    def test_heading_in_body_or_assignment_is_not_a_title(self):
        for head,mode in ((['Введение']+SHORT,'footer'),(['Задание на практику']+SHORT,'footer'),
                          (SHORT,'no_boundary'),(['Российской Федерации']+SHORT,'footer')):
            with self.subTest(head=head,mode=mode):
                source=sample(head,mode)
                self.assertEqual(labels(clear(source)),labels(source))

    def test_country_after_school_is_not_part_of_the_ministry(self):
        source=sample(LONG+['Российской Федерации'],'city')
        result=labels(clear(source))
        self.assertEqual(result[1][1],[('32','32')])
        self.assertEqual(result[3][1],[('28','28')])
