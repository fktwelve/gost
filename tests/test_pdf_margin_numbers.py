"""Synthetic-only controls. No private document required. Run in the audited repository."""
from io import BytesIO
from pathlib import Path
import contextlib, hashlib, io, json, subprocess, sys, tempfile, unittest
from unittest.mock import patch
import fitz
from docx import Document
from docx.oxml.ns import qn
from scripts.pdf_import import convert
from scripts.pdf_audit_next import independent_pdf_audit, import_evidence
from scripts.pdf_local import main

def make(*, number=True, hidden=False, grid=False, tagged=False, pads=True, duplicate=False, mask=False, chapters=True):
    with fitz.open() as pdf, fitz.open() as art:
        for i in [1,2]:
            page=pdf.new_page(width=595,height=842)
            if chapters:page.insert_text((65,40),'1. Start' if i==1 else '2. Results',fontsize=14,fontname='hebo')
            pic=art.new_page(width=120,height=76)
            pic.draw_rect(pic.rect,fill=(.32,.42,.66) if i==1 else (.76,.38,.29))
            pic.insert_text((7,25),'PX-'+str(i),fontsize=14)
            pic.draw_line((6,60),(110,13),width=i)
            page.insert_text((65,230),'After: -12.045 MPa.' if i==1 else 'End: +41.723 kPa.',fontsize=12)
            if grid and i==2:
                for x in [65,210,355]:
                    page.draw_line((x,106),(x,190))
                for y in [106,134,162,190]:
                    page.draw_line((65,y),(355,y))
                for j,row in enumerate((('Case','P, kPa'),('0001','-005.421'),('0002','+17.390'))):
                    for k,v in enumerate(row):
                        page.insert_text((75+145*k,125+28*j),v,fontsize=11)
            else:
                page.insert_image(fitz.Rect(65,105,215,200),pixmap=pic.get_pixmap())
            page.insert_text((65,70),'Start A: ID 004217.' if i==1 else 'Start B: ID 003142.',fontsize=12)
            if number:
                digits=f'{i:03d}' if pads else str(i)
                point=(297.5-fitz.get_text_length(digits,fontsize=12)/2,810)
                page.insert_text(point,digits,fontsize=12,render_mode=3 if hidden and i==1 else 0)
                if tagged:
                    xref=page.get_contents()[-1]
                    pdf.update_stream(xref,b'/Artifact <</Type /Pagination /Subtype /Footer>> BDC\n'+pdf.xref_stream(xref)+b'\nEMC\n')
                if mask:
                    page.draw_rect((270,785,320,823),color=None,fill=(1,1,1))
                if duplicate:
                    page.insert_text(point,digits,fontsize=12)
        return pdf.tobytes(no_new_id=True)

def body(docx):
    doc=Document(BytesIO(docx))
    result=[]
    for block in doc.element.body:
        if block.tag==qn('w:tbl'):
            result.append([[''.join(t.text or '' for t in c.iter(qn('w:t'))) for c in r.findall(qn('w:tc'))] for r in block.findall(qn('w:tr'))])
        if block.tag!=qn('w:p'):continue
        txt=''.join(t.text or '' for t in block.iter(qn('w:t'))).strip()
        if txt:result.append(txt)
        for ref in block.iter(qn('a:blip')):
            p=doc.part.related_parts[ref.get(qn('r:embed'))]
            result.append('PNG:'+hashlib.sha256(p.blob).hexdigest())
    return result

def audit(src,out,report):
    return independent_pdf_audit(src,out,ranges=[p['output_body_range'] for p in report])['pages']

def call(src, review=False):
    with tempfile.TemporaryDirectory() as d:
        pdf=Path(d)/'control.pdf';result=Path(d)/'control.docx'
        pdf.write_bytes(src)
        with contextlib.redirect_stderr(io.StringIO()),contextlib.redirect_stdout(io.StringIO()) as buff:
            try:rc=main([str(pdf),str(result)]+(['--review-copy'] if review else []))
            except SystemExit as exc:rc=exc.code
        info=buff.getvalue().splitlines()
        info=json.loads(info[-1]) if info and info[-1].startswith('{') else {}
        assert pdf.read_bytes()==src
        return rc,info,result.read_bytes() if result.exists() else None
class MarginNumberTest(unittest.TestCase):
    def checked(self,src,markers):
        native,report=convert(src,delivery=True)
        for i,page in enumerate(report):
            with self.subTest(page=i+1):
                self.assertEqual(body(native)[page['output_body_range'][1]-1],markers[i])
                self.assertFalse(page['removed_footer'])
                self.assertTrue(page['preserved_footer_candidate'] and page['review_required'])
                self.assertEqual(page['footer_semantics'],'UNVERIFIED')
        for p in audit(src,native,report):
            self.assertTrue(p['review_required'])
            self.assertEqual(p['footer_candidates_omitted_from_text_audit'],0)
            self.assertEqual(p['repeated_footer_candidates'],1)
            self.assertTrue(p['token_sequence_match'])
            if p['source_images']:
                self.assertEqual(p['isolated_picture_flow']['status'],'MATCH')
            if p['source_grids']:
                self.assertFalse(p['table_mismatch'])
                self.assertEqual(p['table_projection']['external_flow'],'MATCH')
        proof=import_evidence(src,native,report)
        self.assertEqual(proof['status'],'REVIEW')
        self.assertEqual(proof['review_pages'],[1,2])
        self.assertFalse(proof['layout_verified'])
        return native,report

    def test_exact_source_terminal_after_signed_measurements_and_png(self):
        for padded in [True,False]:
            with self.subTest(padded=padded):
                src=make(pads=padded)
                markers=['001','002'] if padded else ['1','2']
                bare=body(convert(make(number=False),delivery=True)[0])
                native,rr=self.checked(src,markers)
                expected=bare[:4]+markers[:1]+bare[4:]+markers[1:]
                self.assertEqual(body(native),expected)
                self.assertEqual(expected[1::5],['Start A: ID 004217.','Start B: ID 003142.'])
                self.assertEqual(expected[3::5],['After: -12.045 MPa.','End: +41.723 kPa.'])
                self.assertEqual(len(set(expected[2::5])),2)
                rc,info,word=call(src)
                self.assertEqual((rc,info['status'],word),(2,'REVIEW_REQUIRED',None))
                rc,info,word=call(src,True)
                self.assertEqual((rc,info['status'],info['layout_verified']),(0,'REVIEW_COPY',False))
                self.assertEqual(info['unverified_margin_numbers'],[1,2])
                self.assertIn('144 dpi',info['margin_render'])
                expected[0],expected[5]='Start','Results'  # Word numbering is verified on the physical pages.
                self.assertEqual(body(word)[-len(expected):],expected)

    def test_editable_grid_cells_and_visual_unchanged(self):
        src=make(grid=True)
        native,rr=self.checked(src,['001','002'])
        expected=body(native)
        self.assertEqual(expected[7],[['Case','P, kPa'],['0001','-005.421'],['0002','+17.390']])
        rc,info,word=call(src,True)
        self.assertEqual((rc,info['status']),(0,'REVIEW_COPY'))
        seq=body(word)
        expected[0],expected[5]='Start','Results'
        self.assertEqual(seq[-11:],expected[:7]+['Таблица 1 – [Название таблицы]']+expected[7:])

    def test_visual_order_and_number_edits_remain_detectable(self):
        src=make()
        native,rr=self.checked(src,['001','002'])
        for mutation in ('drop','pad','change_sign','unit','move_picture','swap_media'):
            with self.subTest(mutation=mutation):
                doc=Document(BytesIO(native))
                p=doc.paragraphs
                if mutation=='drop':p[4].clear()
                if mutation=='pad':p[4].text='1'
                if mutation=='change_sign':p[3].text='After: +12.045 MPa.'
                if mutation=='unit':p[3].text='After: -12.045 kPa.'
                if mutation=='move_picture':p[1]._p.addprevious(p[2]._p)
                if mutation=='swap_media':
                    a,b=list(doc.element.body.iter(qn('a:blip')))
                    a.set(qn('r:embed'),b.get(qn('r:embed')))
                buf=BytesIO();doc.save(buf)
                row=audit(src,buf.getvalue(),rr)[0]
                self.assertNotEqual(row['isolated_picture_flow']['status'],'MATCH')
                self.assertTrue(row['review_required'])
                if mutation not in ('move_picture','swap_media'):
                    self.assertFalse(row['token_sequence_match'])

    def test_formatter_drift_cannot_escape_in_review_copy(self):
        src=make(grid=True)
        rc,info,word=call(src,True)
        self.assertEqual(rc,0)
        self.assertIn('001',body(word))
        for change in ('marker','picture','cell','sign','unit'):
            with self.subTest(change=change):
                doc=Document(BytesIO(word))
                if change=='marker':
                    next(p for p in doc.paragraphs if p.text=='001').clear()
                if change=='picture':
                    next(p for p in doc.paragraphs if list(p._p.iter(qn('a:blip')))).clear()
                if change=='cell':doc.tables[-1].cell(1,1).text='005.421'
                if change in ('sign','unit'):
                    p=next(p for p in doc.paragraphs if p.text.startswith('After:'))
                    p.text='After: +12.045 MPa.' if change=='sign' else 'After: -12.045 kPa.'
                data=BytesIO();doc.save(data)
                with patch('scripts.process.process',return_value=(data.getvalue(),[])):
                    rc,_,bad=call(src,True)
                self.assertEqual((rc,bad),(2,None))

    def test_unsafe_paint_rejected_even_for_explicit_draft(self):
        for mode in ('hidden','duplicate','mask'):
            for review in (False,True):
                with self.subTest(mode=mode,review=review):
                    rc,_,word=call(make(**{mode:True}),review)
                    self.assertEqual((rc,word),(2,None))

    def test_raw_cli_cannot_bypass_review(self):
        with tempfile.TemporaryDirectory() as d:
            src=Path(d)/'control.pdf';dst=Path(d)/'control.docx'
            src.write_bytes(make())
            proc=subprocess.run([sys.executable,'-m','scripts.pdf_import',str(src),str(dst)],
                                capture_output=True,text=True,timeout=30)
            self.assertEqual(proc.returncode,2)
            self.assertIn('--review-copy',proc.stderr)
            self.assertFalse(dst.exists())

    def test_tag_does_not_authorize_suppression_or_semantic_pass(self):
        # Actual /Pagination /Footer markup is present around the anchored text
        # operation; merely seeing such a tag does not authorize deleting data.
        src=make(tagged=True)
        with fitz.open(stream=src,filetype='pdf') as pdf:
            for i,page in enumerate(pdf):
                code=pdf.xref_stream(page.get_contents()[-1])
                self.assertTrue(code.startswith(b'/Artifact <</Type /Pagination /Subtype /Footer>> BDC'))
                self.assertTrue(code.endswith(b'EMC\n'))
                self.assertIn(f'{i+1:03d}'.encode().hex().encode(),code)
        data,rr=convert(src)
        self.assertTrue(all(x['footer_export_blocked'] and x['review_required'] for x in rr))
        for flag in [False,True]:
            rc,_,word=call(src,flag)
            self.assertEqual((rc,word),(2,None))

    def test_legacy_post_cannot_bypass_review(self):
        # Exercise the actual handler with in-memory request/response streams.
        # No listener needs to be opened for this regression.
        from scripts.local_server import Handler,HOST,PORT,ORIGIN
        from types import SimpleNamespace
        for kwargs in ({},{'mask':True}):
            raw=make(**kwargs)
            handler=object.__new__(Handler)
            handler.server=SimpleNamespace(browser_build=None)
            handler.path='/gost/import-pdf'
            handler.rfile=BytesIO(raw)
            handler.headers={'Host':f'{HOST}:{PORT}','Origin':ORIGIN,'X-fkgost-pdf-import':'1',
                             'Content-Length':str(len(raw)),'Content-Type':'application/pdf'}
            replies=[]
            handler.reply=lambda status,data,*args:replies.append((status,data))
            with contextlib.redirect_stderr(io.StringIO()):
                handler.do_POST()
            self.assertEqual(len(replies),1)
            self.assertEqual(replies[0][0],422)
            self.assertIsInstance(replies[0][1],str)

    def test_unanchored_or_long_documents_have_no_unsafe_delivery(self):
        for src in [make(chapters=False),self.three_pages()]:
            native,rr=convert(src)
            self.assertTrue(all(p.get('footer_export_blocked') and p['review_required'] for p in rr))
            ev=import_evidence(src,native,rr)
            self.assertEqual(ev['status'],'REVIEW')
            self.assertEqual(ev['unverified_margin_omission_export_blocked'],[i+1 for i in range(len(rr))])
            for row in audit(src,native,rr):
                self.assertFalse(row['token_sequence_match'])
                self.assertEqual(row['missing_token_count'],1)
                self.assertTrue(row['review_required'])
            for flag in (False,True):
                rc,_,word=call(src,flag)
                self.assertEqual((rc,word),(2,None))

    @staticmethod
    def three_pages():
        with fitz.open(stream=make(),filetype='pdf') as d:
            p=d.new_page(width=595,height=842)
            p.insert_text((65,40),'3. Observations',fontname='hebo',fontsize=14)
            p.insert_text((65,70),'Another signed value: +62.05 kPa.',fontsize=12)
            p.insert_text((287.492,810),'003',fontsize=12)
            return d.tobytes(no_new_id=True)

    def test_renderer_missing_never_yields_a_draft(self):
        with patch('scripts.pdf_margin_proof.shutil.which',return_value=None), \
             patch('scripts.pdf_margin_proof.Path.is_file',return_value=False):
            rc,_,word=call(make(),True)
        self.assertEqual((rc,word),(2,None))

    def test_actual_render_pixel_and_page_vetoes(self):
        from scripts.pdf_margin_proof import _render
        rendered=[]
        def record(a,b):
            rendered.extend(_render(a,b))
            return rendered
        src=make()
        with patch('scripts.pdf_margin_proof._render',side_effect=record):
            rc,_,word=call(src,True)
        self.assertEqual(rc,0)
        self.assertIsNotNone(word)
        ref,original=rendered
        for defect in ('extra_ink','lost_page','replaced_render','moved_page'):
            with self.subTest(defect=defect),fitz.open(stream=original,filetype='pdf') as pdf:
                if defect=='extra_ink':pdf[2].draw_rect((60,420,75,435),fill=(0,0,0))
                if defect=='lost_page':pdf.delete_page(3)
                if defect=='moved_page':pdf.move_page(3,2)
                altered=ref if defect=='replaced_render' else pdf.tobytes(no_new_id=True)
                with patch('scripts.pdf_margin_proof._render',return_value=[ref,altered]):
                    rc,_,word=call(src,True)
                self.assertEqual((rc,word),(2,None))
