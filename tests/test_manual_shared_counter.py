"""Unresolved manual entries may share a live counter with actual body headings."""
import unittest
from engine_py.fkgost.acceptance import contents_inventory, repeat_signature
from engine_py.fkgost.autonomous import format_docx
from engine_py.fkgost.analyze import visible_text
from engine_py.fkgost.opc import Package,children,first,W
from engine_py.fkgost.word import value
from scripts.stress_matrix import PROFILE,MIME,p
from tests.synthetic import package


def numbered(label,level,num='17',style=None):
    kind=style or 'Heading'+str(level+1)
    return p(label,f'<w:pStyle w:val="{kind}"/><w:numPr><w:ilvl w:val="{level}"/>'
                  f'<w:numId w:val="{num}"/></w:numPr><w:outlineLvl w:val="{level}"/>')


def sample(change=''):
    intro='Источник .... 51' if change!='literal' else '1.1. Источник .... 51'
    body=p('Содержание')+p('1. Часть .... 42')
    body+=numbered(intro,1)+numbered('Методика .... 52',1)
    body+=p('4. Выводы .... 53')+p('Текст между списком и основной частью.')
    if change!='no_following':
        body+=numbered('Проверка',1,'18' if change=='different' else '17')
        body+=p('Значение 171,21 сохраняется.')
    body+=numbered('Выводы',0)
    if change=='ambiguous':body+=numbered('Выводы',0)
    doc=f'<w:document xmlns:w="{W}"><w:body>{body}<w:sectPr/></w:body></w:document>'
    name='Пользовательская схема' if change=='custom' else 'fkgost Headings'
    levels=''
    for i in range(9):
        fmt='bullet' if change=='bullet' and i==1 else 'decimal'
        label='.'.join('%'+str(j+1) for j in range(i+1))+'.'
        if change=='startover' and i==1:label='%2.'
        levels+=f'<w:lvl w:ilvl="{i}"><w:start w:val="1"/><w:numFmt w:val="{fmt}"/>' \
                f'<w:pStyle w:val="Heading{i+1}"/><w:suff w:val="space"/><w:lvlText w:val="{label}"/><w:lvlJc w:val="center"/></w:lvl>'
    override='<w:lvlOverride w:ilvl="1"><w:startOverride w:val="8"/></w:lvlOverride>' if change=='override' else ''
    second='<w:num w:numId="18"><w:abstractNumId w:val="4"/></w:num>' if change in ('different','several') else ''
    numbering=f'<w:numbering xmlns:w="{W}"><w:abstractNum w:abstractNumId="4"><w:multiLevelType w:val="multilevel"/>' \
              f'<w:name w:val="{name}"/>{levels}</w:abstractNum><w:num w:numId="17">' \
              f'<w:abstractNumId w:val="4"/>{override}</w:num>{second}</w:numbering>'
    numtype='application/vnd.openxmlformats-officedocument.wordprocessingml.numbering+xml'
    return package({'word/document.xml':(doc,MIME),'word/numbering.xml':(numbering,numtype)},
                   {'_rels/.rels':[('officeDocument','word/document.xml')],
                    'word/_rels/document.xml.rels':[('numbering','numbering.xml')]})


def ids(data):
    package=Package(data)
    blocks=children(first(package.document.documentElement,W,'body'),W,'p')
    pairs=[]
    for node in blocks:
        num=first(first(node,W,'pPr'),W,'numPr')
        pairs.append((visible_text(node).strip(),value(first(num,W,'numId')),value(first(num,W,'ilvl'))))
    return pairs


class SharedCounter(unittest.TestCase):
    def test_existing_counter_survives_without_literal_labels(self):
        src=sample()
        expected=[r for r in ids(src) if r[1]=='17']
        self.assertEqual(len(expected),4)
        signatures=[]
        for _ in range(2):
            r=format_docx(src,PROFILE)
            src=r['bytes']
            signatures.append(repeat_signature(src))
            self.assertEqual([x for x in ids(src) if x[1]=='17'],expected)
            self.assertEqual(r['independent_acceptance']['status'],'REVIEW')
            self.assertIn('manual_contents_unverified',[x['code'] for x in r['independent_acceptance']['issues']])
            pkg=Package(src)
            self.assertEqual(contents_inventory(pkg)[:3],([0],[0],[]))
            self.assertFalse(pkg.document.getElementsByTagNameNS(W,'hyperlink'))
            self.assertFalse(pkg.document.getElementsByTagNameNS(W,'instrText'))
            self.assertTrue(any(x[0]=='4. Выводы .... 53' for x in ids(src)))
        self.assertEqual(*signatures)

    def test_ambiguous_targets_get_no_links(self):
        r=format_docx(sample('ambiguous'),PROFILE)
        pkg=Package(r['bytes'])
        self.assertFalse(pkg.document.getElementsByTagNameNS(W,'hyperlink'))
        self.assertIn('manual_contents_unverified',[x['code'] for x in r['independent_acceptance']['issues']])

    def test_do_not_extend_to_unsupported_lists(self):
        for kind in ('literal','different','no_following','custom','override','several','bullet','startover'):
            with self.subTest(kind=kind):
                r=format_docx(sample(kind),PROFILE)
                records=[row for row in ids(r['bytes']) if row[0].endswith(('51','52'))]
                self.assertEqual(len(records),2)
                self.assertEqual([row[1] for row in records],['0','0'])
                self.assertEqual(r['independent_acceptance']['status'],'REVIEW')
