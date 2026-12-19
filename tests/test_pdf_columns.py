"""Reading-order safeguards for native-text PDF recovery."""
import unittest
try:
    import fitz
except ImportError:
    fitz = None

@unittest.skipUnless(fitz, 'PDF dependencies unavailable')
class Columns(unittest.TestCase):
    def test_native_two_column_prose_uses_column_not_row_order(self):
        from scripts.pdf_import import convert
        from engine_py.fkgost.opc import Package, W
        from engine_py.fkgost.analyze import visible_text
        with fitz.open() as pdf:
            page=pdf.new_page()
            for x,y,line in [(300,70,'Right column alpha'),(300,93,'Right column beta'),
                             (55,70,'Left column alpha'),(55,93,'Left column beta'),
                             (55,120,'Separate full-width prose after the columns.')]:
                page.insert_text((x,y),line,fontsize=11)
            document, pages=convert(pdf.tobytes())
        result=Package(document)
        texts=[visible_text(p).strip() for p in result.document.getElementsByTagNameNS(W,'p')]
        self.assertNotEqual(pages[0]['kind'],'raster')
        expected=['Left column alpha','Left column beta','Right column alpha','Right column beta','Separate full-width prose after the columns.']
        self.assertEqual([x for x in texts if x in expected],expected)

    def test_isolated_parallel_text_is_neither_merged_nor_certified(self):
        from scripts.pdf_import import convert
        from engine_py.fkgost.opc import Package, W
        from engine_py.fkgost.analyze import visible_text
        expected=['Ordinary prose before independently positioned notices.',
                  'Left panel limit: 41 kPa.', 'Right panel limit: 73 kPa.',
                  'Ordinary prose follows.']
        with fitz.open() as pdf:
            page=pdf.new_page()
            for x,y,line in zip((55,55,345,55),(55,95,95,155),expected):
                page.insert_text((x,y),line,fontsize=11)
            document,pages=convert(pdf.tobytes())
        result=Package(document)
        texts=[visible_text(p).strip() for p in result.document.getElementsByTagNameNS(W,'p')]
        self.assertEqual(texts,expected)
        self.assertEqual(pages[0]['kind'],'editable')
        self.assertTrue(pages[0]['ambiguous_parallel_text'])
        self.assertTrue(pages[0]['review_required'])
