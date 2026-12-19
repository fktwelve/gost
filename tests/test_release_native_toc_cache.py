"""Regression: R4 removed native Word numeric hyperlink cache refresh."""
import unittest
from tests.test_styles import PROFILE,input_with_paragraphs
from engine_py.fkgost.autonomous import _fill_cache, format_docx
from engine_py.fkgost.opc import Package,W
from engine_py.fkgost.analyze import text
from engine_py.fkgost.word import value


def row(anchor, number, style='TOC1', page_anchor=None):
    return f'''<w:p><w:pPr><w:pStyle w:val="{style}"/></w:pPr>
    <w:hyperlink w:anchor="{anchor}"><w:r><w:t>Раздел</w:t></w:r></w:hyperlink>
    <w:r><w:tab/></w:r><w:hyperlink w:anchor="{page_anchor or anchor}"><w:r><w:t>{number}</w:t></w:r></w:hyperlink></w:p>'''


def fixture():
    return input_with_paragraphs('''<w:p><w:r><w:fldChar w:fldCharType="begin"/></w:r><w:r><w:instrText>TOC \\o "1-3" \\h</w:instrText></w:r><w:r><w:fldChar w:fldCharType="separate"/></w:r></w:p>'''+row('_Toc123',99)+'''<w:p><w:r><w:fldChar w:fldCharType="end"/></w:r></w:p>
    <w:p><w:pPr><w:outlineLvl w:val="0"/><w:pageBreakBefore/></w:pPr><w:bookmarkStart w:id="1" w:name="_Toc123"/><w:r><w:t>Раздел</w:t></w:r><w:bookmarkEnd w:id="1"/></w:p>''')


def links(pkg, anchor='_Toc123'):
    return [text(h) for h in pkg.document.getElementsByTagNameNS(W,'hyperlink') if value(h,'anchor')==anchor]

class NativeWordCache(unittest.TestCase):
    def test_native_cache_updates_only_matching_links(self):
        pkg=Package(input_with_paragraphs('<w:p><w:r><w:instrText>TOC \\h</w:instrText></w:r></w:p>'+row('_Toc123',99)+row('_Toc456',88,page_anchor='_Toc789')+row('_Toc123',77,style='Normal')))
        self.assertEqual(_fill_cache(pkg,{'_Toc123':3,'_Toc456':4,'_Toc789':5},PROFILE),1)
        self.assertEqual(links(pkg),['Раздел','3','Раздел','77'])
        self.assertEqual(links(pkg,'_Toc789'),['88'])
        self.assertEqual(_fill_cache(pkg,{'_Toc123':3},PROFILE),0)
    def test_end_to_end_and_repeat(self):
        source=fixture();a=format_docx(source,PROFILE);b=format_docx(a['bytes'],PROFILE)
        for r in (a,b):
            v=links(Package(r['bytes']))
            self.assertEqual(v,['Раздел','2'])
            self.assertEqual(r['field_update_state'],'estimated')
