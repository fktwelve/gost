"""Conservative normalization of standalone floating pictures/charts and verifiable manual TOCs."""
import re
from .opc import Package,W,WP,C,M,children,first
from .objects import PIC
from .analyze import text, visible_text, find_cover, protected_front, paragraph_style, bibliography_heading
from .word import ensure,element,save,value,remove

def normalize(source):
    p=Package(source); doc=p.document; body=first(doc.documentElement,W,'body'); changes=[]
    for tag in ("lastRenderedPageBreak", "proofErr"):
        for marker in list(doc.getElementsByTagNameNS(W,tag)):marker.parentNode.removeChild(marker)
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
    # Find the manual contents as a structural region before classifying headings.
    # Blank separators and existing heading styles are common in malformed TOCs.
    from .toc import manual_toc_region
    from .fields import has_field, text_run
    region=manual_toc_region(body)
    if region and not has_field(doc,'TOC'):
        header, rows, end = region
        blocks=children(body); later=blocks[end:]; matched=[]
        norm=lambda s: 'список литературы' if bibliography_heading(s) else ' '.join(re.sub(r'^\s*\d+(?:\.\d+)*[.)]?\s+','',s).casefold().rstrip('. ').split())
        prefix=lambda s: re.match(r'^\s*(\d+(?:\.\d+)*)(?:[.)])?\s+',s)
        for row,label in rows:
            candidates=[x for x in later if x.localName=='p' and norm(visible_text(x))==norm(label)]
            if len(candidates)>1:
                source_num=prefix(label)
                same=[x for x in candidates if source_num and prefix(text(x)) and prefix(text(x))[1]==source_num[1]]
                if len(same)==1:candidates=same
                else:
                    explicit=[x for x in candidates if re.fullmatch(r'Heading[1-9]',paragraph_style(x),re.I)]
                    if len(explicit)==1:candidates=explicit
            if len(candidates)!=1:break
            matched.append(candidates[0])
        if len(matched)==len(rows) and len(set(matched))==len(rows) and [later.index(x) for x in matched]==sorted(later.index(x) for x in matched):
            for x,(_,label) in zip(matched,rows):
                m=prefix(label);ensure(ensure(x,'pPr'),'outlineLvl',{'val':m[1].count('.') if m else 0})
                prev=x.previousSibling
                while prev is not None and prev.nodeType!=prev.ELEMENT_NODE:prev=prev.previousSibling
                if prev is not None and prev.localName=='p' and not text(prev).strip() and not any(prev.getElementsByTagNameNS(W,k) for k in ('drawing','sectPr','fldChar','bookmarkStart','bookmarkEnd','object')):
                    if any(value(b,'type')=='page' for b in prev.getElementsByTagNameNS(W,'br')):body.removeChild(prev)
            for x,_ in rows:body.removeChild(x)
            body.removeChild(header);changes.append('manual_toc_matched_to_headings')
        else:
            # Missing targets (often a scan) cannot become clickable headings.
            # Keep source entries, never promote them to body headings.
            from .strict import simple, replace
            if simple(header):replace(header,'Содержание')
            for x,label in rows:
                if bibliography_heading(label):
                    # Retain the original page suffix/leader. Do not invent a
                    # target when other manual rows cannot be resolved.
                    raw=text(x); m_label=re.match(r'^\s*'+re.escape(label),raw)
                    if m_label and label!='Список литературы' and replace_range(x,0,m_label.end(),[text_run(x,'Список литературы')]):
                        changes.append('bibliography_heading_canonicalized')
                pp=ensure(x,'pPr');m=prefix(label);level=min(3,m[1].count('.')+1) if m else 1
                ensure(pp,'pStyle',{'val':'TOC'+str(level)})
                ensure(pp,'outlineLvl',{'val':9});ensure(pp,'numPr');ensure(first(pp,W,'numPr'),'numId',{'val':0})
            changes.append('manual_toc_unmatched_preserved')
    # A display equation sometimes has its explicit number in the next
    # paragraph. Move only an unambiguous, immediately adjacent label so the
    # existing reference planner sees it before it invents a fresh sequence.
    marker=re.compile(r'^\s*(?:форм\.|формула)\s*(?:№\s*)?(?:\((\d{1,5})\)|(\d{1,5}))\.?\s*$',re.I)
    paragraphs=children(body)
    label_layout={'pStyle','spacing','ind','jc','tabs','rPr'}
    for formula,label in zip(paragraphs,paragraphs[1:]):
        if formula in front or label in front or any((n.namespaceURI,n.localName)!=(W,'p') for n in (formula,label)):
            continue
        if not plain_paragraph(formula,formula=True) or text(formula).strip() or not plain_paragraph(label):
            continue
        if len(formula.getElementsByTagNameNS(M,'oMath'))!=1:
            continue
        if paragraph_style(label).casefold() not in ('','normal'):
            continue
        props=first(label,W,'pPr')
        if props is not None and any(x.namespaceURI!=W or x.localName not in label_layout for x in children(props)):
            continue
        match=marker.fullmatch(text(label))
        if not match:
            continue
        formula.appendChild(text_run(formula,'('+(match[1] or match[2])+')'))
        body.removeChild(label)
        changes.append('detached_equation_label_joined')
    from .strict import prepare
    changes.extend(prepare(p))
    # Cached automatic contents: only change an exact alias when its internal
    # hyperlink resolves to the actual bibliography heading. Keep page fields.
    from .strict import replace_heading_label
    anchors={value(b,'name'):b.parentNode for b in doc.getElementsByTagNameNS(W,'bookmarkStart')}
    for link in doc.getElementsByTagNameNS(W,'hyperlink'):
        anchor=value(link,'anchor'); target=anchors.get(anchor)
        if not anchor.startswith(('_Toc','fk_toc_')) or target is None or target.localName!='p':continue
        if not re.fullmatch(r'(?:FK_)*TOC[1-9]',paragraph_style(link.parentNode),re.I) and not has_field(link.parentNode,'PAGEREF'):continue
        if text(target).strip()!='Список литературы' or not bibliography_heading(visible_text(link)) or text(link).strip()=='Список литературы':continue
        if replace_heading_label(link,'Список литературы'):changes.append('bibliography_heading_canonicalized')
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
