import io
import unittest
from unittest.mock import patch

from engine_py.fkgost.autonomous import format_docx
from engine_py.fkgost.objects import extent_size,set_size
from engine_py.fkgost import autonomous
from engine_py.fkgost.opc import Package,WP
from tests.test_styles import PROFILE

class CaptionPairRepeat(unittest.TestCase):
    def test_adjacent_captioned_images_use_same_size_on_repeat(self):
        from docx import Document
        from docx.shared import Cm
        from PIL import Image
        im=io.BytesIO();Image.new('RGB',(340,270),'gray').save(im,format='PNG')
        d=Document();d.add_paragraph('Две проверочные схемы.')
        for i in (1,2):
            d.add_picture(io.BytesIO(im.getvalue()),width=Cm(17),height=Cm(14))
            d.add_paragraph()
            d.add_paragraph(f'Рисунок {i} – Контрольная схема')
            d.add_paragraph()
        s=io.BytesIO();d.save(s)
        # Arrange a deterministic first-image fit, as when a figure
        # can shrink into the previous page individually before pairing.
        def fit_one(pkg, plan, *args, **kwargs):
            outer=pkg.document.getElementsByTagNameNS(WP,'extent')[0]
            if extent_size(outer)[0]==PROFILE['object_width_emu']:
                from engine_py.fkgost.opc import A
                from engine_py.fkgost.word import save
                inner=pkg.document.getElementsByTagNameNS(A,'ext')[0]
                for n in (outer,inner):set_size(n,4370000,3600000)
                save(pkg,pkg.main,pkg.document)
            return []
        with patch.object(autonomous,'apply_image_plan',fit_one):
            a=format_docx(s.getvalue(),PROFILE)['bytes']
            b=format_docx(a,PROFILE)['bytes']
        size=lambda raw:[extent_size(x) for x in Package(raw).document.getElementsByTagNameNS(WP,'extent')]
        self.assertEqual(len(size(a)),2)
        self.assertTrue(all(w<PROFILE['object_width_emu'] for w,h in size(a)))
        self.assertEqual(size(a),size(b))
