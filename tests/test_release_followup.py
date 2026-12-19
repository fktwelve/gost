"""Regressions for native PAGEREF caches and conservative PDF geometry."""
import io, unittest
from tests.test_styles import PROFILE,input_with_paragraphs
from engine_py.fkgost.autonomous import _fill_cache
from engine_py.fkgost.opc import Package,W
from engine_py.fkgost.analyze import text
from engine_py.fkgost.word import value

class NativeFields(unittest.TestCase):
    def test_native_pageref_cache_and_non_toc_field(self):
        def row(style):
            return f'''<w:p><w:pPr><w:pStyle w:val="{style}"/></w:pPr><w:hyperlink w:anchor="_Toc123"><w:r><w:t>Раздел</w:t></w:r><w:r><w:tab/></w:r><w:r><w:fldChar w:fldCharType="begin"/></w:r><w:r><w:instrText> PAGEREF _Toc123 \\h </w:instrText></w:r><w:r><w:fldChar w:fldCharType="separate"/></w:r><w:r><w:t>99</w:t></w:r><w:r><w:fldChar w:fldCharType="end"/></w:r></w:hyperlink></w:p>'''
        p=Package(input_with_paragraphs('<w:p><w:r><w:instrText>TOC \\h</w:instrText></w:r></w:p>'+row('TOC1')+row('Normal')))
        self.assertEqual(_fill_cache(p,{'_Toc123':7},PROFILE),1)
        self.assertEqual([text(n) for n in p.document.getElementsByTagNameNS(W,'hyperlink')],['Раздел7','Раздел99'])
        self.assertEqual(_fill_cache(p,{'_Toc123':7},PROFILE),0)
    def test_native_simple_pageref(self):
        p=Package(input_with_paragraphs('''<w:p><w:r><w:instrText>TOC \\h</w:instrText></w:r></w:p><w:p><w:pPr><w:pStyle w:val="TOC2"/></w:pPr><w:r><w:t>Раздел</w:t></w:r><w:fldSimple w:instr="PAGEREF _Toc123 \\h"><w:r><w:t>99</w:t></w:r></w:fldSimple></w:p>'''))
        self.assertEqual(_fill_cache(p,{'_Toc123':7},PROFILE),1)
        self.assertEqual(text(p.document.getElementsByTagNameNS(W,'fldSimple')[0]),'7')

class PDFGeometry(unittest.TestCase):
    def test_bottom_data_not_footer(self):
        import fitz
        from scripts.pdf_import import convert
        from docx import Document
        d=fitz.open();p=d.new_page(width=595,height=842)
        p.insert_text((60,65),'Measured value below:');p.insert_text((90,815),'4217')
        out,r=convert(d.tobytes());self.assertIn('4217',[p.text for p in Document(io.BytesIO(out)).paragraphs]);self.assertFalse(r[0]['removed_footer'])
    def test_regional_table_keeps_empty_row_and_column(self):
        import fitz
        from scripts.pdf_regions import inspect
        d=fitz.open();p=d.new_page(width=595,height=842)
        for x in (60,120,180,240):p.draw_line((x,100),(x,160))
        for y in (100,120,140,160):p.draw_line((60,y),(240,y))
        for pos,s in [((65,115),'A'),((185,115),'B'),((65,155),'1'),((185,155),'2')]:p.insert_text(pos,s)
        r=inspect(p,'regression');rows=next(b['rows'] for b in r['blocks'] if b['kind']=='table')
        self.assertEqual(rows,[['A','','B'],['','',''],['1','','2']])

    def test_audit_catches_missing_bottom_value_and_substring(self):
        import fitz
        from scripts.pdf_audit_next import independent_pdf_audit
        from docx import Document
        d=fitz.open();p=d.new_page(width=595,height=842)
        p.insert_text((60,65),'Measured value below:');p.insert_text((90,815),'4217')
        out=Document();out.add_paragraph('Measured value below:');out.add_paragraph('14217');b=io.BytesIO();out.save(b)
        a=independent_pdf_audit(d.tobytes(),b.getvalue());self.assertIn('4217',a['pages'][0]['missing_or_visual_lines']);self.assertTrue(a['pages'][0]['review_required'])

    def test_equal_page_number_inside_body_is_kept(self):
        import fitz
        from scripts.pdf_import import convert
        from scripts.pdf_audit_next import independent_pdf_audit
        from docx import Document
        for x,label in [(295,True),(90,False)]:
            with self.subTest(x=x):
                d=fitz.open()
                for n in range(1,3):
                    p=d.new_page(width=595,height=842)
                    p.insert_text((60,65),'Measured value below:')
                    if label:p.insert_text((290,795),'Count')
                    p.insert_text((x,815),str(n))
                source=d.tobytes()
                out,r=convert(source)
                self.assertFalse(any(x['removed_footer'] for x in r))
                self.assertEqual([p.text for p in Document(io.BytesIO(out)).paragraphs if p.text in ('1','2')],['1','2'])
                omitted=Document();omitted.add_paragraph('Measured value below:');omitted.add_paragraph('Measured value below:')
                b=io.BytesIO();omitted.save(b)
                self.assertTrue(all(x['review_required'] for x in independent_pdf_audit(source,b.getvalue())['pages']))

    def test_audit_catches_numeric_decimal_tail(self):
        import fitz
        from scripts.pdf_audit_next import independent_pdf_audit
        from docx import Document
        d=fitz.open();p=d.new_page(width=595,height=842)
        p.insert_text((60,65),'Report');p.insert_text((90,815),'4217')
        for incorrect in ('0.4217','4217,1','-4217'):
            with self.subTest(incorrect=incorrect):
                out=Document();out.add_paragraph('Report');out.add_paragraph(incorrect);b=io.BytesIO();out.save(b)
                self.assertIn('4217',independent_pdf_audit(d.tobytes(),b.getvalue())['pages'][0]['missing_or_visual_lines'])

    def test_isolated_possible_footer_kept_and_flagged(self):
        import fitz
        from scripts.pdf_import import convert
        from scripts.pdf_audit_next import independent_pdf_audit
        from docx import Document
        d=fitz.open();p=d.new_page(width=595,height=842)
        p.insert_text((60,65),'Measured value below:')
        p.insert_text((295,815),'1')
        source=d.tobytes();out,report=convert(source)
        self.assertIn('1',[p.text for p in Document(io.BytesIO(out)).paragraphs])
        self.assertFalse(report[0]['removed_footer'])
        a=independent_pdf_audit(source,out)['pages'][0]
        self.assertEqual(a['possible_footer_preserved'],1)
        self.assertTrue(a['review_required'])

    def test_inferred_footer_removal_stays_manual_review(self):
        import fitz
        from scripts.pdf_import import convert
        from scripts.pdf_audit_next import independent_pdf_audit
        d=fitz.open()
        for i in range(1,4):
            p=d.new_page(width=595,height=842)
            p.insert_text((60,65),'Measured value below:')
            p.insert_text((295,815),str(i))
        source=d.tobytes();out,report=convert(source)
        self.assertTrue(all(x['removed_footer'] and x['review_required'] for x in report))
        self.assertTrue(all(x['footer_review_reason']=='diagnostic_omission_export_blocked' for x in report))
        a=independent_pdf_audit(source,out)['pages']
        self.assertTrue(all(x['footer_candidates_omitted_from_text_audit']==0 and x['review_required']
                            and x['repeated_footer_candidates']==1 and x['source_page_scope']=='unresolved' for x in a))
        scoped=independent_pdf_audit(source,out,ranges=[p['output_body_range'] for p in report])['pages']
        self.assertTrue(all(not x['token_sequence_match'] and x['missing_token_count']==1 and x['review_required'] for x in scoped))
        with self.assertRaisesRegex(ValueError,'нижних чисел'):convert(source,delivery=True)
