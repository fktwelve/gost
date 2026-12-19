"""Synthetic fixtures only. No action is opened and no source annotation is logged."""
from io import BytesIO
from pathlib import Path
import contextlib,json,sys,tempfile,unittest
import fitz
from docx import Document
from scripts.pdf_import import convert
from scripts.pdf_local import main
from scripts.pdf_audit_next import independent_pdf_audit,import_evidence

def fixture(mode):
    with fitz.open() as pdf:
        p=pdf.new_page()
        p.insert_text((60,65),'Measured 12.045 MPa.')
        data='Correction 777.123'
        if mode=='invisible':p.insert_text((60,110),data,render_mode=3)
        if mode=='white':p.insert_text((60,110),data,color=(1,1,1))
        if mode=='transparent':p.insert_text((60,110),data,fill_opacity=0)
        if mode=='layer':p.insert_text((60,110),data,oc=pdf.add_ocg('hidden',on=False))
        if mode=='comment':p.add_text_annot((60,110),data)
        if mode=='freetext':p.add_freetext_annot((60,100,240,140),data)
        if mode=='highlight':p.add_highlight_annot((60,48,160,65))
        if mode=='form':
            widget=fitz.Widget();widget.field_type=fitz.PDF_WIDGET_TYPE_TEXT
            widget.field_name='observation';widget.field_value=data
            widget.rect=fitz.Rect(60,100,270,140);p.add_widget(widget)
        if mode=='uri':
            p.insert_link({'kind':fitz.LINK_URI,'from':fitz.Rect(60,48,170,68),
                           'uri':'https://example.invalid/never-follow'})
        if mode=='goto':
            p.insert_link({'kind':fitz.LINK_GOTO,'from':fitz.Rect(60,48,170,68),
                           'page':0,'to':fitz.Point(60,40)})
        if mode=='embedded':pdf.embfile_add('data.bin',b'not transferred')
        return pdf.tobytes()


class NativeVisibility(unittest.TestCase):
    def test_isolated_normal_text_still_imports(self):
        raw,pages=convert(fixture('normal'),delivery=True)
        self.assertIn('12.045',Document(BytesIO(raw)).paragraphs[0].text)
        self.assertFalse(pages[0]['review_required'])

    def test_ambiguous_paint_and_annotations_fail_before_export(self):
        for mode in ('invisible','white','transparent','layer','comment','freetext','highlight','form','uri'):
            with self.subTest(mode=mode),self.assertRaises(ValueError) as err:
                convert(fixture(mode),delivery=True)
            self.assertNotIn('777.123',str(err.exception))
            self.assertNotIn('example.invalid',str(err.exception))

    def test_independent_check_rejects_apparently_equal_text_for_unsupported_source(self):
        raw,_=convert(fixture('normal'),delivery=True)
        for mode in ('invisible','white','transparent','layer','comment','freetext','highlight','form','uri','goto','embedded'):
            with self.subTest(mode=mode):
                report=independent_pdf_audit(fixture(mode),raw)
                self.assertEqual(report['status'],'REVIEW')

    def test_goto_and_attachments_remain_distinct(self):
        for mode in ('goto','embedded'):
            src=fixture(mode)
            raw,pages=convert(src,delivery=True)
            proof=import_evidence(src,raw,pages)
            self.assertEqual(proof['status'],'REVIEW')
            if mode=='goto':
                self.assertEqual(pages[0]['internal_links_unverified'],1)
                self.assertEqual(proof['review_pages'],[1])
            else:
                self.assertEqual(proof['attachments_not_transferred'],1)
                self.assertEqual(proof['review_pages'],[])

    def test_explicit_review_does_not_authorize_hidden_export(self):
        import io
        with tempfile.TemporaryDirectory() as folder:
            src=Path(folder)/'src.pdf';dst=Path(folder)/'result.docx'
            for mode in ('invisible','white','transparent','layer','comment','freetext','highlight','form','uri'):
                src.write_bytes(fixture(mode))
                for flag in ([],['--review-copy']):
                    with self.subTest(mode=mode,flag=flag),contextlib.redirect_stderr(io.StringIO()) as err,contextlib.redirect_stdout(io.StringIO()),self.assertRaises(SystemExit) as exc:
                        main([str(src),str(dst),*flag])
                    self.assertEqual(exc.exception.code,2)
                    self.assertFalse(dst.exists())
                    self.assertNotIn('777.123',err.getvalue())
                    self.assertNotIn('example.invalid',err.getvalue())

    def test_links_and_embedded_files_require_explicit_warning(self):
        import io
        with tempfile.TemporaryDirectory() as folder:
            for mode in ('goto','embedded'):
                src=Path(folder)/(mode+'.pdf');dst=Path(folder)/(mode+'.docx')
                src.write_bytes(fixture(mode))
                with contextlib.redirect_stdout(io.StringIO()) as buf:
                    self.assertEqual(main([str(src),str(dst)]),2)
                self.assertEqual(json.loads(buf.getvalue().splitlines()[-1])['status'],'REVIEW_REQUIRED')
                self.assertFalse(dst.exists())
                with contextlib.redirect_stdout(io.StringIO()) as buf:
                    self.assertEqual(main([str(src),str(dst),'--review-copy']),0)
                data=json.loads(buf.getvalue().splitlines()[-1])
                self.assertEqual(data['status'],'REVIEW_COPY')
                self.assertIn('link_warning' if mode=='goto' else 'attachment_warning',data)
                self.assertTrue(dst.is_file())
