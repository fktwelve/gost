"""A full-width inline image must not consume Writer's implicit side padding."""
import json
from base64 import b64decode
from io import BytesIO
from pathlib import Path
from unittest import TestCase
from zipfile import ZipFile

from docx import Document
from docx.shared import Cm

from engine_py.fkgost.opc import Package, WP
from engine_py.fkgost.web_export import format_site_docx

PROFILE = json.loads((Path(__file__).resolve().parents[1] / 'profiles/default.json').read_text())
PNG = b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=')


class InlineWidth(TestCase):
    def test_explicit_zero_side_padding_only_on_full_width_picture(self):
        doc = Document()
        doc.add_heading('Введение', 1)
        doc.add_picture(BytesIO(PNG), width=Cm(17))
        doc.add_paragraph('Рисунок 1 – Схема')
        doc.add_heading('Заключение', 1)
        small = doc.add_picture(BytesIO(PNG), width=Cm(4))
        small._inline.set('distL', '12700')
        small._inline.set('distR', '25400')
        doc.add_paragraph('Рисунок 2 – Деталь')
        raw = BytesIO()
        doc.save(raw)
        out = format_site_docx(raw.getvalue(), PROFILE)['bytes']
        full, small = Package(out).document.getElementsByTagNameNS(WP, 'inline')
        self.assertEqual(full.getElementsByTagNameNS(WP, 'extent')[0].getAttribute('cx'), '6120000')
        self.assertEqual([full.getAttribute(k) for k in ('distL', 'distR')], ['0', '0'])
        self.assertEqual([small.getAttribute(k) for k in ('distL', 'distR')], ['12700', '25400'])
        with ZipFile(BytesIO(out)) as result:
            self.assertEqual(result.read('word/media/image1.png'), PNG)
