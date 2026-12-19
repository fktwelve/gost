"""Native TOC split instructions and measured two-link cached page numbers."""
import unittest
from engine_py.fkgost.autonomous import _fill_cache, format_docx
from engine_py.fkgost.fields import field_instructions
from engine_py.fkgost.opc import Package,W
from engine_py.fkgost.analyze import text
from engine_py.fkgost.word import value
from tests.test_release_native_toc_cache import fixture,links
from tests.test_styles import input_with_paragraphs,PROFILE
from scripts.word_pages import fill_pages

class NativeFieldFragments(unittest.TestCase):
    def test_split_instruction_is_one_field_and_updates_cache(self):
        pkg=Package(input_with_paragraphs('''<w:p><w:r><w:instrText>TOC \\h</w:instrText></w:r></w:p>
        <w:p><w:pPr><w:pStyle w:val="TOC1"/></w:pPr><w:hyperlink w:anchor="_Toc123"><w:r><w:t>Раздел</w:t></w:r><w:r><w:tab/></w:r>
        <w:r><w:fldChar w:fldCharType="begin"/></w:r><w:r><w:instrText xml:space="preserve">PAGE</w:instrText></w:r><w:r><w:instrText xml:space="preserve">REF _Toc123</w:instrText></w:r><w:r><w:instrText xml:space="preserve"> \\h</w:instrText></w:r><w:r><w:fldChar w:fldCharType="separate"/></w:r><w:r><w:t>99</w:t></w:r><w:r><w:fldChar w:fldCharType="end"/></w:r></w:hyperlink></w:p>'''))
        self.assertIn('PAGEREF _Toc123 \\h',field_instructions(pkg.document))
        self.assertEqual(_fill_cache(pkg,{'_Toc123':4},PROFILE),1)
        self.assertEqual(links(pkg),['Раздел4'])
        self.assertEqual(_fill_cache(pkg,{'_Toc123':4},PROFILE),0)
    def test_measured_native_numeric_hyperlink(self):
        formatted=format_docx(fixture(),PROFILE)['bytes']
        self.assertEqual(links(Package(formatted)),['Раздел','2'])
        def measurement(pkg):
            return {value(n,'name'):'7' for n in pkg.document.getElementsByTagNameNS(W,'bookmarkStart')}
        output=fill_pages(formatted,measure_pages=measurement,optimize=False)
        self.assertEqual(links(Package(output)),['Раздел','7'])

    def test_native_simple_measurement_and_ordinary_cross_reference(self):
        from tests.test_r4_hardening import make
        from scripts.stress_matrix import p
        def row(style):
            return f'<w:p><w:pPr><w:pStyle w:val="{style}"/></w:pPr><w:r><w:t>Раздел</w:t></w:r><w:fldSimple w:instr="PAGEREF _Toc123 \\h"><w:r><w:t>99</w:t></w:r></w:fldSimple></w:p>'
        src=make('<w:p><w:r><w:fldChar w:fldCharType="begin"/></w:r><w:r><w:instrText>TOC \\h</w:instrText></w:r><w:r><w:fldChar w:fldCharType="separate"/></w:r></w:p>'+row('TOC1')+'<w:p><w:r><w:fldChar w:fldCharType="end"/></w:r></w:p>'+row('Normal')+'<w:p><w:bookmarkStart w:id="1" w:name="_Toc123"/><w:r><w:t>Раздел</w:t></w:r><w:bookmarkEnd w:id="1"/></w:p>')
        def measurement(pkg):return {value(n,'name'):'7' for n in pkg.document.getElementsByTagNameNS(W,'bookmarkStart')}
        result=fill_pages(src,measure_pages=measurement,optimize=False)
        self.assertEqual([text(n) for n in Package(result).document.getElementsByTagNameNS(W,'fldSimple')],['7','99'])
