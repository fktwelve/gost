"""A math glyph in prose is not proof that the entire line is a figure."""
import io
import unittest
import fitz
from docx import Document
from scripts.pdf_import import convert
from scripts.pdf_audit_next import independent_pdf_audit

A='The engineer carefully checked factor '
B=' and recorded the exact readings, without rounding.'
M='𝑓'

def pdf(mode):
    # A deterministic font without system fonts: send one base-14 painted F
    # with a ToUnicode map for the mathematical italic letter. The large
    # private regression separately checks the original embedded math font.
    doc=fitz.open()
    p=doc.new_page()
    a=p.insert_font(fontname='tiro')
    b=p.insert_font(fontname='helv')
    assert a!=b
    link=doc.get_new_xref()
    doc.update_object(link,'<<>>')
    doc.update_stream(link,b'''/CIDInit /ProcSet findresource begin
12 dict begin begincmap
/CIDSystemInfo << /Registry (Adobe) /Ordering (UCS) /Supplement 0 >> def
/CMapName /InlineFixture def /CMapType 2 def
1 begincodespacerange <00> <FF> endcodespacerange
1 beginbfchar <46> <D835DC53> endbfchar
endcmap CMapName currentdict /CMap defineresource pop end end''')
    doc.xref_set_key(b,'ToUnicode',f'{link} 0 R')
    y=90
    x=30
    key=lambda v: p.insert_text(v[0],v[1],fontname=v[2],fontsize=v[3],render_mode=v[4])
    key(((x,y),A,'tiro',14,0))
    x+=fitz.get_text_length(A,fontname='tiro',fontsize=14)
    shifted=mode=='raised'
    size=10 if shifted else 14
    key(((x,y-(3 if shifted else 0)),'F','helv',size,3 if mode=='hidden' else 0))
    x+=fitz.get_text_length('F',fontname='helv',fontsize=size)
    key(((x,y),(' = '+B) if mode=='formula' else B,'tiro',14,0))
    if mode=='mark':
        p.draw_line((80,91),(135,91),color=(0,0,0))
    source=doc.tobytes();doc.close()
    return source

class FlatInlineProse(unittest.TestCase):
    def test_move_only_flat_native_letters_to_editable_text(self):
        src=pdf('positive')
        data,pages=convert(src)
        d=Document(io.BytesIO(data))
        self.assertEqual([p.text for p in d.paragraphs],[A+M+B])
        self.assertEqual(len(d.inline_shapes),0)
        self.assertEqual(pages[0]['flat_inline_math_lines'],1)
        self.assertTrue(pages[0]['review_required'])
        self.assertTrue(independent_pdf_audit(src,data)['pages'][0]['token_sequence_match'])

    def test_raised_hidden_operator_and_graphics_are_not_admitted(self):
        for mode in ('raised','hidden','formula','mark'):
            with self.subTest(mode=mode):
                data,pages=convert(pdf(mode))
                self.assertFalse(pages[0].get('flat_inline_math_lines'))
                self.assertTrue(len(Document(io.BytesIO(data)).inline_shapes)>=1)
