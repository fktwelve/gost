from io import BytesIO
import json
from pathlib import Path
import unittest

from engine_py.fkgost.analyze import text
from engine_py.fkgost.opc import M, W, Package, children, first
from engine_py.fkgost.styles import apply_styles
from engine_py.fkgost.word import rel_part, value
from tests.synthetic import parts, sample
from tests.test_opc import replace

PROFILE = json.loads((Path(__file__).parents[1] / "profiles/default.json").read_text())


def input_with_paragraphs(xml):
    source = sample()
    part = parts(BytesIO(source))["word/document.xml"].replace(b"<w:body>", b"<w:body>" + xml.encode())
    return replace(source, {"word/document.xml": part})


class StyleTests(unittest.TestCase):
    def test_properties_and_content(self):
        package = Package(sample())
        apply_styles(package, PROFILE)
        formatted = Package(package.write())
        styles = formatted.dom(rel_part(formatted, "styles"))
        by_id = {value(style, "styleId"): style for style in styles.getElementsByTagNameNS(W, "style")}
        normal = by_id["Normal"]
        props = first(normal, W, "pPr")
        self.assertEqual(value(first(props, W, "ind"), "firstLine"), "709")
        self.assertEqual(value(first(props, W, "spacing"), "line"), str(PROFILE["body_line"]))
        self.assertEqual(value(first(first(normal, W, "rPr"), W, "sz")), "28")
        self.assertEqual(value(first(first(normal, W, "rPr"), W, "rFonts"), "ascii"), "Times New Roman")
        for level in range(1, 10):
            props = first(by_id[f"Heading{level}"], W, "pPr")
            self.assertEqual(value(first(props, W, "jc")), "center")
            self.assertEqual(value(first(props, W, "outlineLvl")), str(level - 1))
        section = formatted.document.getElementsByTagNameNS(W, "sectPr")[0]
        self.assertEqual(value(first(section, W, "pgMar"), "left"), "1417")
        self.assertEqual(value(first(section, W, "pgSz"), "w"), "11906")
        self.assertEqual(text(package.document), text(formatted.document))
        self.assertEqual(package.document.getElementsByTagNameNS(M, "oMath")[0].toxml(),
                         formatted.document.getElementsByTagNameNS(M, "oMath")[0].toxml())

    def test_heading_prefix_across_runs_and_list_numbering(self):
        source = input_with_paragraphs('''
<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>1. Методы</w:t></w:r></w:p>
<w:p><w:pPr><w:pStyle w:val="Heading2"/></w:pPr><w:r><w:t>1.1. Условия</w:t></w:r></w:p>
<w:p><w:pPr><w:pStyle w:val="Heading2"/></w:pPr>
<w:r><w:t>1.</w:t></w:r><w:r><w:t>2. </w:t></w:r><w:r><w:t>Результаты 12,5</w:t></w:r></w:p>
<w:p><w:pPr><w:numPr><w:ilvl w:val="0"/><w:numId w:val="55"/></w:numPr></w:pPr>
<w:r><w:t>Настоящий список</w:t></w:r></w:p>''')
        package = Package(source)
        apply_styles(package, PROFILE)
        first_pass = package.write()
        result = Package(first_pass)
        body = first(result.document.documentElement, W, "body")
        nodes=children(body,W,"p")
        index=next(i for i,n in enumerate(nodes) if text(n)=="Результаты 12,5")
        spacer, heading, listing = nodes[index-1:index+2]
        self.assertEqual(text(spacer), "")
        self.assertEqual(value(first(first(spacer, W, "pPr"), W, "pStyle")), "FKBlank")
        self.assertEqual(text(heading), "Результаты 12,5")
        level = first(first(first(heading, W, "pPr"), W, "numPr"), W, "ilvl")
        self.assertEqual(value(level), "1")
        self.assertEqual(value(first(first(first(listing, W, "pPr"), W, "numPr"), W, "numId")), "55")
        self.assertEqual(len(result.dom(rel_part(result, "numbering")).getElementsByTagNameNS(W, "lvl")), 9)
        apply_styles(result, PROFILE)
        self.assertEqual(parts(BytesIO(result.write())), parts(BytesIO(first_pass)))

    def test_orphan_subheading_prefix_survives_without_invented_parent(self):
        source = input_with_paragraphs('''
<w:p><w:pPr><w:pStyle w:val="Heading2"/></w:pPr>
<w:r><w:t>1.</w:t></w:r><w:r><w:t>2. </w:t></w:r><w:r><w:t>Результаты 12,5</w:t></w:r></w:p>
<w:p><w:pPr><w:numPr><w:ilvl w:val="0"/><w:numId w:val="55"/></w:numPr></w:pPr>
<w:r><w:t>Настоящий список</w:t></w:r></w:p>''')
        pkg=Package(source);apply_styles(pkg,PROFILE);first_pass=pkg.write()
        result=Package(first_pass);body=first(result.document.documentElement,W,"body")
        spacer,heading,listing=children(body,W,"p")[:3]
        self.assertEqual(text(spacer),"")
        self.assertEqual(text(heading),"1.2. Результаты 12,5")
        self.assertEqual(value(first(first(first(heading,W,"pPr"),W,"numPr"),W,"numId")),"0")
        self.assertEqual(value(first(first(first(listing,W,"pPr"),W,"numPr"),W,"numId")),"55")
        apply_styles(result,PROFILE)
        self.assertEqual(parts(BytesIO(result.write())),parts(BytesIO(first_pass)))
