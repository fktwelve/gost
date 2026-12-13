"""Adversarial formatting tests, not dependent on a particular student's report."""
import io,json,os,random,unittest,zipfile
from pathlib import Path
from docx import Document
from docx.shared import Pt,RGBColor,Cm
from docx.enum.text import WD_ALIGN_PARAGRAPH,WD_COLOR_INDEX
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from PIL import Image
from engine_py.fkgost.autonomous import format_docx
from engine_py.fkgost.opc import Package,W,M,children,first
from engine_py.fkgost.word import value
from engine_py.fkgost.analyze import text,paragraph_style
from engine_py.fkgost.integrity import fingerprint
PROFILE=json.loads((Path(__file__).resolve().parents[1]/'profiles/default.json').read_text())

def corrupt(p,rng):
    p.alignment=rng.choice([WD_ALIGN_PARAGRAPH.RIGHT,WD_ALIGN_PARAGRAPH.LEFT,WD_ALIGN_PARAGRAPH.CENTER])
    p.paragraph_format.left_indent=Cm(rng.choice([.2,.7,1.3]));p.paragraph_format.space_after=Pt(12)
    for r in p.runs:
        r.font.name=rng.choice(['Arial','Courier New','Georgia']);r.font.size=Pt(rng.choice([9,11,19,23]));r.font.color.rgb=RGBColor(160,20,110);r.bold=True;r.italic=True;r.underline=True;r.font.highlight_color=WD_COLOR_INDEX.YELLOW

def fixture(seed):
    rng=random.Random(seed);d=Document()
    h=d.add_heading('1. ИСХОДНЫЕ ДАННЫЕ',1);corrupt(h,rng)
    body=d.add_paragraph('Проверяем исходные значения в таблице 1.');corrupt(body,rng)
    labels=['Табл. 1 — Исходные параметры','Таблица № 1. Исходные параметры','таблица 1 - исходные параметры']
    if seed%2:corrupt(d.add_paragraph(labels[seed%3]),rng)
    t=d.add_table(rows=2,cols=2)
    for row,vals in zip(t.rows,[('Параметр','Значение'),('Вязкость','0,000012')]):
        for c,v in zip(row.cells,vals):
            c.text=v;corrupt(c.paragraphs[0],rng);shd=OxmlElement('w:shd');shd.set(qn('w:fill'),'FBE1AA');c._tc.get_or_add_tcPr().append(shd)
    if not seed%2:corrupt(d.add_paragraph(labels[seed%3]),rng)
    d.add_heading('1.1) Расчёт',2)
    if seed%2:corrupt(d.add_paragraph('Рисунок № 1. Схема участка'),rng)
    buf=io.BytesIO();Image.new('RGB',(140,70),'white').save(buf,format='PNG');buf.seek(0);pic=d.add_picture(buf,width=Cm(6));d.paragraphs[-1].alignment=WD_ALIGN_PARAGRAPH.RIGHT
    if not seed%2:corrupt(d.add_paragraph('Рис.1 — схема участка'),rng)
    p=d.add_paragraph();e=OxmlElement('m:oMath');r=OxmlElement('m:r');t=OxmlElement('m:t');t.text='v=Q/A';r.append(t);e.append(r);p._p.append(e);p.add_run('форм. 1');corrupt(p,rng)
    d.add_heading('Список литературы',1);corrupt(d.add_paragraph('1. Учебные данные.'),rng)
    b=io.BytesIO();d.save(b);return b.getvalue()

class StrictContract(unittest.TestCase):
    def test_adversarial_variants(self):
        for seed in range(int(os.environ.get("FKGOST_SEED_START",0)),int(os.environ.get("FKGOST_SEED_END",8))):
            with self.subTest(seed=seed):
                raw=fixture(seed);result=format_docx(raw,PROFILE);self.assertEqual(result['audit']['status'],'PASS');pkg=Package(result['bytes']);body=first(pkg.document.documentElement,W,'body');blocks=children(body);pars=children(body,W,'p');tbl=next(n for n in blocks if n.localName=='tbl');idx=blocks.index(tbl)
                self.assertEqual(text(blocks[idx-1]),'Таблица 1 – Исходные параметры')
                self.assertTrue(any(text(p)=='Рисунок 1 – Схема участка' for p in pars))
                self.assertEqual(len([p for p in pars if text(p).startswith('Таблица 1')]),1)
                self.assertTrue(any(text(p)=='Исходные данные' for p in pars))
                self.assertTrue(any(text(p)=='Расчёт' and value(first(first(p,W,'pPr'),W,'outlineLvl'))=='1' for p in pars))
                for r in pkg.document.getElementsByTagNameNS(W,'r'):
                    if not text(r).strip():continue
                    rp=first(r,W,'rPr');self.assertEqual(value(first(rp,W,'color')),'000000');self.assertEqual(value(first(rp,W,'sz')),'28');self.assertEqual(value(first(rp,W,'i')),'0');self.assertEqual(value(first(rp,W,'u')),'none');self.assertEqual(value(first(rp,W,'highlight')),'none')
                self.assertEqual([fingerprint(n) for n in Package(raw).document.getElementsByTagNameNS(M,'oMath')],[fingerprint(n) for n in pkg.document.getElementsByTagNameNS(M,'oMath')])
                eq=next(p for p in pars if p.getElementsByTagNameNS(M,'oMath'));self.assertEqual(text(eq),'(1)');self.assertGreaterEqual(len(eq.getElementsByTagNameNS(W,'tab')),2)
                self.assertIn('0,000012',text(tbl))
    @unittest.skipUnless(os.environ.get('FKGOST_STRESS_FIXTURE'),'Private stress fixture not supplied')
    def test_real_stress(self):
        source=Path(os.environ['FKGOST_STRESS_FIXTURE']).read_bytes();r=format_docx(source,PROFILE);p=Package(r['bytes']);raw=Package(source)
        self.assertEqual(r['audit']['status'],'PASS');self.assertEqual(len(p.document.getElementsByTagNameNS(M,'oMath')),5)
        self.assertEqual([fingerprint(n) for n in raw.document.getElementsByTagNameNS(M,'oMath')],[fingerprint(n) for n in p.document.getElementsByTagNameNS(M,'oMath')])
        self.assertEqual({k:v for k,v in raw.parts.items() if '/media/' in k},{k:v for k,v in p.parts.items() if '/media/' in k})
        self.assertIsNone(zipfile.ZipFile(io.BytesIO(r['bytes'])).testzip())
        b=first(p.document.documentElement,W,'body');ps=children(b,W,'p');self.assertTrue(any(text(n)=='Исходные данные' for n in ps));self.assertTrue(any(text(n)=='Скорость газа' and value(first(first(n,W,'pPr'),W,'outlineLvl'))=='1' for n in ps));self.assertEqual(len([n for n in ps if text(n).startswith('Рисунок ')]),3)
