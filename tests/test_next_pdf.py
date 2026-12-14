"""Offline regression for the complete synthetic PDF, not the web UI."""
import unittest
try:
    import fitz
    from scripts.pdf_audit_next import synthetic_pdf, independent_pdf_audit
    from scripts.pdf_import import convert
except ImportError:fitz=None

@unittest.skipUnless(fitz,'PDF dependencies unavailable')
class NextPDF(unittest.TestCase):
    def test_whole_pdf_rotated_regions(self):
        source=synthetic_pdf();output,report=convert(source);a=independent_pdf_audit(source,output)
        self.assertEqual(len(report),11);self.assertEqual(len(a['pages']),11)
        self.assertEqual(a['editable_table_count'],1)
        for index in (6,10):
            self.assertTrue(a['pages'][index]['rotated_lines']);self.assertTrue(a['pages'][index]['review_required']);self.assertNotEqual(report[index]['kind'],'raster')
            self.assertFalse(any('preceding editable' in s or 'following editable' in s for s in a['pages'][index]['missing_or_visual_lines']))
        self.assertEqual(a['word_math_count'],0)
        self.assertGreaterEqual(a['drawing_count'],2)
