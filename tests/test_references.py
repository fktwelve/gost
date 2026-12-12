from io import BytesIO
import unittest

from engine_py.fkgost.analyze import text
from engine_py.fkgost.fields import field_instructions, has_field
from engine_py.fkgost.opc import W, Package
from engine_py.fkgost.references import apply_references, map_references, public_links
from engine_py.fkgost.styles import apply_styles
from engine_py.fkgost.toc import add_toc
from engine_py.fkgost.word import rel_part, value
from tests.synthetic import parts, sample
from tests.test_opc import replace
from tests.test_styles import PROFILE

PARA = '<w:p><w:r><w:t>{}</w:t></w:r></w:p>'
DOC = "word/document.xml"


def report():
    source = sample()
    raw = parts(BytesIO(source))[DOC].decode()
    raw = raw.replace("<w:tbl>", PARA.format("Таблица 7 - Исходные данные") + "<w:tbl>")
    raw = raw.replace("<w:sectPr/>", PARA.format("Рисунок 3 - Результат") +
                      PARA.format("По формуле (9), в таблице 7 и на рисунке 3.") + "<w:sectPr/>")
    raw = raw.replace("</m:oMath></w:p>", '</m:oMath><w:r><w:t> (9)</w:t></w:r></w:p>')
    return replace(source, {DOC: raw.encode()})


def formatted(source):
    package = Package(source)
    plan = map_references(package)
    ids = apply_styles(package, PROFILE)
    apply_references(package, ids, plan)
    add_toc(package, ids, 2)
    return package.write()


class ReferencesTests(unittest.TestCase):
    def test_seq_bookmark_ref_toc_and_idempotence(self):
        plan = map_references(Package(report()))
        self.assertEqual([link["state"] for link in public_links(plan)], ["mapped", "mapped", "mapped"])
        output = formatted(report())
        package = Package(output)
        contents = text(package.document)
        self.assertIn("По формуле (1), в таблице 1 и на рисунке 1.", contents)
        codes = field_instructions(package.document)
        self.assertEqual(sum("SEQ" in code for code in codes), 3)
        self.assertEqual(sum("REF" in code for code in codes), 3)
        self.assertIn(r' TOC \o "1-2" \h \z \u ', codes)
        self.assertNotIn("Содержаниестр.", contents)  # No headings: do not generate a blank contents page.
        self.assertEqual(len(package.document.getElementsByTagNameNS(W, "bookmarkStart")), 3)
        self.assertEqual(len(package.document.getElementsByTagNameNS(W, "bookmarkEnd")), 3)
        names = {value(item, "name") for item in package.document.getElementsByTagNameNS(W, "bookmarkStart")}
        self.assertEqual({code.split()[1] for code in codes if "REF" in code}, names)
        self.assertIn("FKFormulaRef", {value(style) for style in package.document.getElementsByTagNameNS(W, "rStyle")})
        self.assertTrue(package.dom(rel_part(package, "settings")).getElementsByTagNameNS(W, "updateFields"))
        self.assertEqual(parts(BytesIO(output)), parts(BytesIO(formatted(output))))

    def test_missing_target_preserves_family(self):
        source = report()
        xml = parts(BytesIO(source))[DOC].replace("таблице 7".encode(), "таблице 8".encode())
        package = Package(replace(source, {DOC: xml}))
        plan = map_references(package)
        apply_references(package, apply_styles(package, PROFILE), plan)
        self.assertIn("таблице 8", text(package.document))
        self.assertIn("Таблица 7", text(package.document))
        self.assertIn("ambiguous_references_preserved", package.warnings)
        self.assertTrue(has_field(package.document, "SEQ"))
