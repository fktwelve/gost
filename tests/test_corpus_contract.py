"""Small regressions derived from corpus failures; no private data."""
import unittest
from io import BytesIO
from docx import Document
from tests.test_next_contract import bytes_of, PROFILE, holdout
from engine_py.fkgost.autonomous import format_docx
from engine_py.fkgost.opc import Package,W,first,children
from engine_py.fkgost.analyze import text

class CorpusContract(unittest.TestCase):
    def test_existing_toc_header_with_page_column(self):
        first_result=format_docx(holdout(),PROFILE)['bytes']
        d=Document(BytesIO(first_result))
        header=next(p for p in d.paragraphs if p.text=='Содержание')
        header.add_run('стр.')
        result=format_docx(bytes_of(d),PROFILE)
        pkg=Package(result['bytes'])
        body=first(pkg.document.documentElement,W,'body')
        self.assertEqual(sum(text(p)=='Содержание' for p in children(body,W,'p')),1)
        self.assertFalse(any(text(p)=='Содержаниестр.' for p in children(body,W,'p')))
        self.assertTrue(result['has_toc'])
