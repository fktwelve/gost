from io import BytesIO
import unittest

from engine_py.fkgost.integrity import validate
from engine_py.fkgost.opc import PackageError
from engine_py.fkgost.pipeline import analyze, format_docx
from tests.synthetic import parts
from tests.test_opc import replace
from tests.test_references import report
from tests.test_styles import PROFILE
from tests.test_title import TITLE


class PipelineTests(unittest.TestCase):
    def test_integration_and_repeating(self):
        source = report()
        analysis = analyze(source, PROFILE)
        self.assertEqual(len(analysis["links"]), 3)
        output = format_docx(source, PROFILE, {"title": TITLE, "source_digest": analysis["source_digest"]})
        self.assertEqual(output["audit"]["status"], "PASS")
        self.assertEqual(output["field_update_state"], "pending_word")
        self.assertTrue(output["has_toc"])
        second = format_docx(output["bytes"], PROFILE, {"title": TITLE})
        third = format_docx(second["bytes"], PROFILE)
        self.assertEqual(parts(BytesIO(second["bytes"])), parts(BytesIO(output["bytes"])))
        self.assertEqual(parts(BytesIO(third["bytes"])), parts(BytesIO(output["bytes"])))

    def test_rejects_stale_review(self):
        with self.assertRaises(PackageError):
            format_docx(report(), PROFILE, {"source_digest": "stale"})

    def test_independent_integrity_detects_chart_and_table_changes(self):
        source = report()
        result = format_docx(source, PROFILE)["bytes"]
        original = parts(BytesIO(result))
        chart = "word/charts/chart1.xml"
        doc = "word/document.xml"
        tampered = replace(result, {
            chart: original[chart].replace(b"<c:v>12.5</c:v>", b"<c:v>14</c:v>"),
            doc: original[doc].replace(b"<w:t>12,5</w:t>", b"<w:t>50</w:t>"),
        })
        audit = validate(source, tampered)
        self.assertEqual(audit["status"], "FAIL")
        self.assertEqual({item["rule_id"] for item in audit["checks"]},
                         {"changed_chart_data", "changed_table_data"})

    def test_object_and_field_options(self):
        source = report()
        output = format_docx(source, PROFILE, {
            "tables": False, "drawings": False, "references": False, "toc": False,
        })
        before, after = parts(BytesIO(source)), parts(BytesIO(output["bytes"]))
        self.assertEqual(before["word/charts/chart1.xml"], after["word/charts/chart1.xml"])
        self.assertIn(b'w:gridCol w:w="2000"', after["word/document.xml"])
        self.assertNotIn(b"SEQ ", after["word/document.xml"])
        self.assertFalse(output["has_toc"])

    def test_heading_reference_offsets_after_removing_manual_prefix(self):
        source = report()
        xml = parts(BytesIO(source))["word/document.xml"]
        xml = xml.replace("По формуле (9), в таблице 7 и на рисунке 3.".encode(),
                          "1. Результат по формуле (9), в таблице 7 и на рисунке 3.".encode())
        xml = xml.replace(b'<w:p><w:r><w:t>1. ', b'<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>1. ')
        result = format_docx(replace(source, {"word/document.xml": xml}), PROFILE)
        self.assertIn("Результат по ".encode(), parts(BytesIO(result["bytes"]))["word/document.xml"])

    def test_existing_title_year_can_be_updated(self):
        source = format_docx(report(), PROFILE, {"title": TITLE})["bytes"]
        result = format_docx(source, PROFILE, {"title_year": "2051"})
        checked = analyze(result["bytes"], PROFILE)
        self.assertEqual(checked["existing_cover"]["city_line"], "Москва, 2051")

    def test_direct_headings_populate_native_toc_without_guessed_pages(self):
        from engine_py.fkgost.analyze import text
        from engine_py.fkgost.fields import has_field
        from engine_py.fkgost.opc import Package, W
        from tests.test_styles import input_with_paragraphs

        source = input_with_paragraphs('''
<w:p><w:pPr><w:jc w:val="center"/><w:pageBreakBefore/></w:pPr>
<w:r><w:rPr><w:b/></w:rPr><w:t>1. Расчёт</w:t></w:r></w:p>
<w:p><w:pPr><w:jc w:val="center"/><w:pageBreakBefore/></w:pPr>
<w:r><w:rPr><w:b/></w:rPr><w:t>Этап расчёта</w:t></w:r></w:p>
''')
        analysis = analyze(source, PROFILE)
        self.assertEqual([(item["kind"], item["level"]) for item in analysis["blocks"][:2]],
                         [("heading", 1), ("heading", 2)])
        output = format_docx(source, PROFILE)["bytes"]
        document = Package(output).document
        self.assertTrue(has_field(document, "TOC"))
        links = document.getElementsByTagNameNS(W, "hyperlink")
        self.assertEqual([text(link) for link in links], ["1. Расчёт", "1.1. Этап расчёта"])
        self.assertTrue(has_field(document, "PAGEREF"))
        self.assertEqual(sum(f.getAttributeNS(W, "val") not in {"0", "false", "off"} for f in document.getElementsByTagNameNS(W, "pageBreakBefore")), 1)
        self.assertEqual(parts(BytesIO(format_docx(output, PROFILE)["bytes"])), parts(BytesIO(output)))

    def test_chart_no_fill_normalized_without_changing_chart_data(self):
        source = report()
        path = "word/charts/chart1.xml"
        chart = parts(BytesIO(source))[path].replace(
            b'</c:plotArea>', b'<c:spPr><a:noFill xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"/></c:spPr></c:plotArea>'
        )
        output = format_docx(replace(source, {path: chart}), PROFILE)
        self.assertEqual(output["audit"]["status"], "PASS")

    def test_multiple_standalone_formulas_share_right_hand_number_group(self):
        from engine_py.fkgost.analyze import text
        from engine_py.fkgost.opc import M, W, Package
        from tests.test_styles import input_with_paragraphs

        source = input_with_paragraphs(
            '<w:p><m:oMath><m:r><m:t>x=1</m:t></m:r></m:oMath>'
            '<m:oMath><m:r><m:t>y=2</m:t></m:r></m:oMath></w:p>'
        )
        result = Package(format_docx(source, PROFILE)["bytes"])
        para = result.document.getElementsByTagNameNS(W, "p")
        target = next(item for item in para if len(item.getElementsByTagNameNS(M, "oMath")) == 2)
        self.assertEqual(text(target), "(1, 2)")
        self.assertEqual(len(target.getElementsByTagNameNS(W, "instrText")), 2)
        self.assertEqual(len(target.getElementsByTagNameNS(W, "tab")), 2)

    def test_toc_does_not_request_updates_and_uses_direct_indents(self):
        from engine_py.fkgost.opc import Package, W, children, first
        from engine_py.fkgost.word import rel_part, value
        from tests.test_styles import input_with_paragraphs

        source = input_with_paragraphs(
            '<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>Основной раздел</w:t></w:r></w:p>'
            '<w:p><w:pPr><w:pStyle w:val="Heading2"/></w:pPr><w:r><w:t>Подраздел</w:t></w:r></w:p>'
        )
        result = Package(format_docx(source, PROFILE)["bytes"])
        settings = result.dom(rel_part(result, "settings")).documentElement
        self.assertEqual(value(first(settings, W, "updateFields")), "0")
        self.assertFalse(any(value(field, "dirty") for field in result.document.getElementsByTagNameNS(W, "fldChar")))
        body = first(result.document.documentElement, W, "body")
        rows = [node for node in children(body, W, "p") if children(node, W, "hyperlink")]
        indents = [first(first(row, W, "pPr"), W, "ind") for row in rows]
        self.assertEqual([value(ind, "left") for ind in indents], ["0", "709"])
        self.assertEqual([value(ind, "firstLine") for ind in indents], ["0", "0"])
