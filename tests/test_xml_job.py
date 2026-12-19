"""Large Word style sheets: cold-start optimization must not change trust or output."""
from io import BytesIO
from unittest import TestCase
from unittest.mock import patch

from docx import Document
from engine_py.fkgost import opc
from engine_py.fkgost.analyze import named_roles
from engine_py.fkgost.opc import Limits, Package, PackageError, W, xml_job
from engine_py.fkgost.word import ensure, rel_part, value


class XmlJobTests(TestCase):
    def test_exact_input_only_and_scope_cleanup_on_error(self):
        data = b'<a><b/>' + b' ' * 65536 + b'</a>'
        with patch.object(opc, '_parse_checked_xml', wraps=opc._parse_checked_xml) as parse:
            with self.assertRaises(PackageError), xml_job():
                opc._validate_xml(data, Limits())
                opc._validate_xml(memoryview(data).tobytes(), Limits())
                self.assertEqual(parse.call_count, 1)
                opc._validate_xml(data, Limits(depth=1))
            self.assertIsNone(opc._job_xml.get())
            with xml_job():
                opc._validate_xml(data, Limits())
                for _ in range(2):
                    with self.assertRaises(PackageError):
                        opc._validate_xml(data[:-1] + b'!', Limits())
            self.assertEqual(parse.call_count, 5)
            self.assertIsNone(opc._job_xml.get())

    def test_field_policy_and_size_limits_are_part_of_identity(self):
        data = (f'<w:fldSimple xmlns:w="{W}" w:instr="INCLUDETEXT text">'.encode()
                + b' ' * 65536 + b'</w:fldSimple>')
        with xml_job():
            opc._validate_xml(data, Limits(), False)
            with self.assertRaises(PackageError):
                opc._validate_xml(data, Limits(), True)
            with self.assertRaises(PackageError):
                opc._validate_xml(data, Limits(xml=len(data) - 1), False)
            with self.assertRaises(PackageError):
                opc._validate_xml(b'<!DOCTYPE d SYSTEM "file:///invalid">' + data, Limits())

    def test_read_only_outline_matches_dom_and_later_edits_win(self):
        out = BytesIO()
        d = Document()
        d.add_heading('Контрольный раздел', 1)
        d.save(out)
        with xml_job():
            for _ in range(2):
                p = Package(out.getvalue())
                path = rel_part(p, 'styles')
                self.assertGreater(len(p.parts[path]), 65536)
                roles = named_roles(p)
                self.assertEqual(roles['Heading1'], 1)
                roles['Heading1'] = 7
                self.assertEqual(named_roles(p)['Heading1'], 1)
                tree = p.dom(path)
                self.assertEqual(named_roles(p)['Heading1'], 1)
                h = next(s for s in tree.getElementsByTagNameNS(W, 'style') if value(s, 'styleId') == 'Heading1')
                ensure(ensure(h, 'pPr'), 'outlineLvl', {'val': 2})
                self.assertEqual(named_roles(p)['Heading1'], 3)

    def test_footer_aliases_keep_dom_and_clear_field_flags(self):
        from engine_py.fkgost.toc import request_update
        from tests.test_opc import replace

        out = BytesIO()
        Document().save(out)
        stock = Package(out.getvalue()).parts
        path, types = "word/styles.xml", "[Content_Types].xml"
        links = "word/_rels/document.xml.rels"
        styles = stock[path].replace(b"</w:styles>",
                    b'<w:fldSimple w:instr="PAGE" w:dirty="1"/></w:styles>')
        normal = replace(out.getvalue(), {path: styles})
        by_path = replace(normal, {
            path: None, "word/footerStyles.xml": styles,
            types: stock[types].replace(b"/word/styles.xml", b"/word/footerStyles.xml"),
            links: stock[links].replace(b'Target="styles.xml"', b'Target="footerStyles.xml"'),
        })
        by_type = replace(normal, {
            types: stock[types].replace(b"wordprocessingml.styles+xml", b"wordprocessingml.footer+xml"),
        })
        with xml_job():
            named_roles(Package(normal))  # Prime with identical XML, ordinary part.
            for source, target in [(by_path, "word/footerStyles.xml"), (by_type, path)]:
                with self.subTest(target=target):
                    package = Package(source)
                    self.assertEqual(rel_part(package, "styles"), target)
                    named_roles(package)
                    self.assertIn(target, list(package.xml))
                    field = package.xml[target].getElementsByTagNameNS(W, "fldSimple")[0]
                    self.assertTrue(field.hasAttributeNS(W, "dirty"))
                    request_update(package)
                    self.assertFalse(field.hasAttributeNS(W, "dirty"))
                    self.assertEqual(target in package.changed, target.startswith("word/footer"))

    def test_namespace_queries_clone_import_and_rename_match_minidom(self):
        data = (f'<d xmlns="{W}" xmlns:q="{W}"><p><q:t>text</q:t></p>'
                '<q:p xmlns:q="urn:other"><q:mailMerge/></q:p>'
                '<r xmlns=""><mailMerge/><q:r/></r></d>').encode()
        doc = opc.safe_xml(data)
        untouched = opc.safe_xml(data)

        def state(root):
            return (root.toxml(), [(e.nodeName, e.tagName, e.localName, e.namespaceURI, e.prefix)
                                   for e in root.getElementsByTagName("*")])

        opc.reject_active_fields(doc)
        self.assertEqual(state(doc), state(untouched))
        p = doc.getElementsByTagNameNS(W, "p")[0]
        other = untouched.getElementsByTagNameNS(W, "p")[0]
        for deep in (True, False):
            self.assertEqual(state(p.cloneNode(deep)), state(other.cloneNode(deep)))
            imported = untouched.importNode(p, deep)
            self.assertEqual(state(imported), state(other.cloneNode(deep)))
            self.assertIs(imported.ownerDocument, untouched)
        for ns, name in [(None, "plain"), ("urn:other", "q:p"), (W, "q:mailMerge")]:
            doc.renameNode(p, ns, name)
            untouched.renameNode(other, ns, name)
            self.assertEqual(state(doc), state(untouched))
        with self.assertRaises(PackageError):
            opc.reject_active_fields(doc)

    def test_word_name_optimization_does_not_skip_checks_or_bad_xml(self):
        prefix = "".join(f"<n{i}/>" for i in range(513)) + "<" + "t" * 129 + "/>"
        for fragment in ('<q:fldSimple q:instr="INCLUDETEXT x"/>',
                         '<q:fldChar q:fldCharType="begin"/><instrText>DDE</instrText>'
                         '<q:instrText>AUTO x</q:instrText><fldChar q:fldCharType="end"/>'):
            for pad in ("", prefix):
                data = f'<d xmlns="{W}" xmlns:q="{W}">{pad}{fragment}</d>'.encode()
                with self.assertRaises(PackageError):
                    opc.reject_active_fields(opc.safe_xml(data))
        for bad in (b"<d><w:p/></d>", b"<d><p></d>", b'<d xmlns:q=""><q:p/></d>'):
            with self.assertRaises(PackageError):
                opc.safe_xml(bad)
