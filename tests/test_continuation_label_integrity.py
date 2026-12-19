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

    def test_headerless_proof_never_drops_rows_or_cell_boundaries(self):
        title = 'Таблица 1 – Измерения'
        style = '<w:pStyle w:val="FKTableCaption"/>'
        page = '<w:keepNext w:val="1"/><w:pageBreakBefore w:val="1"/>'
        raw = [[f'Замер {i}', f'{i},125'] for i in range(8)]
        gap = '<w:p/>'
        label = 'Продолжение таблицы 1'
        marker = p(label, style + page)
        source = make(p(title) + table(raw))
        a = p(title,style) + table(raw[:4])
        b = table(raw[4:])
        control = a + gap + marker + b
        check = compare(source,make(control))
        self.assertEqual(check['status'],'PASS',check)
        self.assertEqual(check['verified_headerless_continuations'],1)
        # Repeated values are actual rows and must not be deduplicated.
        dup = raw[:4] + [raw[3]] + raw[5:]
        self.assertEqual(compare(make(p(title)+table(dup)),
                         make(a+gap+marker+table(dup[4:])))['status'],'PASS')
        three = a + gap + marker + table(raw[4:6]) + gap + marker + table(raw[6:])
        self.assertEqual(compare(source,make(three))['verified_headerless_continuations'],2)
        for tag, changed in {
            'inserted cell': b.replace('</w:tr>','<w:tc><w:p/></w:tc></w:tr>',1),
            'deleted cell': b.replace('<w:tc>'+p('Замер 4')+'</w:tc>','',1),
            'swapped cells': table([raw[4][::-1]]+raw[5:]),
            'reordered rows': table([raw[5],raw[4]]+raw[6:]),
            'dropped row': table(raw[5:]),
            'extra duplicate': table([raw[4]]+raw[4:]),
            'changed decimal': b.replace('4,125','4,126'),
            'same number different spelling': b.replace('4,125','4.125'),
            'same number extra space': b.replace('4,125','4,125 '),
            'merge': b.replace('<w:tc>','<w:tc><w:tcPr><w:vMerge/></w:tcPr>',1),
            'grid change': b.replace('2000','2010',1),
            'new header': b.replace('<w:tr>','<w:tr><w:trPr><w:tblHeader/></w:trPr>',1),
            'hidden field': b.replace('<w:r>', '<w:fldSimple w:instr="PAGE"/><w:r>',1),
        }.items():
            with self.subTest(tag=tag):
                audit = compare(source,make(a+gap+marker+changed))
                self.assertIn('table_cells_or_order_changed',[x['code'] for x in audit['issues']])
                self.assertEqual(audit['status'],'FAIL')
        for tag, bad in {
            'wrong id': marker.replace(label,'Продолжение таблицы 2'),
            'author text': marker.replace(label,label+' не является подписью'),
            'no break': p(label,style),
            'hidden label': marker.replace('<w:r>', '<w:r><w:rPr><w:vanish/></w:rPr>'),
            'no style': p(label,page),
            'crosses section': marker.replace('</w:pPr>','<w:sectPr/></w:pPr>'),
            'extra separator': p('Сохранить этот абзац.')+marker,
            'extra bookmark': marker.replace('<w:r>','<w:bookmarkStart w:id="12" w:name="X"/><w:r>'),
        }.items():
            with self.subTest(tag=tag):
                self.assertEqual(compare(source,make(a+gap+bad+b))['status'],'FAIL')
        for tag, before, after in [
            ('two original tables', p(title)+table(raw[:4])+table(raw[4:]), a+gap+marker+table(raw[4:6])+gap+marker+table(raw[6:])),
            ('changed boundary', p(title)+table(raw[:3])+p('Таблица 2 – Данные')+table(raw[3:]),
             a+gap+marker+table(raw[4:6])+p('Таблица 2 – Данные')+table(raw[6:])),
            ('duplicated caption id', p(title)+table(raw)+p(title)+table(raw),
             control+p(title)+table(raw)),
            ('wrong original title', p('Таблица 3 – Измерения')+table(raw),control),
            ('extra table after proof', p(title)+table(raw),control+table(raw[6:])),
        ]:
            with self.subTest(tag=tag):
                self.assertEqual(compare(make(before),make(after))['status'],'FAIL')
        extra=p('Таблица 2 – Данные')+table(raw[:2])
        self.assertEqual(compare(make(p(title)+table(raw)+extra),make(control+extra))['status'],'PASS')

    def test_headerless_75_rows_through_site_engine_and_repeat(self):
        from io import BytesIO
        from docx import Document
        from engine_py.fkgost.web_export import format_site_docx
        from engine_py.fkgost.acceptance import repeat_signature
        from engine_py.fkgost.opc import Package, W
        from engine_py.fkgost.integrity import table_semantics
        from scripts.stress_matrix import PROFILE

        file = Document()
        file.add_paragraph('Таблица 1 – Измерения')
        tab = file.add_table(rows=75,cols=2)
        for i,row in enumerate(tab.rows):
            row.cells[0].text='Замер '+str(i)
            row.cells[1].text=str(i)+',125'
        buf=BytesIO();file.save(buf);source=buf.getvalue()
        first=format_site_docx(source,PROFILE)
        audit=first['independent_acceptance']
        self.assertEqual(audit['status'],'PASS',audit)
        self.assertEqual(audit['rendered_layout'],'UNVERIFIED')
        second=format_site_docx(first['bytes'],PROFILE)
        self.assertEqual(second['independent_acceptance']['status'],'PASS')
        direct=compare(source,second['bytes'])
        self.assertEqual(direct['status'],'PASS',direct)
        self.assertEqual(direct['verified_headerless_continuations'],audit['verified_headerless_continuations'])
        self.assertEqual(Package(first['bytes']).parts['word/document.xml'],
                         Package(second['bytes']).parts['word/document.xml'])
        self.assertEqual(repeat_signature(first['bytes']),repeat_signature(second['bytes']))
        for file in (first['bytes'],second['bytes']):
            result=Package(file)
            pieces=table_semantics(result.document)
            self.assertGreater(len(pieces),1)
            self.assertEqual(tuple(row for fragment in pieces for row in fragment),
                             table_semantics(Package(source).document)[0])
            self.assertEqual(len(result.document.getElementsByTagNameNS(W,'tblHeader')),0)
        self.assertEqual(audit['verified_headerless_continuations'],len(pieces)-1)

    def test_only_exact_generated_marker_is_not_a_reference(self):
        from engine_py.fkgost.acceptance import body
        from engine_py.fkgost.continuations import _continuation_marker,generated_continuation
        from engine_py.fkgost.opc import Package,children,first,W
        from engine_py.fkgost.references import map_references
        from engine_py.fkgost.word import ensure,element
        from scripts.stress_matrix import PROFILE

        caption=p("Таблица 1 – Измерения",'<w:pStyle w:val="FKTableCaption"/>')
        data=make(caption+table([["Параметр"],["1"]])+"<w:p/>"+p("Продолжение таблицы 1")+
                  table([["Параметр"],["2"]]))
        for case in ('exact','authored','prose','bookmark','extra run','language','section','wrong number','grid'):
            with self.subTest(case=case):
                pkg=Package(data);b=body(pkg)
                p0=children(b)[3]
                if case!='authored':
                    m=_continuation_marker(b,'FKTableCaption','2' if case=='wrong number' else '1',PROFILE)
                    b.replaceChild(m,p0)
                    if case=='prose':
                        first(first(m,W,'r'),W,'t').firstChild.data+=': комментарий автора'
                    if case=='bookmark':
                        m.appendChild(element(m,'bookmarkStart',{'name':'source','id':9}))
                        m.appendChild(element(m,'bookmarkEnd',{'id':9}))
                    if case=='extra run':m.appendChild(element(m,'r'))
                    if case=='language':ensure(first(first(m,W,'r'),W,'rPr'),'lang',{'val':'ru-RU'})
                    if case=='section':ensure(ensure(children(b)[2],'pPr'),'sectPr')
                    if case=='grid':ensure(first(children(b)[4],W,'tblGrid'),'gridCol',{'w':777})
                before=pkg.document.toxml()
                old=map_references(pkg)
                new=map_references(pkg,PROFILE)
                self.assertEqual(generated_continuation(children(b),3,PROFILE),case=='exact')
                if case=='exact':
                    self.assertEqual(len(old[1]),1)
                    self.assertEqual(new[1],[])
                else:
                    self.assertEqual(old,new)
                self.assertEqual(pkg.document.toxml(),before)
