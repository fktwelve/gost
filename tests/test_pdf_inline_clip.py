"""Public bad-CMap test: the page draws Xi but copy/paste yields punctuation."""
from io import BytesIO
import json
import unittest

import fitz
from docx import Document
from docx.oxml.ns import qn

from engine_py.fkgost.autonomous import format_docx
from scripts.pdf_import import convert
from tests.test_styles import PROFILE


def trial(case='ok'):
 with fitz.open() as pdf:
  p=pdf.new_page()
  p.insert_text((60,65),'Original paragraph before')
  p.insert_text((60,110),'Before test ',fontsize=14)
  p.insert_text((161,110),' and after.',fontsize=14)
  font=p.insert_font(fontname='tiro')
  p.insert_text((140,110),'X',fontsize=14,fontname='tiro')
  a=p.get_contents()[-1]
  p.insert_text((154,114 if case!='level' else 110),'i',fontsize=8,fontname='tiro')
  b=p.get_contents()[-1]
  if case!='ordinary':
   cmap=pdf.get_new_xref()
   pdf.update_object(cmap,'<<>>')
   pdf.update_stream(cmap,b'''/CIDInit /ProcSet findresource begin 12 dict begin begincmap
   /CMapType 2 def 1 begincodespacerange <00> <FF> endcodespacerange
   2 beginbfchar <58> <0022> <69> <0021> endbfchar
   endcmap CMapName currentdict /CMap defineresource pop end end''')
   pdf.xref_set_key(font,'ToUnicode',str(cmap)+' 0 R')
  stream=pdf.xref_stream(a)+pdf.xref_stream(b)
  if case!='noclip':
   clip=('q 137 %d 23 %d re W n '%(p.rect.height-(116 if case!='too-tall' else 122),19 if case!='too-tall' else 25)).encode()
   stream=clip+stream+b' Q'
  pdf.update_stream(a,stream)
  pdf.update_stream(b,b' ')
  if case=='stroke':p.draw_line((130,108),(170,108),color=(1,0,0))
  if case=='twice':p.insert_text((154,114),'i',fontsize=8,fontname='tiro')
  if case=='edge':p.draw_line((137,99),(137,110),color=(0,0,0))
  if case=='hidden':p.insert_text((145,110),'H',render_mode=3)
  p.insert_text((60,150),'Original paragraph after')
  # A separate rotated mark selects regional recovery.
  p.insert_text((420,650),'Stamp',rotate=90)
  data=pdf.tobytes()
 return data


class InlineCrops(unittest.TestCase):
    def test_fragment_in_true_body_slot_after_two_format_passes(self):
        src=trial()
        data,meta=convert(src)
        self.assertEqual(meta[0].get('inline_formula_crops'),1)
        self.assertTrue(meta[0]['review_required'])
        self.assertEqual(meta[0]['visuals'],2)
        with fitz.open(stream=src,filetype='pdf') as pdf:
            region=fitz.Rect(137,97,160,116)
            expected=pdf[0].get_pixmap(matrix=fitz.Matrix(3,3),clip=region).tobytes('png')
            self.assertIn('"',pdf[0].get_text())
        for i in range(3):
            doc=Document(BytesIO(data))
            mixed=[p for p in doc.paragraphs if p.text.startswith('Before test')]
            self.assertEqual(len(mixed),1)
            p=mixed[0]
            self.assertEqual([r.text for r in p.runs],['Before test ','',' and after.'])
            self.assertEqual(p._p.xpath('.//w:position/@w:val'),['12','12'])
            self.assertEqual(len(p._p.xpath('.//wp:inline')),1)
            shape=p._p.xpath('.//wp:inline')[0]
            self.assertEqual(json.loads(shape.docPr.get('descr'))['bbox'],list(region))
            ident=shape.graphic.graphicData.pic.blipFill.blip.embed
            self.assertEqual(doc.part.related_parts[ident].blob,expected)
            if i<2:data=format_docx(data,PROFILE)['bytes']

    def test_author_text_and_ambiguous_clips_are_not_reclassified(self):
        for case in ('ordinary','noclip','level','stroke','twice','edge','hidden','too-tall'):
            with self.subTest(case=case):
                data,meta=convert(trial(case))
                self.assertFalse(meta[0].get('inline_formula_crops'))
                doc=Document(BytesIO(data))
                if case=='ordinary':self.assertIn('X i',doc.paragraphs[1].text)

    def test_caption_alone_never_preserves_a_random_text_shift(self):
        for change in ('extreme','wrong','resized','name','anchor'):
            with self.subTest(change=change):
                data,_=convert(trial())
                doc=Document(BytesIO(data))
                p=doc.paragraphs[1]._p
                if change in ('extreme','wrong'):
                    for pos in p.xpath('.//w:position'):
                        pos.set(qn('w:val'),'320' if change=='extreme' else '11')
                elif change=='resized':p.xpath('.//wp:extent')[0].set('cx','9000000')
                elif change=='name':p.xpath('.//wp:docPr')[0].set('name','Picture 1')
                else:p.xpath('.//wp:inline')[0].tag=qn('wp:anchor')
                stream=BytesIO();doc.save(stream)
                if change=='anchor':
                    # Exercise the guard before normalisation converts a floating
                    # drawing to a separate inline paragraph.
                    from engine_py.fkgost.strict import visual_contract
                    from engine_py.fkgost.opc import Package
                    pkg=Package(stream.getvalue())
                    visual_contract(pkg,PROFILE)
                    self.assertFalse(any(n.localName=='position' for n in pkg.document.getElementsByTagNameNS('*','position')))
                    continue
                output=format_docx(stream.getvalue(),PROFILE)['bytes']
                line=next(p for p in Document(BytesIO(output)).paragraphs if 'Before test' in p.text)
                self.assertFalse(line._p.xpath('.//w:position'))
