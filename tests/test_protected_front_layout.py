import io, unittest
from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt
from engine_py.fkgost.autonomous import format_docx
from engine_py.fkgost.opc import Package, W, children, first
from engine_py.fkgost.analyze import text, paragraph_style
from engine_py.fkgost.word import value
from tests.test_styles import PROFILE


def data(doc):
    out=io.BytesIO();doc.save(out);return out.getvalue()


class ProtectedFrontLayoutTests(unittest.TestCase):
    def test_assignment_inline_and_separate_bold_steps(self):
        d=Document();p=d.add_paragraph();p.add_run('Задание.').bold=True;p.add_run(' Рассчитать величину.')
        d.add_paragraph('Решение').runs[0].bold=True
        for label in ('1) Определение давления','2) Определение расхода'):
            d.add_paragraph(label).runs[0].bold=True;d.add_paragraph('Описание вычисления.')
        p=Package(format_docx(data(d),PROFILE)['bytes']); links=[text(h) for h in p.document.getElementsByTagNameNS(W,'hyperlink') if value(h,'anchor').startswith('fk_toc_')]
        self.assertEqual(len(links),4);self.assertTrue(links[2].startswith('2.1.'));self.assertTrue(links[3].startswith('2.2.'))
        self.assertIn('Рассчитать величину.',text(p.document.documentElement))
    def test_protected_practice_front_precedes_toc(self):
        d=Document();d.add_paragraph('Университет');d.add_table(rows=1,cols=1).cell(0,0).text='Подпись преподавателя';d.add_paragraph('ЗАДАНИЕ НА ПРАКТИКУ');d.add_paragraph('Срок практики');d.add_heading('Введение',1);d.add_paragraph('Текст введения.');d.add_heading('Результаты',1);d.add_paragraph('Результаты работы.')
        p=Package(format_docx(data(d),PROFILE)['bytes']);body=first(p.document.documentElement,W,'body');lines=[text(n) for n in children(body)];toc=next(i for i,n in enumerate(children(body)) if paragraph_style(n).endswith('FKTOCHeader'))
        self.assertLess(lines.index('ЗАДАНИЕ НА ПРАКТИКУ'),toc);self.assertLess(lines.index('Срок практики'),toc);self.assertLess(toc,lines.index('Введение'))
    def test_named_parts(self):
        d=Document()
        for title in ('Часть А. Исходные данные','Часть В. Расчёт'):
            d.add_paragraph(title).runs[0].bold=True;d.add_paragraph('Текст раздела.')
        p=Package(format_docx(data(d),PROFILE)['bytes']);links=[text(h) for h in p.document.getElementsByTagNameNS(W,'hyperlink') if value(h,'anchor').startswith('fk_toc_')];self.assertEqual(len(links),2)
    def test_marker_only_narrow_cell_is_single_line(self):
        from engine_py.fkgost.page_model import Model
        from docx.shared import Twips
        d=Document();t=d.add_table(rows=1,cols=1);cell=t.cell(0,0);cell.width=Twips(426);p=cell.paragraphs[0]
        np=p._p.get_or_add_pPr().get_or_add_numPr();el=OxmlElement('w:numId');el.set(qn('w:val'),'1');np.append(el)
        q=Package(data(d));m=Model(q,PROFILE,precise_inline=True)
        self.assertEqual(m.para(q.document.getElementsByTagNameNS(W,'p')[0],210).lines,1)
    def test_title_blank_compression_retains_bookmarks_and_text(self):
        from engine_py.fkgost.autonomous import _fit_protected_cover
        from docx.shared import Inches
        from PIL import Image
        d=Document();d.add_paragraph('Учебный университет');d.add_paragraph('ОТЧЁТ');d.add_paragraph('Оценка: ___ Рейтинг: ___')
        png=io.BytesIO();Image.new('RGB',(100,50),'white').save(png,format='PNG');png.seek(0);d.add_paragraph().add_run().add_picture(png,width=Inches(1))
        for _ in range(35):d.add_paragraph('')
        city=d.add_paragraph('Москва, 2025');city.paragraph_format.space_before=Pt(60)
        bm=OxmlElement('w:bookmarkStart');bm.set(qn('w:id'),'17');bm.set(qn('w:name'),'protected');city._p.addprevious(bm)
        end=OxmlElement('w:bookmarkEnd');end.set(qn('w:id'),'17');city._p.addnext(end)
        d.add_heading('Введение',1);p=Package(data(d));self.assertTrue(_fit_protected_cover(p,PROFILE));body=first(p.document.documentElement,W,'body');self.assertEqual(len(children(body,W,'bookmarkStart')),1);self.assertEqual(len(children(body,W,'bookmarkEnd')),1)
        self.assertEqual(len(body.getElementsByTagNameNS(W,'drawing')),1);self.assertIn('Москва, 2025',text(body))
