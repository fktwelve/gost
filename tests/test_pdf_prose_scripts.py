"""Public raised and lowered text fixtures; no formula reconstruction."""
from io import BytesIO
import unittest
import fitz
from docx import Document
from scripts.pdf_import import convert


def example(*,shift=1.2,size=8,gap=0,base='S',regional=False,raise_power=False):
    with fitz.open() as pdf:
        p=pdf.new_page()
        def add(x,y,t,z):
            p.insert_text((x,y),t,fontsize=z)
            return x+fitz.get_text_length(t,fontsize=z)
        if raise_power:
            # One tilted stamp selects the conservative regional path.
            x=add(80,100,'Measured in m',12)
            x=add(x,95.5,'3',8)
            add(x,100,'/day.',12)
        else:
            x=add(80,100,'Reading '+base,12)
            x=add(x+gap,100+shift,'xy',size)
            add(x,100,', then Sxy unchanged.',12)
        if regional:p.insert_text((410,670),'Stamp',rotate=90)
        return pdf.tobytes()


def marks(doc):
    return [(r.text,'up' if r.font.superscript else 'down')
            for p in doc.paragraphs for r in p.runs if r.font.superscript or r.font.subscript]


class ProseScripts(unittest.TestCase):
    def test_only_the_lowered_occurrence_is_marked(self):
        for regional in (False,True):
            data,report=convert(example(regional=regional))
            doc=Document(BytesIO(data))
            self.assertEqual(doc.paragraphs[0].text,'Reading Sxy, then Sxy unchanged.')
            self.assertEqual(marks(doc),[('xy','down')])
            self.assertEqual(doc.paragraphs[0].runs[0].text,'Reading S')
            self.assertTrue(report[0]['review_required'])
            self.assertEqual(report[0]['prose_scripts'],1)

    def test_volume_unit_and_subscript_survive_both_passes(self):
        from engine_py.fkgost.autonomous import format_docx
        from tests.test_styles import PROFILE
        for up in (True,False):
            data,_=convert(example(raise_power=up,regional=True))
            for step in range(3):
                doc=Document(BytesIO(data))
                self.assertEqual(marks(doc),[('3','up')] if up else [('xy','down')])
                probe='m3/day.' if up else 'Reading Sxy, then Sxy unchanged.'
                self.assertEqual(sum(probe in p.text for p in doc.paragraphs),1)
                if step!=2:data=format_docx(data,PROFILE)['bytes']

    def test_unrelated_spans_or_a_gap_are_not_indices(self):
        for options in ({'size':12},{'shift':0},{'shift':6},{'gap':2},{'base':'Words'}):
            with self.subTest(**options):
                data,_=convert(example(**options))
                self.assertFalse(marks(Document(BytesIO(data))))
