import unittest
from tests.test_r4_hardening import make,p,PROFILE
from engine_py.fkgost.autonomous import format_docx
from engine_py.fkgost.acceptance import contents_inventory,repeat_signature,compare
from engine_py.fkgost.analyze import visible_text,paragraph_style
from engine_py.fkgost.opc import Package,W,children,first
from engine_py.fkgost.word import value

class HeadingAliases(unittest.TestCase):
    def test_aliases_and_numbering(self):
        for toc,biblio in [('ОГЛАВЛЕНИЕ','1. Список источников'),('Оглавление стр.','Список использованной литературы'),('Содержание','Список использованных источников')]:
            with self.subTest(toc=toc,biblio=biblio):
                original=make(p(toc)+p('Введение .... 3')+p('Список источников .... 4')+p('Введение')+p('В тексте упоминается список источников и оглавление.')+p(biblio)+p('1. Учебная книга. 2025.'))
                a=format_docx(original,PROFILE); b=format_docx(a['bytes'],PROFILE)
                pkg=Package(a['bytes']); nodes=children(first(pkg.document.documentElement,W,'body'),W,'p'); texts=[visible_text(n).strip() for n in nodes]
                self.assertEqual(texts.count('Содержание'),1)
                self.assertEqual(texts.count('Список литературы'),1)
                self.assertIn('В тексте упоминается список источников и оглавление.',texts)
                self.assertEqual(len(contents_inventory(pkg)[2]),1)
                heading=nodes[texts.index('Список литературы')]; self.assertEqual(value(first(first(first(heading,W,'pPr'),W,'numPr'),W,'numId')),'0')
                self.assertEqual(a['independent_acceptance']['status'],'PASS',a['independent_acceptance'])
                self.assertEqual(repeat_signature(a['bytes']),repeat_signature(b['bytes']))
    def test_audit_does_not_ignore_body_changes(self):
        self.assertNotEqual(compare(make(p('В тексте список источников.')),make(p('В тексте список литературы.')))['status'],'PASS')
    def test_existing_bookmarked_bibliography_and_cached_label(self):
        from engine_py.fkgost.analyze import text
        from engine_py.fkgost.word import save
        from engine_py.fkgost.fields import has_field
        from engine_py.fkgost.references import replace_range
        a=format_docx(make(p('Введение')+p('Текст.')+p('Список литературы')+p('1. Учебная книга.')),PROFILE)
        pkg=Package(a['bytes']); bookmarks=[]
        for n in pkg.document.getElementsByTagNameNS(W,'p'):
            if text(n)=='Список литературы' and n.getElementsByTagNameNS(W,'bookmarkStart'):
                bookmarks=[value(x,'name') for x in n.getElementsByTagNameNS(W,'bookmarkStart')]
                for t in n.getElementsByTagNameNS(W,'t'):
                    if t.firstChild.data=='Список литературы': t.firstChild.data='Список источников'
        self.assertTrue(bookmarks)
        for link in pkg.document.getElementsByTagNameNS(W,'hyperlink'):
            if value(link,'anchor') in bookmarks:
                for t in link.getElementsByTagNameNS(W,'t'):
                    if t.firstChild.data=='Список литературы':t.firstChild.data='Список источников'
        save(pkg,pkg.main,pkg.document)
        b=format_docx(pkg.write(),PROFILE);result=Package(b['bytes'])
        self.assertNotIn('Список источников',text(result.document))
        self.assertTrue(all(any(value(x,'name')==name for x in result.document.getElementsByTagNameNS(W,'bookmarkStart')) for name in bookmarks))
        self.assertEqual(len(contents_inventory(result)[2]),1)
    def test_unmatched_manual_contents_alias_keeps_page(self):
        a=make(p('Оглавление')+p('Нераспознанная глава .... 3')+p('5. Список источников .... 17')+p('Текст.')+p('Список источников')+p('1. Учебная книга.'))
        r=format_docx(a,PROFILE);pkg=Package(r['bytes']);body=first(pkg.document.documentElement,W,'body');lines=[visible_text(n).strip() for n in children(body,W,'p')]
        self.assertIn('Содержание',lines);self.assertIn('Список литературы',lines)
        self.assertIn('Список литературы .... 17',lines)
        self.assertIn('manual_contents_unverified',[x['code'] for x in r['independent_acceptance']['issues']])
        self.assertEqual(len(contents_inventory(pkg)[2]),0)
