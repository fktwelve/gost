"""Mutation and positive controls for table continuation labels."""
import unittest
from engine_py.fkgost.acceptance import compare
from scripts.stress_matrix import p, table
from tests.test_r4_hardening import make


def grid(rows):
    s=table(rows)
    return s.replace('<w:tr>','<w:tr><w:trPr><w:tblHeader/></w:trPr>',1)


class ContinuationLabelIntegrity(unittest.TestCase):
    def test_prefixed_prose_cannot_vanish(self):
        starting=p('Введение')+p('Рабочие параметры.')
        before=make(starting+p('Продолжение таблицы позволяет проверить 4217 измерений.'))
        after=make(starting)
        self.assertIn('source_tokens_missing_or_rewritten',[x['code'] for x in compare(before,after)['issues']])

    def test_only_same_number_allows_a_structural_continuation(self):
        before=make(p('Введение')+p('Таблица 7 – Итоги')+grid([['Параметр'],['1'],['2']]))
        for marker in ('Продолжение таблицы 8','Продолжение таблицы 7 содержит пояснение'):
            with self.subTest(marker=marker):
                after=make(p('Введение')+p('Таблица 7 – Итоги')+grid([['Параметр'],['1']])+p(marker)+grid([['Параметр'],['2']]))
                self.assertEqual(compare(before,after)['status'],'FAIL')
        valid=make(p('Введение')+p('Таблица 7 – Итоги')+grid([['Параметр'],['1']])+p('Продолжение таблицы 7')+grid([['Параметр'],['2']]))
        self.assertEqual(compare(before,valid)['status'],'PASS')

    def test_native_table_field_keeps_its_continuation_but_other_field_does_not(self):
        begin='<w:p><w:pPr><w:pStyle w:val="FKTableCaption"/></w:pPr><w:r><w:t xml:space="preserve">Таблица </w:t></w:r>'
        fld=lambda code:(''.join(f'<w:r><w:fldChar w:fldCharType="{k}"/></w:r>' if k!='command'
                       else f'<w:r><w:instrText>{code}</w:instrText></w:r>' for k in ('begin','command','separate'))+
                       '<w:r><w:t>7</w:t></w:r><w:r><w:fldChar w:fldCharType="end"/></w:r>')
        after=lambda code:make(begin+fld(code)+'<w:r><w:t xml:space="preserve"> – Итоги</w:t></w:r></w:p>'+
            grid([['Параметр'],['1']])+p('Продолжение таблицы 7')+grid([['Параметр'],['2']]))
        before=make(p('Таблица 7 – Итоги')+grid([['Параметр'],['1'],['2']]))
        self.assertEqual(compare(before,after(r'SEQ FKTable \* ARABIC'))['status'],'PASS')
        appendix_before=make(p('Таблица А.1 – Итоги')+grid([['Параметр'],['1'],['2']]))
        appendix=after(r'SEQ FKTableApp1040 \* ARABIC')
        from io import BytesIO
        from tests.synthetic import parts
        from tests.test_opc import replace
        path='word/document.xml'
        xml=parts(BytesIO(appendix))[path].replace(b'<w:t>7</w:t>','<w:t>А.1</w:t>'.encode()).replace('Продолжение таблицы 7'.encode(),'Продолжение таблицы А.1'.encode())
        self.assertEqual(compare(appendix_before,replace(appendix,{path:xml}))['status'],'PASS')
        self.assertEqual(compare(before,after(r'SEQ FKFigure \* ARABIC'))['status'],'FAIL')
