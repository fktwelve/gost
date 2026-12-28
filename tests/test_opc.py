from io import BytesIO
import unittest
from zipfile import ZIP_DEFLATED, ZipFile

from engine_py.fkgost.analyze import analyze
from engine_py.fkgost.opc import Limits, Package, PackageError, roundtrip, safe_xml, xml_job
from tests.synthetic import parts, sample


def replace(source, changes):
    output = BytesIO()
    original = parts(BytesIO(source))
    with ZipFile(output, "w", ZIP_DEFLATED) as archive:
        for path, data in (original | changes).items():
            if data is not None:
                archive.writestr(path, data)
    return output.getvalue()


class PackageTests(unittest.TestCase):
    def test_large_part_reuse_is_exact_and_job_local(self):
        path = "fkgost-synthetic.bin"
        source = sample(1024 * 1024)
        with xml_job():
            original = Package(source)
            data = original.parts[path]
            self.assertIs(Package(original.write()).parts[path], data)
            changed = data[:-1] + bytes([data[-1] ^ 1])
            self.assertEqual(Package(replace(source, {path: changed})).parts[path], changed)
            with self.assertRaises(PackageError):
                Package(source, Limits(expanded=len(data)))
            with self.assertRaises(PackageError):
                Package(source, Limits(member=len(data)-1))
        with xml_job():
            self.assertIsNot(Package(source).parts[path], data)

    def test_roundtrip(self):
        source = sample(256)
        self.assertEqual(parts(BytesIO(source)), parts(BytesIO(roundtrip(source))))

    def test_analysis(self):
        result = analyze(sample())
        self.assertEqual(result["inventory"]["tables"], 1)
        self.assertEqual(result["inventory"]["formulas"], 1)
        self.assertEqual(result["inventory"]["charts"], 1)
        self.assertEqual(result["inventory"]["embeddings"], 1)
        self.assertEqual([block["kind"] for block in result["blocks"]],
                         ["paragraph", "math", "table", "chart", "section"])
        self.assertEqual(len(result["source_digest"]), 64)

    def test_invalid_packages(self):
        for changes in [
            {"../evil.xml": b"<a/>"},
            {"%2E%2E/escape.xml": b"<a/>"},
            {"Word/document.xml": b"<a/>"},
            {"word/document.xml": b"!"},
            {"word/document.xml": None},
            {"[Content_Types].xml": None},
            {"word/document.xml": b'<!DOCTYPE a [<!ENTITY x "x">]><a>&x;</a>'},
            {"[Content_Types].xml": b"<unknown/>"},
        ]:
            with self.subTest(changes=changes), self.assertRaises(PackageError):
                Package(replace(sample(), changes))

    def test_limits(self):
        with self.assertRaises(PackageError):
            Package(sample(), Limits(archive=100))
        with self.assertRaises(PackageError):
            Package(sample(), Limits(expanded=500))
        with self.assertRaises(PackageError):
            Package(replace(sample(), {"word/document.xml": b" " * 900_000}))
        with self.assertRaises(PackageError):
            safe_xml(b"<a><b><c/></b></a>", Limits(depth=2))

    def test_rejects_external_resources(self):
        source = sample()
        path = "word/_rels/document.xml.rels"
        links = parts(BytesIO(source))[path].replace(
            b'Target="charts/chart1.xml"', b'Target="https://example.test/x" TargetMode="External"'
        )
        with self.assertRaises(PackageError):
            Package(replace(source, {path: links}))

    def test_ordinary_hyperlink_is_retained(self):
        source = sample()
        path = "word/_rels/document.xml.rels"
        links = parts(BytesIO(source))[path].replace(b"</Relationships>", (
            b'<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/'
            b'2006/relationships/hyperlink" Target="https://example.test/" TargetMode="External"/>'
            b"</Relationships>"
        ))
        source = replace(source, {path: links})
        self.assertEqual(Package(source).warnings, ["external_hyperlinks"])
        self.assertEqual(parts(BytesIO(roundtrip(source)))[path], links)

    def test_root_relationship_discovers_moved_main_part(self):
        source = sample()
        original = parts(BytesIO(source))
        moved = replace(source, {
            "word/document.xml": None,
            "word/report.xml": original["word/document.xml"],
            "word/_rels/document.xml.rels": None,
            "word/_rels/report.xml.rels": original["word/_rels/document.xml.rels"],
            "_rels/.rels": original["_rels/.rels"].replace(b"word/document.xml", b"word/report.xml"),
            "[Content_Types].xml": original["[Content_Types].xml"].replace(b"word/document.xml", b"word/report.xml"),
        })
        self.assertEqual(Package(moved).main, "word/report.xml")
        self.assertEqual(analyze(moved)["inventory"]["charts"], 1)

    def test_external_fields_are_rejected_even_when_split(self):
        source = sample()
        path = "word/document.xml"
        xml = parts(BytesIO(source))[path].replace(
            b"<w:sectPr/>",
            b'<w:p><w:r><w:fldChar w:fldCharType="begin"/></w:r>'
            b'<w:r><w:instrText> DD</w:instrText></w:r>'
            b'<w:r><w:instrText>E "test" </w:instrText></w:r>'
            b'<w:r><w:fldChar w:fldCharType="end"/></w:r></w:p><w:sectPr/>',
        )
        with self.assertRaises(PackageError):
            Package(replace(source, {path: xml}))

    def test_dormant_chart_link_preserved_but_active_link_rejected(self):
        source = sample()
        path = "word/charts/_rels/chart1.xml.rels"
        chart = "word/charts/chart1.xml"
        bundle = parts(BytesIO(source))
        relationship = bundle[path].replace(b'/package" Target="../embeddings/data.xlsx"',
                                             b'/oleObject" Target="file:////synthetic/data.xlsx" TargetMode="External"')
        linked = replace(source, {path: relationship})
        package = Package(linked)
        self.assertIn("linked_workbook_preserved", package.warnings)
        self.assertEqual(parts(BytesIO(roundtrip(linked)))[path], relationship)
        active = replace(linked, {chart: bundle[chart].replace(b'autoUpdate val="0"', b'autoUpdate val="1"')})
        with self.assertRaises(PackageError):
            Package(active)
