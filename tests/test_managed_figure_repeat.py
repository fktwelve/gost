import io
import unittest

from engine_py.fkgost.autonomous import format_docx
from engine_py.fkgost.objects import PIC,extent_size,set_size
from engine_py.fkgost.opc import A,WP,Package
from engine_py.fkgost.word import save
from tests.test_styles import PROFILE

class ManagedFigureRepeat(unittest.TestCase):
    def test_previously_fitted_figure_is_not_expanded_on_a_second_pass(self):
        from docx import Document
        from docx.shared import Cm
        from PIL import Image
        image=io.BytesIO();Image.new('RGB',(800,400),'gray').save(image,format='PNG');image.seek(0)
        source=io.BytesIO();d=Document()
        d.add_paragraph('Описание схемы испытания.')
        d.add_picture(image,width=Cm(15))
        d.add_paragraph('Рисунок 1 – Схема испытания')
        d.save(source)
        first=Package(format_docx(source.getvalue(),PROFILE)['bytes'])
        outer=first.document.getElementsByTagNameNS(WP,'extent')[0]
        inner=first.document.getElementsByTagNameNS(PIC,'spPr')[0].getElementsByTagNameNS(A,'ext')[0]
        self.assertEqual(extent_size(outer)[0],PROFILE['object_width_emu'])
        # Simulate the layout optimizer's valid fitted geometry on a result.
        for n in (outer,inner):set_size(n,5400000,2700000)
        save(first,first.main,first.document)
        repeat=Package(format_docx(first.write(),PROFILE)['bytes'])
        self.assertEqual(extent_size(repeat.document.getElementsByTagNameNS(WP,'extent')[0]),(5400000,2700000))
        self.assertEqual({k:v for k,v in first.parts.items() if k.startswith('word/media/')},
                         {k:v for k,v in repeat.parts.items() if k.startswith('word/media/')})
