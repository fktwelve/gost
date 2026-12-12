"""Conservative normalization of standalone floating pictures/charts and verifiable manual TOCs."""
import re
from .opc import Package,W,WP,C,children,first
from .objects import PIC
from .analyze import text, find_cover, protected_front
from .word import ensure,element,save,value,remove

def normalize(source):
    p=Package(source); doc=p.document; body=first(doc.documentElement,W,'body'); changes=[]
    for marker in list(doc.getElementsByTagNameNS(W,"lastRenderedPageBreak")):marker.parentNode.removeChild(marker)
    # Floating charts and photographs in body paragraphs are flow content only if
    # they contain a single supported object, with no shape/textbox or group.
    cover=find_cover(body); front=protected_front(body)
    if cover: front.update(children(body)[:cover[0]+1])
    for para in list(children(body,W,'p')):
        if para in front: continue
        ds=para.getElementsByTagNameNS(W,'drawing')
        if len(ds)!=1: continue
        d=ds[0]; a=first(d,WP,'anchor')
        if a is None or (len(a.getElementsByTagNameNS(C,'chart'))+len(a.getElementsByTagNameNS(PIC,'pic'))!=1):continue
        run=d.parentNode
        if run.parentNode is not para or any(x.localName not in {'rPr','drawing'} for x in children(run)):continue
        required=('extent','docPr','graphic'); names={x.localName for x in children(a)}
        if not set(required)<=names:continue
        inline=doc.createElementNS(WP,'wp:inline')
        for k in ('distT','distB','distL','distR'):inline.setAttribute(k,'0')
        for x in list(children(a)):
            if x.localName in {'extent','effectExtent','docPr','cNvGraphicFramePr','graphic'}:inline.appendChild(x)
        d.replaceChild(inline,a)
        if text(para).strip():
            target=element(body,'p');body.insertBefore(target,para.nextSibling);target.appendChild(run)
        else:
            target=para
            # A floating object's old explicit page break now becomes redundant;
            # the inline object will naturally occupy the next page if too tall.
            for b in list(target.getElementsByTagNameNS(W,'br')):
                if value(b,'type')=='page':b.parentNode.removeChild(b)
        changes.append('floating_object_to_inline')
    blocks=children(body); header=next((i for i,x in enumerate(blocks) if x.localName=='p' and text(x).strip().casefold()=='содержание'),None)
    if header is not None:
        rows=[]
        for x in blocks[header+1:]:
            if x.localName!='p':break
            t=text(x).strip(); m=re.fullmatch(r'(.+?)[.\u2026\s]{3,}(\d+)',t)
            if not m:break
            if x.getElementsByTagNameNS(W,'drawing') or x.getElementsByTagNameNS(W,'hyperlink') or x.getElementsByTagNameNS(W,'fldChar'):break
            rows.append((x,m.group(1).strip()))
        if len(rows)>=2:
            norm=lambda s: ' '.join(re.sub(r'^\s*\d+(?:\.\d+)*\.?\s+','',s).casefold().split())
            later=blocks[header+1+len(rows):]; matched=[]
            for row,label in rows:
                candidates=[x for x in later if x.localName=='p' and norm(text(x))==norm(label)]
                if len(candidates)!=1:break
                matched.append(candidates[0])
            if len(matched)==len(rows) and len(set(matched))==len(rows) and [later.index(x) for x in matched]==sorted(later.index(x) for x in matched):
                for x in matched:
                    ensure(ensure(x,'pPr'),'outlineLvl',{'val':0})
                    # avoid duplicate hard page breaks before a heading
                    prev=x.previousSibling
                    while prev is not None and prev.nodeType!=prev.ELEMENT_NODE:prev=prev.previousSibling
                    if prev is not None and prev.localName=='p' and not text(prev).strip() and not any(prev.getElementsByTagNameNS(W,k) for k in ('drawing','sectPr','fldChar','bookmarkStart','bookmarkEnd','object')):
                        if any(value(b,'type')=='page' for b in prev.getElementsByTagNameNS(W,'br')):body.removeChild(prev)
                for x,_ in rows:body.removeChild(x)
                body.removeChild(blocks[header]);changes.append('manual_toc_matched_to_headings')
    # A caption after a table is not a caption for a later table.
    for table in list(children(body,W,'tbl')):
        if table in front: continue
        nxt=table.nextSibling
        while nxt is not None and nxt.nodeType != nxt.ELEMENT_NODE: nxt=nxt.nextSibling
        prev=table.previousSibling
        while prev is not None and (prev.nodeType != prev.ELEMENT_NODE or (prev.localName=='p' and not text(prev).strip() and not prev.getElementsByTagNameNS(W,'drawing'))): prev=prev.previousSibling
        if nxt is not None and nxt.localName=='p' and re.match(r'^Таблица\s+\d+\s*[–-]',text(nxt).strip(),re.I) and not (prev is not None and re.match(r'^\s*(?:Таблица|Продолжение таблицы)\s+',text(prev),re.I)):
            after=nxt.nextSibling
            while after is not None and (after.nodeType!=after.ELEMENT_NODE or (after.localName=='p' and not text(after).strip() and not after.getElementsByTagNameNS(W,'drawing'))):after=after.nextSibling
            if after is None or after.localName!='tbl':
                body.insertBefore(nxt,table);changes.append('caption_moved_above_table')
    save(p,p.main,doc);return p.write(),changes
