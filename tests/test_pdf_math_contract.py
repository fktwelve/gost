import unittest
from scripts.pdf_math import reconstruct
from docx.oxml.ns import qn
class PDFMathContract(unittest.TestCase):
    def test_linear_root(self):
        n=reconstruct([(0,0,100,15,'v = K · √((ρl − ρg)/ρg)')],[])
        self.assertIsNotNone(n);self.assertEqual(len(list(n.iter(qn('m:rad')))),1);self.assertEqual(len(list(n.iter(qn('m:f')))),1)
    def test_fraction_requires_bar(self):
        lines=[(0,10,20,20,'A ='),(32,0,40,9,'Q'),(33,22,39,32,'v')]
        self.assertIsNone(reconstruct(lines,[]));self.assertIsNotNone(reconstruct(lines,[(28,15,45,15)]))
    def test_bad_glyph(self):
        self.assertIsNone(reconstruct([(0,0,100,15,'v = �')],[]))
    def test_unicode_sup_sub(self):
        n=reconstruct([(0,0,100,15,'p₁ = Dф²')],[]);self.assertIsNotNone(n)
        self.assertEqual(len(list(n.iter(qn('m:sSub')))),1);self.assertEqual(len(list(n.iter(qn('m:sSup')))),1)
    def test_adjacent_greek_factor_is_not_in_latin_power(self):
        for text,expected in [('A = πD² / 4','D'),('Δp = ρv² / 2','v')]:
            with self.subTest(text=text):
                n=reconstruct([(0,0,100,15,text)],[])
                power=next(n.iter(qn('m:sSup')))
                self.assertEqual(''.join(power.find(qn('m:e')).itertext()),expected)
                self.assertEqual(''.join(power.find(qn('m:sup')).itertext()),'2')
