"""Conservative, pure-Python table fragmentation. Never clone unique objects."""
import re
from .opc import W,M,children,first,PackageError
from .word import ensure,element,save,value
from .analyze import text,protected_front,paragraph_style
from .integrity import fingerprint,table_semantics
from .fields import text_run
from .page_model import Model,protected_table


def add_continuations(pkg,profile):
    model=Model(pkg,profile);body=model.body;front=protected_front(body);changes=[]
    original_tables=list(pkg.document.getElementsByTagNameNS(W,'tbl')); replacements={}
    for table in children(body,W,'tbl'):
        if table in front or protected_table(table) or table.getElementsByTagNameNS(W,'tbl'):continue
        if value(first(first(table,W,'tblPr'),W,'tblCaption'))=='Формула fkgost':continue
        cap=table.previousSibling
        while cap is not None and cap.nodeType!=cap.ELEMENT_NODE:cap=cap.previousSibling
        if cap is None or cap.localName!='p':continue
        match=re.match(r'^\s*(?:Таблица|Продолжение таблицы)\s+((?:[А-ЯЁA-Z]\.)?\d+)\b',text(cap),re.I)
        if not match:continue
        g=model.geometries[table];block=model.table(table,g.width); ch=model.para(cap,g.width).height
        if block.height+ch<=g.height*.98:continue
        rows=children(table,W,'tr');headers=rows[:block.header_count];rh=block.row_heights
        if headers and (any(r.getElementsByTagNameNS(W,t) for r in headers for t in ('bookmarkStart','bookmarkEnd','fldChar','fldSimple','drawing','object','hyperlink','commentRangeStart','commentRangeEnd','commentReference','footnoteReference','endnoteReference','vMerge','ins','del','sdt')) or any(r.getElementsByTagNameNS(M,'oMath') for r in headers)):continue
        limit=int(g.height*.95)-max(ch,420)-180; header_height=sum(rh[:len(headers)])
        start=0;chunks=[]
        while start<len(rows):
            budget=limit-(header_height if start else 0)
            candidates=[end for end in block.safe_boundaries if end>start and end>=len(headers)+2 and sum(rh[start:end])<=budget]
            if not candidates:chunks=[];break
            end=max(candidates)
            if len(rows)-end==1:
                better=[e for e in candidates if e<=len(rows)-2 and e-start>=2]
                if better:end=max(better)
            if end<len(rows) and end-start<2:chunks=[];break
            chunks.append((start,end));start=end
        if len(chunks)<2:continue
        original=[fingerprint(r) for r in rows];anchor=table.nextSibling;fragments=[];copies=set()
        for start,end in chunks:
            if start==0:frag=table
            else:
                p=element(body,'p');pp=ensure(p,'pPr');ensure(pp,'pStyle',{'val':paragraph_style(cap) or 'FKTableCaption'})
                for name,attrs in [('pageBreakBefore',{'val':1}),('keepNext',{'val':1}),('jc',{'val':'left'}),('ind',{'left':0,'right':0,'firstLine':0}),('spacing',{'before':0,'after':0,'line':240,'lineRule':'auto'})]:ensure(pp,name,attrs)
                r=text_run(p,'Продолжение таблицы '+match[1]);rp=ensure(r,'rPr')
                for tag,val in [('b',1),('i',0),('sz',28),('szCs',28)]:ensure(rp,tag,{'val':val})
                p.appendChild(r);body.insertBefore(p,anchor);frag=table.cloneNode(False)
                for name in ('tblPr','tblGrid'):
                    prop=first(table,W,name)
                    if prop is not None:frag.appendChild(prop.cloneNode(True))
                for hr in headers:
                    clone=hr.cloneNode(True)
                    for n in [clone,*clone.getElementsByTagName('*')]:
                        for a in list(n.attributes.values()):
                            if a.localName in ('paraId','textId'):n.removeAttributeNode(a)
                    frag.appendChild(clone);copies.add(clone)
                for row in rows[start:end]:frag.appendChild(row)
                body.insertBefore(frag,anchor)
            fragments.append(frag)
        if [fingerprint(r) for f in fragments for r in children(f,W,'tr') if r not in copies]!=original:raise PackageError('Потеря или изменение строк при переносе таблицы.')
        for f in fragments:
            rr=children(f,W,'tr')
            for i,row in enumerate(rr):
                ensure(ensure(row,'trPr'),'cantSplit',{'val':1})
                for cell in children(row,W,'tc'):
                    for p in children(cell,W,'p'):ensure(ensure(p,'pPr'),'keepNext',{'val':int(i<len(rr)-1)})
        replacements[table]=fragments;changes.append({'table':match[1],'rows':len(rows),'fragments':len(fragments),'repeated_header_rows':len(headers)*(len(fragments)-1)})
    if list(pkg.document.getElementsByTagNameNS(W,'tbl'))!=[f for t in original_tables for f in replacements.get(t,[t])]:raise PackageError('Нарушена последовательность таблиц.')
    save(pkg,pkg.main,pkg.document)
    return changes,table_semantics(pkg.document)
