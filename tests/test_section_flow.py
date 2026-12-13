import io,json,unittest
from pathlib import Path
from docx import Document
from docx.enum.section import WD_SECTION_START
from engine_py.fkgost.opc import Package
from engine_py.fkgost.page_model import Model
from engine_py.fkgost.analyze import text
PROFILE=json.loads((Path(__file__).resolve().parents[1]/'profiles/default.json').read_text())
class SectionFlowTests(unittest.TestCase):
    def test_explicit_section_starts(self):
        d=Document();d.add_paragraph('Start')
        d.add_section(WD_SECTION_START.NEW_PAGE);d.add_paragraph('Next')
        d.add_section(WD_SECTION_START.CONTINUOUS);d.add_paragraph('Same')
        d.add_section(WD_SECTION_START.ODD_PAGE);d.add_paragraph('Odd')
        d.add_section(WD_SECTION_START.EVEN_PAGE);d.add_paragraph('Even')
        b=io.BytesIO();d.save(b);m=Model(Package(b.getvalue()),PROFILE);plan=m.plan(1)
        pages={x['text']:x['page'] for x in plan['blocks'] if x['text']}
        self.assertEqual(pages,{'Start':1,'Next':2,'Same':2,'Odd':3,'Even':4})
    def test_blank_even_page_is_intentional(self):
        d=Document();d.add_paragraph('Start');d.add_section(WD_SECTION_START.ODD_PAGE);d.add_paragraph('Odd')
        b=io.BytesIO();d.save(b);p=Model(Package(b.getvalue()),PROFILE).plan(1)
        self.assertEqual(p['pages'],3)
    def test_single_inline_image_height_not_double_counted(self):
        from PIL import Image
        from docx.shared import Inches
        from docx.enum.text import WD_LINE_SPACING
        from docx.oxml.ns import qn
        png=io.BytesIO();Image.new('RGB',(100,80),'white').save(png,format='PNG');png.seek(0)
        d=Document();p=d.add_paragraph();p.paragraph_format.line_spacing_rule=WD_LINE_SPACING.SINGLE
        p.paragraph_format.space_before=0;p.paragraph_format.space_after=0
        p.add_run().add_picture(png,width=Inches(3))
        b=io.BytesIO();d.save(b);m=Model(Package(b.getvalue()),PROFILE,precise_inline=True);image=m.para(m.blocks[0],9639)
        self.assertEqual(image.height,image.image_height)
    def test_toc_audit_does_not_consume_heading_digits(self):
        from xml.dom.minidom import parseString
        from scripts.word_pages import generated_fields,cached_page_number
        from engine_py.fkgost.opc import W
        xml=f'''<w:document xmlns:w="{W}"><w:p><w:r><w:t>Задача №2</w:t></w:r><w:r><w:fldChar w:fldCharType="begin"/></w:r><w:r><w:instrText> PAGEREF fk_toc_1 \\h </w:instrText></w:r><w:r><w:fldChar w:fldCharType="separate"/></w:r><w:r><w:t>3</w:t></w:r><w:r><w:fldChar w:fldCharType="end"/></w:r></w:p></w:document>'''
        d=parseString(xml);_,run,_=next(generated_fields(d));self.assertEqual(cached_page_number(run),'3')
