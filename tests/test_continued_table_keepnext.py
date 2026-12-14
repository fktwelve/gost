import io
import unittest

from engine_py.fkgost.autonomous import _keep_short_tables
from engine_py.fkgost.opc import W, Package, children, first
from engine_py.fkgost.word import value
from tests.test_styles import PROFILE

class ContinuedTableKeepNext(unittest.TestCase):
    def test_existing_fragments_are_not_treated_as_independent_short_tables(self):
        from docx import Document
        d=Document()
        for caption in ('Таблица 1 – Измерения','Продолжение таблицы 1','Таблица 2 – Контроль'):
            d.add_paragraph(caption)
            t=d.add_table(rows=6,cols=2)
            for i,r in enumerate(t.rows):
                for j,c in enumerate(r.cells):c.text=f'{i} / {j}'
            d.add_paragraph()
        buf=io.BytesIO();d.save(buf);p=Package(buf.getvalue())
        body=first(p.document.documentElement,W,'body')
        count=_keep_short_tables(p,PROFILE)
        self.assertEqual(count,1)
        result=[]
        for t in children(body,W,'tbl'):
            result.append(sum(value(first(first(par,W,'pPr'),W,'keepNext'))=='1'
                              for par in t.getElementsByTagNameNS(W,'p')))
        self.assertEqual(result,[0,0,10])
