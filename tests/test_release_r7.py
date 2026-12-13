import io,json,unittest,os
from pathlib import Path
from engine_py.fkgost.autonomous import format_docx
from engine_py.fkgost.opc import Package,W,REL,children,first
from engine_py.fkgost.word import value
from engine_py.fkgost.analyze import paragraph_style,text
from tests.synthetic import sample
from tests.test_styles import PROFILE

class R7Tests(unittest.TestCase):
    def test_table_fonts_and_toc_cache(self):
        p=Package(format_docx(sample(),PROFILE,{'force_toc':True})['bytes'])
        path=next(path for kind,path,ext in p.rels[p.main].values() if kind==REL+'styles')
        styles={value(st,'styleId'):st for st in p.dom(path).getElementsByTagNameNS(W,'style')}
        for tab in p.document.getElementsByTagNameNS(W,'tbl'):
            for para in tab.getElementsByTagNameNS(W,'p'):
                if paragraph_style(para).startswith('FKCell'):
                    self.assertEqual(value(first(first(styles[paragraph_style(para)],W,'rPr'),W,'sz')),'28')
        for para in p.document.getElementsByTagNameNS(W,'p'):
            if any(value(h,'anchor').startswith('fk_toc_') for h in para.getElementsByTagNameNS(W,'hyperlink')):
                for run in para.getElementsByTagNameNS(W,'r'):
                    self.assertEqual(value(first(first(run,W,'rPr'),W,'i')),'0')

try:
    import fitz
    from docx import Document
    from scripts.pdf_import import convert
    PDF=True
except ImportError:PDF=False

@unittest.skipUnless(PDF,'Optional local PDF dependencies not installed')
class PdfTests(unittest.TestCase):
    def test_editable_table_and_number_preservation(self):
        d=fitz.open();p=d.new_page();p.insert_text((60,65),'Measured pressure 12.345 MPa');p.insert_text((60,90),'Table 1 - Measurements')
        for x in (60,160,260):p.draw_line((x,110),(x,170))
        for y in (110,130,150,170):p.draw_line((60,y),(260,y))
        for i,row in enumerate([('Mode','Pressure'),('1','0.00975'),('2','12.345')]):
            for j,s in enumerate(row):p.insert_text((65+j*100,124+i*20),s)
        b,r=convert(d.tobytes());out=Document(io.BytesIO(b));self.assertEqual(len(out.tables),1);self.assertEqual(out.tables[0].cell(1,1).text,'0.00975');self.assertEqual(out.tables[0].cell(2,1).text,'12.345');self.assertEqual(r[0]['kind'],'editable')
    def test_visual_fallback(self):
        d=fitz.open();p=d.new_page();p.insert_text((60,65),'Curve');p.draw_circle((150,150),45);p.draw_line((100,200),(200,100));b,r=convert(d.tobytes());self.assertEqual(r[0]['kind'],'mixed');out=Document(io.BytesIO(b));self.assertEqual(len(out.inline_shapes),1);self.assertIn('Curve',' '.join(p.text for p in out.paragraphs))
    def test_pdf_password(self):
        d=fitz.open();d.new_page();b=d.tobytes(encryption=fitz.PDF_ENCRYPT_AES_256,owner_pw='owner',user_pw='secret');self.assertRaises(ValueError,convert,b)
    def test_mixed_text_and_photo(self):
        from PIL import Image
        d=fitz.open();p=d.new_page();p.insert_text((60,65),'Original words 0.000899');im=io.BytesIO();Image.new('RGB',(200,100),'gray').save(im,format='PNG');p.insert_image(fitz.Rect(60,100,260,200),stream=im.getvalue());p.insert_text((60,230),'After the picture');b,r=convert(d.tobytes());out=Document(io.BytesIO(b));self.assertEqual(r[0]['kind'],'mixed');self.assertIn('0.000899',' '.join(x.text for x in out.paragraphs));self.assertEqual(len(out.inline_shapes),1)
