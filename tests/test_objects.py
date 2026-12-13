from io import BytesIO
import unittest

from engine_py.fkgost.analyze import text
from engine_py.fkgost.objects import apply_objects
from engine_py.fkgost.opc import A, C, M, W, WP, Package, first
from engine_py.fkgost.pipeline import format_docx
from engine_py.fkgost.styles import apply_styles
from engine_py.fkgost.word import value
from tests.synthetic import parts, sample
from tests.test_opc import replace
from tests.test_styles import PROFILE


class ObjectTests(unittest.TestCase):
    def test_sizes_and_engineering_parts(self):
        source = sample()
        package = Package(source)
        originals = parts(BytesIO(source))
        chart_path = "word/charts/chart1.xml"
        series = package.dom(chart_path).getElementsByTagNameNS(C, "ser")[0].toxml()
        equation = package.document.getElementsByTagNameNS(M, "oMath")[0].toxml()
        ids = apply_styles(package, PROFILE)
        apply_objects(package, PROFILE, ids)
        output = package.write()
        result = Package(output)
        contents = parts(BytesIO(output))
        self.assertEqual(contents["word/embeddings/data.xlsx"], originals["word/embeddings/data.xlsx"])
        table = result.document.getElementsByTagNameNS(W, "tbl")[0]
        self.assertEqual(text(table), "12,5")
        self.assertEqual(value(first(first(table, W, "tblPr"), W, "tblW"), "w"), "9638")
        self.assertEqual(value(table.getElementsByTagNameNS(W, "tcW")[0], "w"), "9638")
        self.assertEqual(result.document.getElementsByTagNameNS(M, "oMath")[0].toxml(), equation)
        dimensions = result.document.getElementsByTagNameNS(WP, "extent")[0]
        self.assertEqual((dimensions.getAttribute("cx"), dimensions.getAttribute("cy")),
                         ("6120000", "3060000"))
        chart = result.dom(chart_path)
        self.assertEqual(chart.getElementsByTagNameNS(C, "ser")[0].toxml(), series)
        self.assertEqual([x.getAttribute("val") for x in chart.getElementsByTagNameNS(A, "srgbClr")],
                         ["FFFFFF", "FFFFFF"])
        self.assertIsNotNone(first(chart.getElementsByTagNameNS(A, "ln")[0], A, "noFill"))

    def test_missing_native_chart_caption_preserves_series_and_embedded_book(self):
        from engine_py.fkgost.autonomous import format_docx as autonomous
        from engine_py.fkgost.opc import children
        from engine_py.fkgost.strict import empty
        from engine_py.fkgost.analyze import paragraph_style
        source = sample()
        original = Package(source)
        result = Package(autonomous(source, PROFILE)['bytes'])
        self.assertEqual(original.parts['word/embeddings/data.xlsx'],result.parts['word/embeddings/data.xlsx'])
        self.assertEqual(original.dom('word/charts/chart1.xml').getElementsByTagNameNS(C,'ser')[0].toxml(),result.dom('word/charts/chart1.xml').getElementsByTagNameNS(C,'ser')[0].toxml())
        body = first(result.document.documentElement,W,'body')
        blocks = children(body)
        captions = [n for n in blocks if n.localName=='p' and text(n)=='Рисунок 1 – Диаграмма']
        self.assertEqual(len(captions),1)
        i=blocks.index(captions[0]);self.assertEqual(len(blocks[i-1].getElementsByTagNameNS(C,'chart')),1)
        self.assertTrue(empty(blocks[i+1]))
        self.assertEqual(value(first(first(captions[0],W,'pPr'),W,'jc')),'center')
        self.assertEqual(value(first(first(blocks[i+1],W,'pPr'),W,'spacing'),'line'),'240')
        repeat=Package(autonomous(result.write(),PROFILE)['bytes'])
        self.assertEqual(sum(text(p)=='Рисунок 1 – Диаграмма' for p in repeat.document.getElementsByTagNameNS(W,'p')),1)

    def test_rounds_significant_fraction_without_padding(self):
        for original, expected in (
            ("12,5", "12,5"), ("12,50", "12,5"), ("12,500", "12,5"),
            ("12,34567", "12,346"), ("12.3454", "12.345"), ("12,9999", "13"), ("0,00975", "0,00975"), ("0,000899", "0,000899"), ("0,0008998", "0,0009"), ("12", "12"), ("12,000", "12"), ("3,0622E-10", "3,0622E-10"), ("12,00012345", "12,000123"), ("1,23456E-10", "1,235E-10"),
        ):
            with self.subTest(original=original):
                source = sample()
                path = "word/document.xml"
                xml = parts(BytesIO(source))[path].replace(
                    b"<w:t>12,5</w:t>", f"<w:t>{original}</w:t>".encode()
                )
                output = format_docx(replace(source, {path: xml}), PROFILE, {})["bytes"]
                table = Package(output).document.getElementsByTagNameNS(W, "tbl")[0]
                self.assertEqual(text(table), expected)

    def test_merged_grid(self):
        source = sample()
        path = "word/document.xml"
        xml = parts(BytesIO(source))[path].replace(
            b'<w:gridCol w:w="2000"/>', b'<w:gridCol w:w="500"/><w:gridCol w:w="1500"/>'
        ).replace(b"<w:tc>", b'<w:tc><w:tcPr><w:gridSpan w:val="2"/><w:vMerge w:val="restart"/></w:tcPr>')
        package = Package(replace(source, {path: xml}))
        apply_objects(package, PROFILE, apply_styles(package, PROFILE))
        dom = Package(package.write()).document
        self.assertEqual([value(item, "w") for item in dom.getElementsByTagNameNS(W, "gridCol")],
                         ["2410", "7228"])
        self.assertEqual(value(dom.getElementsByTagNameNS(W, "gridSpan")[0]), "2")
        self.assertEqual(value(dom.getElementsByTagNameNS(W, "vMerge")[0]), "restart")
