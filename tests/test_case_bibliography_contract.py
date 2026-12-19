"""Website regression for authored case labels and normative sources."""
from io import BytesIO
import json
from pathlib import Path
from unittest import TestCase
from docx import Document
from engine_py.fkgost.web_export import format_site_docx


class CaseBibliographyContract(TestCase):
    def test_authored_labels_and_left_aligned_sources(self):
        profile = json.loads((Path(__file__).resolve().parents[1] / "profiles" / "default.json").read_text())
        d = Document()
        headings = ["Кейс 1. Первый", "Кейс 2. Второй", "Общий вывод", "Нормативные источники"]
        for title in headings[:-1]:
            d.add_heading(title, 1)
            d.add_paragraph("Кейс 3. Обычный текст, а не заголовок.")
        d.add_heading(headings[-1], 1)
        entries = ["Явный источник. https://example.com/ref", "Авторский порядок сохранён."]
        for line in entries:
            d.add_paragraph(line)
        raw = BytesIO()
        d.save(raw)
        output = format_site_docx(raw.getvalue(), profile)
        self.assertEqual(output["independent_acceptance"]["status"], "PASS")
        result = Document(BytesIO(output["bytes"]))
        body_heads = [p for p in result.paragraphs if p.style.style_id == "FKUnnumbered"]
        self.assertEqual([p.text for p in body_heads], headings)
        for p in body_heads:
            self.assertTrue(p.paragraph_format.page_break_before)
            self.assertTrue(set(p._p.xpath("./w:pPr/w:numPr/w:numId/@w:val")) <= {"0"})
        self.assertEqual([p.text.split("\t")[0] for p in result.paragraphs if p.style.style_id == "TOC1"], headings)
        self.assertEqual(len([p for p in result.paragraphs if p.style.style_id == "Normal" and p.text.startswith("Кейс 3.")]), 3)
        bibliography = [p for p in result.paragraphs if p.style.style_id == "FKBibliography"]
        self.assertEqual([p.text for p in bibliography], entries)
        for p in bibliography:
            self.assertEqual(p._p.xpath("./w:pPr/w:jc/@w:val"), ["left"])
            self.assertEqual(p._p.xpath("./w:pPr/w:spacing/@w:line"), ["360"])
            self.assertEqual(p._p.xpath("./w:pPr/w:ind/@w:firstLine"), ["709"])
        self.assertEqual(format_site_docx(output["bytes"], profile)["bytes"], output["bytes"])
