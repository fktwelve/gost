"""Synthetic independent tests for regional recovery, not private reports."""
import io, re, unittest
from collections import Counter
try:
    import fitz
    from docx import Document
    from scripts.pdf_import import convert, inspect_page, fix_pdf_structure, normalize_import_front
    from scripts.pdf_regions import inspect
    PDF=True
except ImportError:PDF=False

@unittest.skipUnless(PDF,'Optional local PDF dependencies not installed')
class RegionalImport(unittest.TestCase):
    def test_parallel_tables_keep_numbers_and_prose(self):
        pdf=fitz.open();p=pdf.new_page()
        p.insert_text((55,50),'Engineering data 0.000123')
        for left,values in [(55,('0.00975','12.345')), (305,('2.45678','99.00001'))]:
            for x in (left,left+90,left+180):p.draw_line((x,85),(x,145))
            for y in (85,105,125,145):p.draw_line((left,y),(left+180,y))
            for i,row in enumerate([('Parameter','Value'),('P',values[0]),('Q',values[1])]):
                for j,v in enumerate(row):p.insert_text((left+5+j*90,99+i*20),v)
        p.insert_text((55,190),'The tables are independent.')
        parsed=inspect(p,'synthetic_parallel')
        self.assertEqual(parsed['uncovered_glyphs'],0)
        tables=[b for b in parsed['blocks'] if b['kind']=='table']
        self.assertEqual(len(tables),2)
        self.assertEqual([x['rows'][1][1] for x in tables],['0.00975','2.45678'])
        data,report=convert(pdf.tobytes());out=Document(io.BytesIO(data))
        self.assertEqual(len(out.tables),2)
        self.assertIn('0.000123',' '.join(p.text for p in out.paragraphs))
        self.assertEqual(report[0]['kind'],'editable')
    def test_bad_math_does_not_destroy_page(self):
        pdf=fitz.open();p=pdf.new_page()
        p.insert_text((55,50),'Ordinary prose before equation.')
        p.insert_text((180,100),'!#$% = !&')
        p.draw_line((180,106),(245,106))
        p.insert_text((55,160),'Ordinary prose after equation.')
        parsed=inspect(p,'synthetic_bad_math')
        self.assertEqual(parsed['uncovered_glyphs'],0)
        self.assertEqual(len([b for b in parsed['blocks'] if b['kind']=='paragraph']),2)
        images=[b for b in parsed['blocks'] if b['kind']=='visual']
        self.assertTrue(images)
        self.assertTrue(all(b['box'][3]-b['box'][1]<100 for b in images))
    def test_wrapped_heading_and_duplicate_list_label(self):
        def block(s,h=0):return {'kind':'paragraph','text':s,'box':[0,0,100,20],'bold':False,'heading':h,'align':'left','centered':False}
        label='1.2 Распределение давления в скважине'
        items=[block('1.2 Распределение давления в\nскважине.\n1. Выполняем расчёт.'),block('2. Распределение давления в скважине')]
        result=fix_pdf_structure(items,[label],3)
        self.assertEqual([x['heading'] for x in result],[2,0,0]);self.assertEqual(result[0]['text'],label)
    def test_ministry_wrap_and_toc_typo(self):
        def b(s):return {'kind':'paragraph','text':s,'heading':0}
        items=normalize_import_front([b('МИНИСТЕРСТВО НАУКИ И ВЫСШЕГО ОБРАЗОВАНИЯ РОССИЙСКОЙ'),b('ФЕДЕРАЦИИ'),b('ИНСТИТУТ')],0)
        self.assertEqual(len(items),2);self.assertEqual(items[0]['text'].count('ФЕДЕРАЦИИ'),1)
        self.assertEqual(normalize_import_front([b('Содержение')],1)[0]['text'],'Содержание')

    def test_repeated_high_footer_not_body_data(self):
        pdf=fitz.open()
        for i in range(3):
            p=pdf.new_page(width=595,height=842)
            p.insert_text((60,65),'Ordinary body data.')
            p.insert_text((295,790),str(i+1),fontsize=12)
        p=pdf[1]
        p.insert_text((120,750),'42',fontsize=12)
        data,report=convert(pdf.tobytes());out=Document(io.BytesIO(data))
        texts=[p.text for p in out.paragraphs]
        self.assertIn('42',texts);self.assertNotIn('2',texts)
        self.assertTrue(all(x['removed_footer'] and x['footer_export_blocked'] and x['review_required'] for x in report))
        with self.assertRaisesRegex(ValueError,'нижних чисел'):convert(pdf.tobytes(),delivery=True)
        # A standalone matching number without repeating geometry is content.
        lone=fitz.open();p=lone.new_page(width=595,height=842)
        p.insert_text((60,65),'Body');p.insert_text((295,790),'1',fontsize=12)
        data,_=convert(lone.tobytes());self.assertIn('1',[p.text for p in Document(io.BytesIO(data)).paragraphs])
