import io, unittest, json
from pathlib import Path
from docx import Document
from engine_py.fkgost.autonomous import format_docx
from engine_py.fkgost.cover_contract import MINISTRY_LINES,GUBKIN_LINES,canonical_institution
from engine_py.fkgost.opc import Package,W,children,first
from engine_py.fkgost.analyze import text
from engine_py.fkgost.word import value
from engine_py.fkgost.strict import empty
PROFILE=json.loads((Path(__file__).resolve().parents[1]/'profiles/default.json').read_text())
class FinalContract(unittest.TestCase):
    def test_institution_exact(self):
        d=Document()
        header=[*MINISTRY_LINES,'ФЕДЕРАЛЬНОЕ ГОСУДАРСТВЕННОЕ АВТОНОМНОЕ ОБРАЗОВАТЕЛЬНОЕ УЧРЕЖДНИЕ ВЫСШЕГО ОБРАЗОВАНИЯ','«РОССИЙСКИЙ ГОСУДАРСТВЕННЫЙ УНИВЕРСИТЕТ НЕФТИ И ГАЗА (НАЦИОНАЛЬНЫЙ ИССЛЕДОВАТЕЛЬСКИЙ УНИВЕРСИТЕТ) ИМЕНИ И. М. ГУБКИНА»']
        for t in [*header,'Факультет моделей','Кафедра моделей','Курс: Модели','Расчётно-графическая работа № 4','Тема работы','Вариант 22','Выполнил: студент группы НГ-42','Петров П.П.','Проверил: доцент Иванов И.И.','Москва, 2025']:d.add_paragraph(t)
        d.add_page_break();d.add_heading('Введение',1);d.add_paragraph('Текст.');b=io.BytesIO();d.save(b)
        p=Package(format_docx(b.getvalue(),PROFILE)['bytes']);ps=children(first(p.document.documentElement,W,'body'),W,'p')
        self.assertEqual([text(n) for n in ps[:len(header)]],header)
        self.assertIn('Факультет моделей',[text(n) for n in ps[:len(header)+2]])
        for n in ps[:len(header)]:
            pp=first(n,W,'pPr')
            self.assertEqual(value(first(pp,W,'spacing'),'line'),'360')
            self.assertEqual(value(first(pp,W,'jc')),'center')
            self.assertEqual(value(first(first(pp,W,'rPr'),W,'sz')),'32')
        self.assertEqual(canonical_institution(list(MINISTRY_LINES)+['ДРУГОЙ ИНСТИТУТ']),list(MINISTRY_LINES)+['ДРУГОЙ ИНСТИТУТ'])
    def test_graph_title_not_formula(self):
        try:import fitz;from scripts.pdf_import import graph_title
        except ImportError:self.skipTest('PDF dependencies')
        doc=fitz.open();p=doc.new_page();p.insert_text((100,100),'Graph title')
        b={'reason':'math_line_region','box':[50,70,400,200]};self.assertIsNone(graph_title(p,b))
        font=Path('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf')
        if font.exists():
            p.insert_text((120,130),'Зависимость давления от глубины',fontname='testfont',fontfile=str(font),fontsize=12)
            b={'reason':'regional_graphic','box':[50,115,430,330]};self.assertEqual(graph_title(p,b),'Зависимость давления от глубины')
