"""Use the same CLI and file write path the local user gets."""
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import fitz
from docx import Document
from tests.test_pdf_raster_leadin import sample


def digest(path):
    return hashlib.sha256(path.read_bytes()).digest()


class OfflinePdfPipeline(unittest.TestCase):
    def run_local(self, source, output, *args):
        return subprocess.run([sys.executable, '-m', 'scripts.pdf_local', str(source), str(output), *args],
                              capture_output=True, text=True, timeout=30)

    def test_exact_text_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as temp, fitz.open() as pdf:
            source, output = (Path(temp)/name for name in ('text.pdf','text.docx'))
            text = 'Pressure 12.045 MPa; sample 005.'
            p = pdf.new_page()
            p.insert_text((55,75),text)
            source.write_bytes(pdf.tobytes())
            before = digest(source)
            first = self.run_local(source, output)
            self.assertEqual(first.returncode, 0, first.stderr)
            # Other parsers may write a diagnostic to stdout before the JSON.
            status = json.loads(first.stdout.splitlines()[-1])
            self.assertTrue(status['output_written'])
            self.assertFalse(status['layout_verified'])
            self.assertEqual([p.text for p in Document(output).paragraphs].count(text), 1)
            key = digest(output)
            second = self.run_local(source, output)
            self.assertEqual(second.returncode, 2)
            self.assertEqual(digest(output), key)
            self.assertEqual(digest(source), before)
            self.assertCountEqual([p.name for p in Path(temp).iterdir()], ['text.pdf','text.docx'])

    def test_review_copy_is_explicit_and_does_not_change_source(self):
        with tempfile.TemporaryDirectory() as temp:
            source, output = (Path(temp)/name for name in ('review.pdf','review.docx'))
            source.write_bytes(sample())
            before = digest(source)
            denied = self.run_local(source, output)
            self.assertEqual(denied.returncode, 2, denied.stderr)
            self.assertEqual(json.loads(denied.stdout.splitlines()[-1])['review_pages'], [1])
            self.assertFalse(output.exists())
            good = self.run_local(source, output, '--review-copy')
            self.assertEqual(good.returncode, 0, good.stderr)
            self.assertEqual(json.loads(good.stdout.splitlines()[-1])['status'], 'REVIEW_COPY')
            self.assertTrue(any('0,0304' in p.text for p in Document(output).paragraphs))
            self.assertEqual(digest(source), before)

    def test_scan_is_rejected_even_in_review_copy(self):
        with tempfile.TemporaryDirectory() as temp, fitz.open() as pdf, fitz.open() as img:
            source, output = (Path(temp)/name for name in ('scan.pdf','scan.docx'))
            q = img.new_page()
            q.insert_text((50,80),'This can only be seen as pixels.')
            p = pdf.new_page()
            p.insert_image(p.rect,pixmap=q.get_pixmap())
            source.write_bytes(pdf.tobytes())
            run = self.run_local(source, output, '--review-copy')
            self.assertEqual(run.returncode, 2, run.stderr)
            self.assertEqual(json.loads(run.stdout.splitlines()[-1])['status'], 'UNSUPPORTED')
            self.assertFalse(output.exists())
