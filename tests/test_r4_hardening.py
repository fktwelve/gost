import unittest
from scripts.stress_matrix import fixture, p, PROFILE, MIME, package, W, M
from engine_py.fkgost.autonomous import format_docx
from engine_py.fkgost.acceptance import compare, contents_inventory, repeat_signature
from engine_py.fkgost.opc import Package

def make(body):
    xml=f'<w:document xmlns:w="{W}" xmlns:m="{M}"><w:body>{body}<w:sectPr/></w:body></w:document>'
    return package({'word/document.xml':(xml,MIME)},{'_rels/.rels':[('officeDocument','word/document.xml')]})

class R4Hardening(unittest.TestCase):
    def test_duplicates_detected_independently(self):
        a=make(p('Содержение')+p('1. Первый раздел .... 4')+p('')+p('2. Второй раздел .... 9')+p('Текст'))
        b=make(p('Содержание')+p('1. Первый раздел .... 4')+p('2. Второй раздел .... 9')+p('Содержание')+p('Текст'))
        self.assertIn('duplicate_contents',[x['code'] for x in compare(a,b)['issues']])
    def test_manual_tabs_and_blanks(self):
        a=make(p('Содержание')+p('1. Первый раздел\t4')+p('')+p('2. Второй раздел\t9')+p('Текст'))
        self.assertEqual(contents_inventory(Package(a))[:2],([0],[0]))
    def test_unmatched_manual_contents_preserved(self):
        a=fixture(6)[0];b=format_docx(a,PROFILE);c=format_docx(b['bytes'],PROFILE)
        self.assertEqual(contents_inventory(Package(b['bytes']))[:3],([0],[0],[]))
        self.assertEqual(repeat_signature(b['bytes']),repeat_signature(c['bytes']))
        self.assertIn('manual_contents_unverified',[x['code'] for x in b['independent_acceptance']['issues']])
    def test_resolved_manual_contents(self):
        a=fixture(2)[0];b=format_docx(a,PROFILE)
        self.assertEqual(b['independent_acceptance']['status'],'PASS',b['independent_acceptance'])
    def test_no_misleading_success_for_token_loss(self):
        a=make(p('Измерено 123,456 МПа'));b=make(p('Измерено 123,457 МПа'))
        self.assertNotEqual(compare(a,b)['status'],'PASS')
    def test_caption_proofing_and_scientific_indices(self):
        from scripts.stress_matrix import table
        from engine_py.fkgost.opc import W,children,first
        from engine_py.fkgost.analyze import text
        from engine_py.fkgost.word import value
        cap='<w:p><w:r><w:t>Таблица 1. Данные (p</w:t></w:r><w:proofErr w:type="spellStart"/><w:r><w:rPr><w:vertAlign w:val="subscript"/></w:rPr><w:t>кр</w:t></w:r><w:proofErr w:type="spellEnd"/><w:r><w:t>)</w:t></w:r></w:p>'
        src=make(p('Введение')+p('Текст.')+cap+table([['a','b'],['1','2']]))
        a=format_docx(src,PROFILE);b=format_docx(a['bytes'],PROFILE)
        for raw in [a['bytes'],b['bytes']]:
            doc=Package(raw).document
            c=next(n for n in doc.getElementsByTagNameNS(W,'p') if text(n).startswith('Таблица 1 –'))
            sub=[text(r) for r in c.getElementsByTagNameNS(W,'r') if value(first(first(r,W,'rPr'),W,'vertAlign'))=='subscript']
            self.assertEqual(sub,['кр'])
        self.assertEqual(repeat_signature(a['bytes']),repeat_signature(b['bytes']))
