"""Unproved automatic titles must remain actionable, never a false PASS."""
import unittest
from scripts.process import process
from engine_py.fkgost.acceptance import compare,repeat_signature,tables
from engine_py.fkgost.analyze import text
from engine_py.fkgost.opc import Package
from engine_py.fkgost.web_export import format_site_docx
from tests.test_comparison_table_caption import make,p,table,captions,sample,PROFILE


class WebPlaceholder(unittest.TestCase):
    def test_numeric_and_text_only_tables_are_not_mislabeled(self):
        for cell in ('004217','Алмаз'):
            source=make(p('Описание опыта.')+table([['Материал'],[cell]]))
            one,warnings=process(source,blank_title=True)
            two,again=process(one,blank_title=True)
            self.assertEqual(repeat_signature(one),repeat_signature(two))
            for doc,w in ((one,warnings),(two,again)):
                self.assertEqual([text(n) for n in captions(doc)],['Таблица 1 – [Название таблицы]'])
                self.assertEqual(tables(Package(source)),tables(Package(doc)))
                self.assertIn('Контроль: table_title_unconfirmed:1',w)
                self.assertNotIn('table_caption_generated_review_title',w)
                self.assertEqual(compare(source,doc)['status'],'REVIEW')
            self.assertEqual(compare(one,two)['status'],'REVIEW')
            self.assertIn('output_tokens_added_or_rewritten',[x['code'] for x in compare(source,one)['issues']])

    def test_number_only_caption_is_not_a_title_but_keeps_its_label(self):
        source=make(p('Ввод.')+p('Таблица 1')+table([['Материал'],['Сталь']]))
        one,w=process(source,blank_title=True)
        two,again=process(one,blank_title=True)
        self.assertEqual(repeat_signature(one),repeat_signature(two))
        for doc, warnings in ((one,w),(two,again)):
            self.assertEqual([text(n) for n in captions(doc)],['Таблица 1'])
            self.assertEqual(tables(Package(source)),tables(Package(doc)))
            self.assertIn('Контроль: table_title_unconfirmed:1',warnings)
            self.assertEqual(compare(source,doc)['status'],'REVIEW')

    def test_confirmed_title_remains_pass(self):
        source=make(sample())
        one,w=process(source,blank_title=True)
        self.assertEqual([text(n) for n in captions(one)],['Таблица 1 – Отличия прочности от удлинения:'])
        self.assertEqual(compare(source,one)['status'],'PASS')
        self.assertFalse(any('table_title_unconfirmed' in x for x in w))

    def test_numbered_rows_and_disabling_tables(self):
        source=make(p('Ввод.')+table([['А'],['1']])+p('Следующий опыт.')+table([['Проба'],['2']]))
        one,w=process(source,blank_title=True)
        self.assertEqual([text(n) for n in captions(one)],['Таблица 1 – [Название таблицы]','Таблица 2 – [Название таблицы]'])
        self.assertIn('Контроль: table_title_unconfirmed:1,2',w)
        result=format_site_docx(source,PROFILE,{'tables':False})
        self.assertFalse(captions(result['bytes']))

    def test_no_user_override_or_legacy_change(self):
        source=make(p('Пояснение.')+table([['Код'],['3']]))
        a=format_site_docx(source,PROFILE,{'title':{'topic':'НЕ ПОДСТАВЛЯТЬ'},'table_title_placeholders':False})
        self.assertEqual([text(n) for n in captions(a['bytes'])],['Таблица 1 – [Название таблицы]'])
        b,_=process(source,blank_title=False)
        self.assertEqual([text(n) for n in captions(b)],['Таблица 1 – Расчётные данные'])
