"""Synthetic regression for full-07: don't waste a row because of a small layout deficit."""
import io,json,math,unittest
from pathlib import Path
from docx import Document
from docx.shared import Mm
from PIL import Image
from engine_py.fkgost.pipeline import format_docx
from engine_py.fkgost.autonomous import _final_object_gaps,_keep_short_tables
from engine_py.fkgost.continuations import add_continuations,reclaim_for_next_row
from engine_py.fkgost.page_model import Model,apply_image_plan
from engine_py.fkgost.opc import Package,W,children
from engine_py.fkgost.integrity import table_semantics
PROFILE=json.loads((Path(__file__).resolve().parents[1]/'profiles/default.json').read_text())

class DenseTableTests(unittest.TestCase):
    def test_gain_row_with_bounded_image_scaling(self):
        d=Document();d.add_paragraph('Текст перед рисунком.');image=io.BytesIO();Image.new('RGB',(800,400),'white').save(image,format='PNG');image.seek(0)
        d.add_picture(image,width=Mm(155),height=Mm(90));d.add_paragraph('Рисунок 1 – Схема');d.add_paragraph('Таблица 1 – Измерения')
        t=d.add_table(rows=61,cols=2);t.cell(0,0).text='Номер';t.cell(0,1).text='Значение'
        for i in range(1,61):t.cell(i,0).text=str(i);t.cell(i,1).text=str(i)+',123'
        b=io.BytesIO();d.save(b)
        p=Package(format_docx(b.getvalue(),PROFILE,{'round_table_values':False})['bytes']);_keep_short_tables(p,PROFILE);_final_object_gaps(p,PROFILE,{})
        m=Model(p,PROFILE);plan=m.plan(1);nodes=[n for n in m.blocks if n.localName in ('p','tbl')];rec=next(x for x in plan['blocks'] if x['kind']=='table');tbl=nodes[rec['block']];g=m.geometries[tbl];tb=m.table(tbl,g.width)
        self.assertGreater(len(rec['segments']),1);seg=rec['segments'][0];end=seg['end_row_exclusive'];gap=math.ceil(PROFILE['font_half_points']*10*1.14);budget=sum(tb.row_heights[:end])+plan['free_twips'][seg['page']]-gap
        # Reduce the initial image just enough that the next safe row is only
        # 60 twips too tall (about 1.06 mm); no document-specific row counts.
        targets=[e for e in tb.safe_boundaries if tb.header_count+2<=e<len(tb.row_heights)-1 and sum(tb.row_heights[:e])>budget];nxt=min(targets)
        delta=sum(tb.row_heights[:nxt])-budget-60
        if delta<0: # instead choose the next row after that, still a small reduction
            nxt=min(e for e in targets if e>nxt);delta=sum(tb.row_heights[:nxt])-budget-60
        ir=next(x for x in plan['blocks'] if x['kind']=='image');ib=m.para(nodes[ir['block']],g.width)
        if delta>0:self.assertTrue(apply_image_plan(p,{'suggestions':[{'block':ir['block'],'kind':'scale_image','height_twips':ib.image_height-delta}]},min_scale=.8))
        raw=table_semantics(p.document)[0];before=Model(p,PROFILE).plan(1)['pages'];proposals=reclaim_for_next_row(p,PROFILE)
        self.assertTrue(proposals);self.assertGreaterEqual(proposals[0]['scale'],.95)
        changes,_=add_continuations(p,PROFILE);self.assertTrue(changes)
        parts=table_semantics(p.document);self.assertGreaterEqual(len(parts[0]),nxt)
        self.assertEqual(parts[0]+tuple(row for part in parts[1:] for row in part[1:]),raw)
        self.assertLessEqual(Model(p,PROFILE).plan(1)['pages'],before+1)

    def test_small_table_not_fragmented(self):
        d=Document();d.add_paragraph('Таблица 1 – Данные');t=d.add_table(rows=22,cols=2)
        for i,row in enumerate(t.rows):row.cells[0].text='Параметр';row.cells[1].text=str(i)
        b=io.BytesIO();d.save(b)
        from engine_py.fkgost.autonomous import format_docx as fmt
        result=fmt(b.getvalue(),PROFILE);self.assertEqual(result['audit']['status'],'PASS');self.assertEqual(len(table_semantics(Package(result['bytes']).document)),1)
