"""Regression checks for detached captions, new cover rule and exact numeric data."""
import io,json,os,unittest
from pathlib import Path
from docx import Document
from engine_py.fkgost.autonomous import format_docx
from engine_py.fkgost.opc import Package,W,M,children,first
from engine_py.fkgost.integrity import fingerprint
from engine_py.fkgost.analyze import text
PROFILE=json.loads((Path(__file__).resolve().parents[1]/'profiles/default.json').read_text())

class DetachedCaptionContract(unittest.TestCase):
    def test_title_and_detached_table_caption(self):
        d=Document();d.add_paragraph('Учебный институт');d.add_paragraph('Расчётная работа');d.add_paragraph('Москва, 2026');d.add_page_break();d.add_heading('1. Исходные данные',1)
        d.add_paragraph('Таблица 1. Результаты');d.add_paragraph('Подробные результаты приведены ниже.');t=d.add_table(rows=2,cols=2);t.cell(0,0).text='Параметр';t.cell(0,1).text='Значение';t.cell(1,0).text='Давление';t.cell(1,1).text='0,1234567';d.add_heading('Список литературы',1);d.add_paragraph('[1] Учебные данные.');d.add_paragraph('2. Конспект.');d.add_paragraph('[3] Методика.');buf=io.BytesIO();d.save(buf)
        r=format_docx(buf.getvalue(),PROFILE,{'round_table_values':False});self.assertEqual(r['audit']['status'],'PASS');p=Package(r['bytes']);body=first(p.document.documentElement,W,'body');blocks=children(body);self.assertEqual([text(n) for n in blocks[:2]],['Учебный институт','Расчётная работа']);self.assertFalse(any(text(n).startswith('МИНИСТЕРСТВО') for n in blocks));table=next(n for n in blocks if n.localName=='tbl');self.assertEqual(text(blocks[blocks.index(table)-1]),'Таблица 1 – Результаты');self.assertIn('0,1234567',text(table));self.assertEqual(len([n for n in blocks if text(n).startswith('Таблица ')]),1)
    def test_uploaded_documents(self):
        paths=[os.environ.get('FKGOST_NEW_STRESS_1'),os.environ.get('FKGOST_NEW_STRESS_2')]
        if not all(paths):self.skipTest('Private fixtures not supplied')
        for path in paths:
            with self.subTest(path=path):
                raw=Path(path).read_bytes()
                result=format_docx(raw,PROFILE,{'round_table_values':False})
                original, formatted=Package(raw),Package(result['bytes'])
                d1,d2=Document(io.BytesIO(raw)),Document(io.BytesIO(result['bytes']))
                with self.subTest(check='engine internal audit'):
                    self.assertEqual(result['audit']['status'],'PASS')
                with self.subTest(check='OMML'):
                    self.assertEqual([fingerprint(n) for n in original.document.getElementsByTagNameNS(M,'oMath')],
                                     [fingerprint(n) for n in formatted.document.getElementsByTagNameNS(M,'oMath')])
                with self.subTest(check='media bytes'):
                    self.assertEqual({k:v for k,v in original.parts.items() if '/media/' in k},
                                     {k:v for k,v in formatted.parts.items() if '/media/' in k})
                rows=lambda d:[[tuple(c.text for c in r.cells) for r in t.rows] for t in d.tables]
                x,y=rows(d1),rows(d2)
                with self.subTest(check='table cells and continuation order'):
                    self.assertEqual(x[:2],y[:2])
                    self.assertEqual(x[2],y[2]+[rr for t in y[3:] for rr in t[1:]])
                with self.subTest(check='cover institution and department preserved'):
                    self.assertEqual([p.text for p in d1.paragraphs[:2]],[p.text for p in d2.paragraphs[:2]])
