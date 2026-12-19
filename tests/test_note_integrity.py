"""Mutation and normal-format controls for note preservation."""
import io
import unittest

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.opc.packuri import PackURI
from docx.opc.part import Part

from engine_py.fkgost.acceptance import compare
from engine_py.fkgost.autonomous import format_docx
from engine_py.fkgost.opc import W
from scripts.stress_matrix import PROFILE

R = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships/'


def example(kind, refs=(1, 2), values=('Один', 'Два'), target='https://example.org/a'):
    d = Document()
    d.add_heading('Введение', 1)
    para = d.add_paragraph('Текст с примечаниями.')
    for ident in refs:
        n = OxmlElement('w:'+kind+'Reference')
        n.set(qn('w:id'), str(ident))
        para.add_run()._r.append(n)
    notes = []
    for ident, text in enumerate(values, 1):
        notes.append(f'<w:{kind} w:id="{ident}"><w:p><w:r><w:t>{text}</w:t></w:r>'
                     f'<w:hyperlink r:id="rId1"><w:r><w:t>Источник</w:t></w:r></w:hyperlink>'
                     f'</w:p></w:{kind}>')
    data = f'<w:{kind}s xmlns:w="{W}" xmlns:r="{R[:-1]}">{"".join(notes)}</w:{kind}s>'.encode()
    part = Part(PackURI(f'/word/{kind}s.xml'), f'application/vnd.openxmlformats-officedocument.wordprocessingml.{kind}s+xml', data, d.part.package)
    part.relate_to(target, R+'hyperlink', is_external=True)
    d.part.relate_to(part, R+kind+'s')
    out = io.BytesIO()
    d.save(out)
    return out.getvalue()


class NoteIntegrity(unittest.TestCase):
    def test_removed_swapped_or_repeated_reference_is_not_a_pass(self):
        for kind in ('footnote','endnote'):
            original = example(kind)
            for refs in ((2,), (2,1), (1,1,2)):
                with self.subTest(kind=kind, refs=refs):
                    result = compare(original, example(kind,refs=refs))
                    self.assertEqual(result['status'], 'FAIL', result)
                    self.assertIn('note_references_changed', [i['code'] for i in result['issues']])

    def test_deleted_note_or_changed_note_link_is_not_a_pass(self):
        for kind in ('footnote','endnote'):
            for kwargs in ({'values':('Один',)}, {'values':('Один','замена')}, {'target':'https://example.org/b'}):
                with self.subTest(kind=kind, mutation=kwargs):
                    result = compare(example(kind), example(kind,**kwargs))
                    self.assertEqual(result['status'], 'FAIL', result)
                    self.assertIn('note_content_changed', [i['code'] for i in result['issues']])

    def test_valid_notes_survive_both_format_passes(self):
        for kind in ('footnote','endnote'):
            source = example(kind)
            a = format_docx(source,PROFILE)['bytes']
            b = format_docx(a,PROFILE)['bytes']
            for result in (compare(source,a),compare(source,b),compare(a,b)):
                with self.subTest(kind=kind):
                    self.assertEqual(result['status'], 'PASS', result)
