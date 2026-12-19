"""Cover/TOC boundaries must not create or consume an extra physical page."""
from io import BytesIO
from unittest import TestCase

from docx import Document
from docx.enum.text import WD_BREAK
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls

from engine_py.fkgost import pipeline
from engine_py.fkgost.acceptance import body, repeat_signature
from engine_py.fkgost.analyze import paragraph_style, text
from engine_py.fkgost.autonomous import format_docx
from engine_py.fkgost.cover_contract import _first_footer_city
from engine_py.fkgost.opc import Package, W, children, first
from engine_py.fkgost.web_export import format_site_docx
from engine_py.fkgost.word import value
from scripts.stress_matrix import PROFILE


def raw(d):
    b = BytesIO()
    d.save(b)
    return b.getvalue()


def native(cover=True, footer=True):
    d = Document()
    section = d.sections[0]
    section.different_first_page_header_footer = footer
    section.first_page_footer.paragraphs[0].text = "Москва, 2026"

    def add(content):
        d._element.body.insert(-1, parse_xml(f'<w:p {nsdecls("w")}>{content}</w:p>'))

    if cover:
        for style, label in (("University", "Учебный университет"), ("Work", "Отчёт"),
                             ("Person", "Выполнил: Автор")):
            add(f'<w:pPr><w:pStyle w:val="FKTitle{style}"/></w:pPr><w:r><w:t>{label}</w:t></w:r>')
    add('<w:pPr><w:pStyle w:val="FKTOCHeader"/><w:pageBreakBefore/></w:pPr>'
        '<w:r><w:t>Содержание</w:t></w:r>')
    add('<w:pPr><w:pStyle w:val="TOC1"/></w:pPr><w:r><w:fldChar w:fldCharType="begin"/></w:r>'
        '<w:r><w:instrText>TOC \\h</w:instrText></w:r><w:r><w:fldChar w:fldCharType="separate"/></w:r>'
        '<w:hyperlink w:anchor="_Toc123"><w:r><w:t>Раздел</w:t></w:r><w:r><w:tab/></w:r>'
        '<w:r><w:fldChar w:fldCharType="begin"/></w:r><w:r><w:instrText>PAGEREF _Toc123 \\h</w:instrText></w:r>'
        '<w:r><w:fldChar w:fldCharType="separate"/></w:r><w:r><w:t>99</w:t></w:r>'
        '<w:r><w:fldChar w:fldCharType="end"/></w:r></w:hyperlink><w:r><w:fldChar w:fldCharType="end"/></w:r>')
    add('<w:pPr><w:pageBreakBefore/><w:outlineLvl w:val="0"/></w:pPr>'
        '<w:bookmarkStart w:id="1" w:name="_Toc123"/><w:r><w:t>Раздел</w:t></w:r><w:bookmarkEnd w:id="1"/>')
    return raw(d)


def explicit_break(nonempty=False):
    d = Document()
    for s in ("Учебный университет", "Лабораторная работа", "Выполнил: Автор", "Москва, 2026"):
        d.add_paragraph(s)
    anchor = d.add_paragraph()
    if nonempty:
        anchor.paragraph_format.page_break_before = True
        anchor.add_run("Проверка 004217")
    anchor.add_run().add_break(WD_BREAK.PAGE)
    d.add_paragraph("Примечание после содержания.")
    d.add_heading("Введение", 1)
    d.add_paragraph("Первая часть.")
    d.add_heading("Результаты", 1)
    d.add_paragraph("Вторая часть.")
    return raw(d)


def forces(p):
    marker = first(first(p, W, "pPr"), W, "pageBreakBefore")
    return marker is not None and value(marker) not in {"0", "false", "off"}


def toc_header(pkg):
    return next(p for p in children(body(pkg), W, "p") if paragraph_style(p).endswith("FKTOCHeader"))


class TocBreaks(TestCase):
    def test_bound_first_footer_keeps_native_toc_on_second_page(self):
        src = native()
        for _ in range(2):
            src = format_site_docx(src, PROFILE)["bytes"]
            pkg = Package(src)
            self.assertTrue(_first_footer_city(pkg))
            self.assertTrue(forces(toc_header(pkg)))
            self.assertEqual([text(h) for h in pkg.document.getElementsByTagNameNS(W, "hyperlink")], ["Раздел3"])

    def test_only_one_break_on_already_empty_page_break(self):
        a = format_site_docx(explicit_break(), PROFILE)["bytes"]
        b = format_site_docx(a, PROFILE)["bytes"]
        self.assertEqual(repeat_signature(a), repeat_signature(b))
        for data in (a, b):
            rows = children(body(Package(data)), W, "p")
            explicit = [p for p in rows if any(value(br, "type") == "page" for br in p.getElementsByTagNameNS(W, "br"))]
            self.assertEqual(len(explicit), 1)
            self.assertFalse(forces(explicit[0]))
            self.assertIn("Примечание после содержания.", [text(p) for p in rows])

    def test_no_title_or_inactive_first_footer_cannot_supply_a_cover_break(self):
        for src in (native(cover=False), native(footer=False)):
            self.assertFalse(forces(toc_header(Package(format_docx(src, PROFILE)["bytes"]))))

    def test_manual_toc_without_title_stays_unverified(self):
        d = Document()
        for s in ("Содержание", "Начало .... 5", "Конец .... 8", "Текст без заголовка."):
            d.add_paragraph(s)
        result = format_docx(raw(d), PROFILE)
        self.assertFalse(forces(toc_header(Package(result["bytes"]))))
        self.assertIn("manual_contents_unverified", [i["code"] for i in result["independent_acceptance"]["issues"]])

    def test_toc_stage_keeps_both_authored_breaks_in_nonempty_source(self):
        pkg = Package(pipeline.format_docx(explicit_break(True), PROFILE)["bytes"])
        row = next(p for p in children(body(pkg), W, "p") if "004217" in text(p))
        self.assertTrue(forces(row))
        self.assertEqual([value(b, "type") for b in row.getElementsByTagNameNS(W, "br")], ["page"])

    def test_nonempty_heading_retains_both_breaks_through_site(self):
        d = Document(BytesIO(explicit_break(True)))
        next(p for p in d.paragraphs if "004217" in p.text).style = "Heading 1"
        pkg = Package(format_site_docx(raw(d), PROFILE)["bytes"])
        row = next(p for p in children(body(pkg), W, "p") if text(p).strip() == "Проверка 004217")
        self.assertTrue(forces(row))
        self.assertEqual([value(b, "type") for b in row.getElementsByTagNameNS(W, "br")], ["page"])
