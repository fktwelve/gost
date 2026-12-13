import unittest,json,io
from pathlib import Path
from docx import Document
from engine_py.fkgost.autonomous import format_docx
from engine_py.fkgost.opc import Package,W,children,first
from engine_py.fkgost.analyze import text
from engine_py.fkgost.integrity import table_semantics
PROFILE=json.loads((Path(__file__).resolve().parents[1]/'profiles/default.json').read_text())
class R8Tests(unittest.TestCase):
    def test_long_table_all_rows(self):
        d=Document();d.add_paragraph('Таблица 1 – Измерения');t=d.add_table(rows=75,cols=2)
        for i,r in enumerate(t.rows):r.cells[0].text='Замер '+str(i);r.cells[1].text=str(i)+',125'
        b=io.BytesIO();d.save(b);result=format_docx(b.getvalue(),PROFILE)
        self.assertEqual(result['audit']['status'],'PASS');p=Package(result['bytes'])
        tables=table_semantics(p.document);self.assertGreater(len(tables),1)
        self.assertEqual([r[0][0] for t in tables for r in t],['Замер '+str(i) for i in range(75)])
        caps=[text(x) for x in children(first(p.document.documentElement,W,'body'),W,'p') if text(x).startswith('Продолжение таблицы')]
        self.assertEqual(len(caps),len(tables)-1)
    def test_short_table_not_split(self):
        d=Document();d.add_paragraph('Таблица 1 – Данные');t=d.add_table(rows=3,cols=2)
        for r in t.rows:r.cells[0].text='A';r.cells[1].text='B'
        b=io.BytesIO();d.save(b);result=format_docx(b.getvalue(),PROFILE)
        self.assertEqual(len(table_semantics(Package(result['bytes']).document)),1)
