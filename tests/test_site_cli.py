"""The local delivery command follows the same contract as browser export."""
import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest

from docx import Document
from docx.oxml.ns import qn
from engine_py.fkgost.cli import main
from engine_py.fkgost.web_export import format_site_docx

PROFILE = Path(__file__).resolve().parents[1] / 'profiles/default.json'

class SiteCli(unittest.TestCase):
    def test_browser_parity_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as work:
            source, out = Path(work) / 'source.docx', Path(work) / 'out.docx'
            d = Document()
            d.add_heading('Кейс 1. Проверка', 1)
            d.add_paragraph('Число 12,3456 в обычном абзаце.')
            d.add_heading('Нормативные источники', 1)
            d.add_paragraph('Правила : https://example.org/a')
            d.save(source)
            source_hashable = source.read_bytes()
            profile = json.loads(PROFILE.read_text())
            browser = format_site_docx(source_hashable, profile, {
                'tables': True, 'drawings': True, 'references': True,
                'bibliography': True, 'toc': True, 'toc_depth': 3,
            })
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(main(['format-site', str(source), str(out)]), 0)
                self.assertEqual(out.read_bytes(), browser['bytes'])
                self.assertEqual(main(['format-site', str(source), str(out)]), 2)
            self.assertEqual(source.read_bytes(), source_hashable)
            got = Document(out)
            self.assertTrue(all(s._sectPr.pgMar.get(qn('w:footer')) == '283' for s in got.sections))
            self.assertTrue(any(p.style.style_id == 'FKBibliography' for p in got.paragraphs))
