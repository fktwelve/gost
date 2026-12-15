"""Nonprinting overlays must never reappear as an editable corrected value."""
from contextlib import redirect_stderr, redirect_stdout
from io import BytesIO, StringIO
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest

import fitz
from docx import Document

from scripts.pdf_audit_next import import_evidence, independent_pdf_audit
from scripts.pdf_import import convert
from scripts.pdf_local import main
from scripts.pdf_text_paint import unverified_text_paint
from tests.test_pdf_clipped_captions import fixture as clipped
from tests.test_pdf_grid_stroke_guard import fixture as measured


def sign(page):
    return fitz.Rect(next(ch[3] for span in page.get_texttrace()
                          for ch in span['chars'] if chr(ch[0]) == '-'))


def paint(page, mode):
    box = sign(page)
    if mode == 'blank':
        box += (82, 0, 82, 0)
    if mode == 'image':
        pix = fitz.Pixmap(fitz.csRGB, (0, 0, 2, 2))
        pix.clear_with(255)
        page.insert_image(box, pixmap=pix, keep_proportion=False)
    elif mode == 'partial':
        page.draw_rect((box.x0, box.y0, box.x0+2, box.y1), color=None, fill=(.95, .95, .95))
    elif mode != 'normal':
        page.draw_rect(box, color=None, fill=(1, 1, 1), overlay=mode != 'behind')


def sample(mode, second=False):
    with fitz.open() as pdf, fitz.open(stream=measured()[0], filetype='pdf') as grid:
        if second:
            pdf.new_page().insert_text((60, 65), 'First page must not be delivered alone.')
        pdf.insert_pdf(grid)
        paint(pdf[-1], mode)
        return pdf.tobytes(no_new_id=True)


class PaintedText(unittest.TestCase):
    def test_mask_hides_sign_even_when_tokens_and_cell_map_match(self):
        def ink(source):
            with fitz.open(stream=source, filetype='pdf') as doc:
                page = doc[0]
                self.assertIn('-245.89', page.get_text())
                clip = sign(page) + (.2, .2, -.2, -.2)
                pix = page.get_pixmap(matrix=fitz.Matrix(4,4), clip=clip, colorspace=fitz.csGRAY)
                return sum(c < 248 for c in pix.samples)
        self.assertGreater(ink(sample('normal')), 0)
        raw = sample('mask')
        self.assertEqual(ink(raw), 0)
        # Re-read the original paint independently of native report flags.
        data, _ = convert(sample('normal'), delivery=True)
        proof = independent_pdf_audit(raw, data)
        item = proof['pages'][0]
        self.assertTrue(item['token_sequence_match'])
        self.assertEqual(item['table_projection']['cell_map'], 'MATCH')
        self.assertTrue(item['unverified_text_paint'])
        self.assertEqual(proof['status'], 'REVIEW')
        self.assertFalse(proof['layout_verified'])
        data, spans = convert(raw)
        self.assertTrue(spans[0]['review_required'] and spans[0]['unverified_text_paint'])
        self.assertEqual(import_evidence(raw,data,spans)['unverified_text_paint_pages'], [1])

    def test_masks_and_images_also_block_unruled_prose_and_equations(self):
        for text in ('Measured -245.89 kPa.', 'p = x - 12.345'):
            for mode in ('mask', 'partial', 'image'):
                with self.subTest(text=text, mode=mode), fitz.open() as pdf:
                    p = pdf.new_page()
                    p.insert_text((60,120), text)
                    if '=' in text:
                        p.insert_text((490,120), '(1)')
                    paint(p,mode)
                    with self.assertRaisesRegex(ValueError, 'Страница 1.*видимость') as exc:
                        convert(pdf.tobytes(), delivery=True)
                    self.assertNotIn(text, str(exc.exception))

    def test_real_background_or_independent_fill_does_not_change_table(self):
        for mode in ('normal', 'behind', 'blank'):
            with self.subTest(mode=mode):
                source = sample(mode)
                data, spans = convert(source, delivery=True)
                self.assertEqual(Document(BytesIO(data)).tables[0].cell(1,1).text, '-245.89')
                proof = import_evidence(source,data,spans)
                self.assertEqual(proof['status'], 'HORIZONTAL_TEXT_MATCH_ONLY')
                self.assertNotIn('unverified_text_paint_pages', proof)
                self.assertFalse(proof['layout_verified'])

    def test_caption_under_proven_clip_survives_but_decoy_clip_does_not(self):
        source = clipped()
        doc, spans = convert(source, delivery=True)
        self.assertEqual(spans[0]['clipped_caption_images'], 1)
        self.assertTrue(spans[0]['review_required'])
        self.assertIn('0,00127', ' '.join(p.text for p in Document(BytesIO(doc)).paragraphs))
        for mode in ('decoy', 'overlap'):
            with self.subTest(mode=mode), self.assertRaisesRegex(ValueError, 'видимость'):
                convert(clipped(mode), delivery=True)

    def test_second_page_veto_for_both_user_modes_and_native_post(self):
        source = sample('mask',second=True)
        with tempfile.TemporaryDirectory() as work:
            src = Path(work)/'input.pdf'
            src.write_bytes(source)
            out = Path(work)/'output.docx'
            for args in ([], ['--review-copy']):
                err = StringIO()
                with redirect_stderr(err), redirect_stdout(StringIO()), self.assertRaises(SystemExit) as exc:
                    main([str(src),str(out),*args])
                self.assertEqual(exc.exception.code, 2)
                self.assertIn('Страница 2', err.getvalue())
                self.assertNotIn('245.89', err.getvalue())
                self.assertEqual(list(Path(work).iterdir()), [src])
                self.assertEqual(src.read_bytes(), source)
        from scripts.local_server import Handler, HOST, PORT, ORIGIN
        h = object.__new__(Handler)
        h.server = SimpleNamespace(browser_build=None)
        h.path = '/gost/import-pdf'
        h.rfile = BytesIO(source)
        h.headers = {'Host':f'{HOST}:{PORT}', 'Origin':ORIGIN, 'X-fkgost-pdf-import':'1',
                     'Content-Type':'application/pdf', 'Content-Length':str(len(source))}
        result = []
        h.reply = lambda status,body,*args:result.append((status,body))
        with redirect_stderr(StringIO()):
            h.do_POST()
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0][0], 422)
        self.assertIn('Страница 2', result[0][1])
        self.assertNotIn('245.89', result[0][1])

    def test_unknown_paint_order_or_excessive_work_is_not_proof(self):
        page = SimpleNamespace(get_bboxlog=lambda:[('fill-path', (2,2,20,20))])
        self.assertTrue(unverified_text_paint(page, [{'seqno':0}]))
        page = SimpleNamespace(get_bboxlog=lambda:[('fill-path', (0,0,10,10))]*4097)
        self.assertTrue(unverified_text_paint(page, []))


if __name__ == '__main__':
    unittest.main()
