import unittest
from io import BytesIO

from docx import Document
from docx.shared import Cm

from engine_py.fkgost.acceptance import contents_inventory, repeat_signature
from engine_py.fkgost.analyze import visible_text
from engine_py.fkgost.autonomous import format_docx
from engine_py.fkgost.opc import Package, W, first
from engine_py.fkgost.word import value
from engine_py.fkgost.web_export import format_site_docx
from scripts.stress_matrix import PROFILE, fixture
from tests.test_r4_hardening import make, p


class ManualTocFirstPass(unittest.TestCase):
    def test_empty_contents_header_gets_three_flush_left_entries(self):
        source = Document()
        source.add_paragraph('Оглавление').paragraph_format.first_line_indent = Cm(1.25)
        for level, heading in enumerate(('Методика измерений', 'Подготовка образцов', 'Условия испытаний'), 1):
            source.add_heading(heading, level).paragraph_format.first_line_indent = Cm(1.25)
            source.add_paragraph('Контрольный абзац с сохранённым отступом первой строки.')
        raw = BytesIO()
        source.save(raw)

        result = format_site_docx(raw.getvalue(), PROFILE)
        self.assertEqual(result['independent_acceptance']['status'], 'PASS')
        output = Document(BytesIO(result['bytes']))
        header = next(row for row in output.paragraphs if row.text == 'Содержание')
        self.assertEqual(header.paragraph_format.first_line_indent, 0)
        for level in range(1, 4):
            row, = [row for row in output.paragraphs if row.style.style_id == f'TOC{level}']
            self.assertEqual(row.paragraph_format.left_indent, 0)
            self.assertEqual(row.paragraph_format.first_line_indent, 0)
            heading = next(row for row in output.paragraphs if row.style.style_id == f'Heading{level}')
            self.assertEqual(heading.paragraph_format.first_line_indent, 0)
        self.assertEqual(format_site_docx(result['bytes'], PROFILE)['bytes'], result['bytes'])

    def test_confirmed_typo_is_centered_on_first_pass_without_invented_targets(self):
        source=fixture(6)[0]
        results=[]
        for _ in range(2):
            r=format_docx(source,PROFILE)
            source=r['bytes']
            results.append(repeat_signature(source))
            package=Package(source)
            self.assertEqual(contents_inventory(package)[:3], ([0], [0], []))
            self.assertEqual(r['independent_acceptance']['status'],'REVIEW')
            self.assertIn('manual_contents_unverified',[x['code'] for x in r['independent_acceptance']['issues']])
            rows=package.document.getElementsByTagNameNS(W,'p')
            toc=next(n for n in rows if visible_text(n).strip()=='Содержание')
            properties=first(toc,W,'pPr')
            self.assertEqual(value(first(properties,W,'jc')),'center')
            indent=first(properties,W,'ind')
            self.assertIn('' if indent is None else indent.getAttributeNS(W,'firstLine'),('','0'))
            self.assertTrue(any(visible_text(n).strip().endswith('4') for n in rows))
            self.assertTrue(any(visible_text(n).strip().endswith('9') for n in rows))
        self.assertEqual(*results)

    def test_lone_similar_word_is_not_a_toc(self):
        source=make(p('Содержение')+p('В заметке нет указателя и нет номеров страниц.'))
        r=format_docx(source,PROFILE)
        self.assertEqual(contents_inventory(Package(r['bytes']))[:3],([],[],[]))
        self.assertNotIn('manual_contents_unverified',[x['code'] for x in r['independent_acceptance']['issues']])
