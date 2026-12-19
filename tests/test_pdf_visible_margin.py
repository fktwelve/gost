"""Synthetic narrow margin profile: compare actual source ink before offering a draft."""
from pathlib import Path
import json,subprocess,sys,tempfile,unittest
from unittest.mock import patch
import fitz
from tests.test_pdf_margin_numbers import body,call,make
from scripts.pdf_import import convert

def fixture(mode):
    with fitz.open(stream=make(grid=True),filetype='pdf') as d:
        page=d[1]
        if mode=='paragraph':
            page.draw_rect((91,216,190,234),color=None,fill=(1,1,1))
        elif mode=='cell':
            page.draw_rect((214,141,292,162),color=None,fill=(1,1,1))
        elif mode=='row':
            page.draw_rect((68,138,353,159),color=None,fill=(1,1,1))
        elif mode=='background':
            # Real light fill in an unused part of the second cell, behind the grid.
            page.draw_rect((272,141,350,162),color=None,fill=(.96,.96,.96),overlay=False)
        elif mode in ('clip','partial'):
            for idx in page.get_contents():
                b=d.xref_stream(idx)
                if b'612 Tm' in b:
                    rect=b'1 1 98 842' if mode=='clip' else b'1 614 594 215'
                    d.update_stream(idx,b'q\n'+rect+b' re W n\n'+b+b'\nQ\n')
        elif mode=='layer':
            page.insert_text((200,310),'Hidden 123.',oc=d.add_ocg('hidden',on=False))
        elif mode=='alpha':
            page.insert_text((200,310),'Almost hidden 123.',fill_opacity=.01)
        elif mode=='pale':
            # Paint can be visible to extraction even when close to white.
            for idx in page.get_contents():
                b=d.xref_stream(idx)
                if b'612 Tm' in b:d.update_stream(idx,b'q .999 g\n'+b+b'\nQ\n')
        elif mode!='normal':raise ValueError('unknown control')
        return d.tobytes(no_new_id=True)

def ink(src,box):
    with fitz.open(stream=src,filetype='pdf') as d:
        p=d[1]
        pix=p.get_pixmap(matrix=fitz.Matrix(2,2),clip=fitz.Rect(box),alpha=False,colorspace=fitz.csGRAY)
        return sum(x<235 for x in pix.samples)

def invoke(src):
    """Actual user-facing command. Never inspect a private document."""
    with tempfile.TemporaryDirectory() as d:
        path=Path(d)/'control.pdf';dest=Path(d)/'control.docx'
        path.write_bytes(src)
        p=subprocess.run([sys.executable,'-B','-m','scripts.pdf_local',str(path),str(dest),'--review-copy'],
                         capture_output=True,text=True,timeout=90)
        if path.read_bytes()!=src:raise AssertionError('source modified')
        status=json.loads(p.stdout.splitlines()[-1])['status'] if not p.returncode else 'BLOCKED'
        return p.returncode,status,dest.read_bytes() if dest.exists() else None,p.stderr

class MarginInk(unittest.TestCase):
    def test_partial_or_covered_text_never_enters_delivery(self):
        for mode in ('paragraph','cell','row','clip','partial','layer','alpha','pale'):
            with self.subTest(mode=mode):
                source=fixture(mode)
                self.assertEqual(ink(source,(282,795,315,820)),ink(fixture('normal'),(282,795,315,820)))
                if mode in ('paragraph','cell','row','clip','partial'):
                    box=(220,143,266,157) if mode in ('cell','row') else (96,217,165,233)
                    self.assertLess(ink(source,box),ink(fixture('normal'),box))
                    # The forensic reader must remain usable; never reclassify as PASS.
                    _,rows=convert(source)
                    self.assertTrue(rows[1]['review_required'])
                rc,status,content,error=invoke(source)
                self.assertEqual((rc,status,content is None),(2,'BLOCKED',True))
                if mode not in ('layer','alpha'):
                    self.assertIn('Страница 2',error)
                    self.assertIn('видимость',error)
                with self.assertRaises(ValueError):convert(source,delivery=True)

    def test_clean_and_unrelated_ink_still_offer_only_a_review_copy(self):
        self.assertNotEqual(fixture('normal'),fixture('background'))
        with fitz.open(stream=fixture('background'),filetype='pdf') as d:
            fills=[x for x in d[1].get_drawings() if x['type']=='f']
            self.assertEqual(len(fills),1)
            self.assertFalse(any(fills[0]['rect'].intersects(fitz.Rect(w[:4])) for w in d[1].get_text('words')))
        expected=None
        for mode in ('normal','background'):
            with self.subTest(mode=mode):
                source=fixture(mode)
                rc,info,word=call(source)
                self.assertEqual((rc,info.get('status'),word),(2,'REVIEW_REQUIRED',None))
                rc,status,content,_=invoke(source)
                self.assertEqual((rc,status),(0,'REVIEW_COPY'))
                blocks=body(content)
                self.assertEqual(blocks[-3:],[[['Case','P, kPa'],['0001','-005.421'],['0002','+17.390']],
                                                'End: +41.723 kPa.','002'])
                self.assertIn('001',blocks)
                self.assertIn('After: -12.045 MPa.',blocks)
                self.assertEqual(sum(isinstance(x,str) and x.startswith('PNG:') for x in blocks),1)
                if expected is not None:self.assertEqual(blocks,expected)
                expected=blocks

    def test_partial_paint_over_real_render_vetoes_even_unchanged_word_text(self):
        from scripts.pdf_margin_proof import _render
        rendered=[]
        def record(a,b):
            rendered.extend(_render(a,b))
            return rendered
        src=fixture('normal')
        with patch('scripts.pdf_margin_proof._render',side_effect=record):
            rc,_,word=call(src,True)
        self.assertEqual(rc,0)
        self.assertIsNotNone(word)
        ref,original=rendered
        with fitz.open(stream=original,filetype='pdf') as pdf:
            marker=pdf[3].search_for('002')[-1]
            page=pdf[3]
            page.draw_rect((marker.x0,marker.y0,marker.x0+6,marker.y1),color=None,fill=(1,1,1))
            self.assertIn('002',[x[4] for x in page.get_text('words')])
            altered=pdf.tobytes(no_new_id=True)
        with patch('scripts.pdf_margin_proof._render',return_value=[ref,altered]):
            rc,_,word=call(src,True)
        self.assertEqual((rc,word is None),(2,True))
