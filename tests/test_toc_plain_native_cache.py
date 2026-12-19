"""Recover only unambiguous editable caches of an existing Word TOC field."""
from io import BytesIO
from unittest import TestCase

from docx import Document
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls

from engine_py.fkgost.acceptance import contents_inventory, repeat_signature
from engine_py.fkgost.fields import field_instructions
from engine_py.fkgost.opc import Package, W, first
from engine_py.fkgost.web_export import format_site_docx
from engine_py.fkgost.word import value
from scripts.stress_matrix import PROFILE

CODE = r' TOC \o "1-1" \h \z \u '


def source(*, duplicate=False, manual=False, links=True, wrong=False, held=False, extra=False):
    document = Document()
    document.add_paragraph("Содержание")
    code = CODE if links else CODE.replace(" \\h", "")
    first_marker = '<w:r><w:fldChar w:fldCharType="begin"' + (' w:fldLock="1"' if held else "") + '/></w:r>'
    open_toc = first_marker + f'<w:r><w:instrText>{code}</w:instrText></w:r><w:r><w:fldChar w:fldCharType="separate"/></w:r>'
    close_toc = '<w:r><w:fldChar w:fldCharType="end"/></w:r>'
    for i, name in enumerate(("Глава первая", "Глава первая" if duplicate else "Глава вторая")):
        a,b = (open_toc if not manual and i == 0 else "", close_toc if not manual and i == 1 else "")
        display = "Глава похожая" if i == 1 and wrong else name
        document._element.body.insert(-1, parse_xml(f'<w:p {nsdecls("w")}><w:pPr><w:pStyle w:val="TOC1"/></w:pPr>{a}<w:r><w:t>{display}</w:t><w:tab/><w:t>99</w:t></w:r>{b}</w:p>'))
        if i == 1:
            document.add_heading("Глава первая", 1)
            document.add_paragraph("Контрольные данные 00642.")
            document.add_heading(name, 1)
            document.add_paragraph("Давление 12,345 МПа.")
    if extra:
        document.add_heading("Глава третья", 1)
    output = BytesIO()
    document.save(output)
    return output.getvalue()


class NativePlainCacheTest(TestCase):
    def test_exact_cache_gets_two_linked_fresh_fields(self):
        output = format_site_docx(source(), PROFILE)["bytes"]
        second = format_site_docx(output, PROFILE)["bytes"]
        self.assertEqual(repeat_signature(output), repeat_signature(second))
        for data in (output, second):
            p = Package(data)
            fields = [x for x in field_instructions(p.document) if "TOC" in x]
            # Do not re-create or normalize the existing outer field.
            self.assertEqual(fields, [CODE])
            refs = [x for x in field_instructions(p.document) if x.strip().startswith("PAGEREF ")]
            self.assertEqual(len(refs), 2)
            self.assertCountEqual([r.strip().split()[1] for r in refs],
                                  [value(h, "anchor") for h in p.document.getElementsByTagNameNS(W, "hyperlink")])
            self.assertFalse(contents_inventory(p)[3])
            digits = ["".join(t.childNodes[0].data for t in r.getElementsByTagNameNS(W, "t") if t.childNodes)
                      for r in p.document.getElementsByTagNameNS(W, "p")]
            self.assertFalse(any(row.endswith("99") for row in digits))

    def test_all_unproved_caches_remain_unchanged(self):
        for options in ({"duplicate": True}, {"wrong": True}, {"links": False}, {"held": True}, {"extra": True}):
            with self.subTest(options=options):
                p = Package(format_site_docx(source(**options), PROFILE)["bytes"])
                self.assertFalse(any(x.strip().startswith("PAGEREF ") for x in field_instructions(p.document)))

    def test_designed_scope_excludes_manual_contents(self):
        from engine_py.fkgost.toc import plain_native_toc_plan
        p = Package(source(manual=True))
        b = first(p.document.documentElement, W, "body")
        self.assertEqual(plain_native_toc_plan(p, b), ())
