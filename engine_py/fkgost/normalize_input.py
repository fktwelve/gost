"""Conservative normalization of standalone floating pictures/charts and verifiable manual TOCs."""
import re
from .opc import Package,W,WP,C,children,first
from .objects import PIC
from .analyze import text, find_cover, protected_front, paragraph_style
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
    # Split an explicit bold assignment label from its body text only when
    # the document also has a distinct solution heading.
    from .references import plain_paragraph, replace_range, trimmed_run
    from .analyze import directly_bold_heading
    blocks=children(body); solution=[n for n in blocks if n not in front and n.localName=='p' and text(n).strip().casefold().rstrip(':.')=='решение' and directly_bold_heading(n,text(n).strip().rstrip(':.!'),False)]
    if len(solution)==1:
        candidates=[]
        for n in blocks[:blocks.index(solution[0])]:
            if n in front or n.localName!='p' or not plain_paragraph(n):continue
            match=re.match(r'^(Задание[.:])\s+(?=\S)',text(n),re.I)
            if not match:continue
            runs=[r for r in children(n,W,'r') if text(r).strip()]
            if not runs or text(runs[0]).strip()!=match[1]:continue
            bold=first(first(runs[0],W,'rPr'),W,'b')
            if bold is None or value(bold) in ('0','false','off'):continue
            candidates.append((n,match,runs[0]))
        if len(candidates)==1:
            n,match,run=candidates[0];heading=element(body,'p');heading.appendChild(trimmed_run(run,match[1]));body.insertBefore(heading,n)
            if not replace_range(n,0,match.end(),[]):raise ValueError('Cannot split assignment label safely')
            changes.append('inline_assignment_heading_split')
    from .strict import prepare
    changes.extend(prepare(p))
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
            norm=lambda s: ' '.join(re.sub(r'^\s*\d+(?:\.\d+)*[.)]?\s+','',s).casefold().rstrip('. ').split())
            later=blocks[header+1+len(rows):]; matched=[]
            for row,label in rows:
                candidates=[x for x in later if x.localName=='p' and norm(text(x))==norm(label)]
                if len(candidates)>1:
                    prefix=lambda s: re.match(r'^\s*(\d+(?:\.\d+)*)(?:[.)])?\s+',s)
                    source_num=prefix(label)
                    same=[x for x in candidates if source_num and prefix(text(x)) and prefix(text(x))[1]==source_num[1]]
                    if len(same)==1:candidates=same
                    else:
                        explicit=[x for x in candidates if re.fullmatch(r'Heading[1-9]',paragraph_style(x),re.I)]
                        if len(explicit)==1:candidates=explicit
                if len(candidates)!=1:break
                matched.append(candidates[0])
            if len(matched)==len(rows) and len(set(matched))==len(rows) and [later.index(x) for x in matched]==sorted(later.index(x) for x in matched):
                for x in matched:
                    m=re.match(r'^\s*(\d+(?:\.\d+)*)(?:[.)])?\s+',text(x)); ensure(ensure(x,'pPr'),'outlineLvl',{'val':m[1].count('.') if m else 0})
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
