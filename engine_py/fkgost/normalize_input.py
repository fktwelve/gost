"""Conservative normalization of standalone floating pictures/charts and verifiable manual TOCs."""
import re
from .opc import Package,W,WP,C,M,children,first
from .objects import PIC
from .analyze import text, visible_text, find_cover, protected_front, paragraph_style, bibliography_heading
from .word import XMLNS,ensure,element,save,value,remove

def _shared_manual_counter(package, rows, later):
    """Preserve an existing fkgost sequence, never create a number from TOC text.

    Some unresolved manual entries participate in the same live counter as
    body headings. Zeroing numId on those rows would renumber the body.
    """
    from .word import rel_part

    def direct(node):
        num = first(first(node, W, 'pPr'), W, 'numPr')
        return value(first(num, W, 'numId')), value(first(num, W, 'ilvl'))

    live = {n for n, label in rows if direct(n)[0] not in ('', '0')}
    keys = {direct(n) for n in live}
    if len(keys) != 1:
        return set()
    ident, level = keys.pop()
    if not re.fullmatch(r'[1-9]\d*', ident) or not re.fullmatch(r'[0-8]', level):
        return set()
    style = 'Heading' + str(int(level)+1)
    for n,label in rows:
        if n in live and (paragraph_style(n) not in (style,'TOC1','TOC2','TOC3')
                          or re.match(r'\s*\d', label)):
            return set()
    # Only the very next participant in this series can confirm continuation.
    nxt = next((n for n in later if n.localName == 'p' and direct(n)[0] == ident), None)
    if (nxt is None or direct(nxt)[1] != level or paragraph_style(nxt) != style
            or not re.match(r'\s*[^\s\d]', visible_text(nxt))):
        return set()
    for node in live | {nxt}:
        num = first(first(node, W, 'pPr'), W, 'numPr')
        if len(children(num)) != 2 or any(node.getElementsByTagNameNS(W,k) for k in
                ('ins','del','moveFrom','moveTo','fldChar','fldSimple','drawing','sdt','hyperlink')):
            return set()

    path = rel_part(package, 'numbering')
    if not path:
        return set()
    root = package.dom(path).documentElement
    defs = children(root, W, 'abstractNum')
    ours = [d for d in defs if value(first(d, W, 'name')) == 'fkgost Headings']
    if len(ours) != 1:
        return set()
    group = ours[0]
    abstract = value(group, 'abstractNumId')
    nums = children(root, W, 'num')
    refs = [n for n in nums if value(first(n, W, 'abstractNumId')) == abstract]
    if (not abstract.isdecimal() or sum(value(d,'abstractNumId') == abstract for d in defs) != 1
            or len(refs) != 1 or value(refs[0], 'numId') != ident or len(children(refs[0])) != 1
            or sum(value(n,'numId') == ident for n in nums) != 1):
        return set()
    # Match the existing multilevel template emitted by styles.numbering.
    # Reject restarts, overrides, and styles that only happen to share the name.
    levels = children(group, W, 'lvl')
    if (value(first(group, W, 'multiLevelType')) != 'multilevel'
            or len(levels) != 9 or len(children(group)) != 11):
        return set()
    for i,definition in enumerate(levels):
        expected = '.'.join('%' + str(k) for k in range(1, i+2)) + '.'
        standard = {'start':'1', 'numFmt':'decimal', 'lvlText':expected,
                    'pStyle':'Heading'+str(i+1), 'suff':'space', 'lvlJc':'center'}
        if (value(definition,'ilvl') != str(i) or len(children(definition)) != len(standard)
                or any(value(first(definition, W, k)) != v for k,v in standard.items())):
            return set()
    return live



def _copy_local_namespaces(old, new):
    # Local declarations (e.g. xmlns:a and xmlns:pic on wp:anchor) apply to
    # the drawing descendants being moved. minidom does not fix them on save.
    for attr in old.attributes.values():
        if attr.namespaceURI == XMLNS:
            new.setAttributeNS(XMLNS, attr.name, attr.value)


def normalize(source, *, toc_depth=3):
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
        inline=doc.createElementNS(WP,(a.prefix + ':' if a.prefix else '') + 'inline')
        _copy_local_namespaces(a, inline)
        for k in ('distT','distB','distL','distR'):inline.setAttribute(k,'0')
        for x in list(children(a)):
            if x.localName in {'extent','effectExtent','docPr','cNvGraphicFramePr','graphic'}:inline.appendChild(x)
        d.replaceChild(inline,a)
        if text(para).strip():
            target=doc.createElementNS(W, para.tagName)
            _copy_local_namespaces(para, target)
            body.insertBefore(target,para.nextSibling);target.appendChild(run)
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
    from .toc import manual_toc_region, revive_linked_static_toc, repair_managed_duplicate_heading_number
    if toc_depth in (2,3) and revive_linked_static_toc(p,body,toc_depth):
        changes.append("manual_toc_matched_to_headings")
    from .fields import has_field, text_run
    if toc_depth in (2,3) and repair_managed_duplicate_heading_number(p,body):
        changes.append("managed_toc_numbering_repaired")
    pending_bibliography=None
    region=manual_toc_region(body)
    if region and not has_field(doc,'TOC'):
        header, rows, end = region
        blocks=children(body); later=blocks[end:]; matched=[]
        norm=lambda s: 'список литературы' if bibliography_heading(s) else ' '.join(re.sub(r'^\s*\d+(?:\.\d+)*[.)]?\s+','',s).casefold().rstrip('. ').split())
        prefix=lambda s: re.match(r'^\s*(\d+(?:\.\d+)*)(?:[.)])?\s+',s)
        for row,label in rows:
            source_num=prefix(label)
            # A unique title is not proof of a match if both source labels
            # carry contradictory explicit chapter numbers, or a numbered
            # entry has no literal target number to verify (including a live
            # Word counter after formatting). Bibliography
            # aliases are the sole authorized removal of a chapter prefix.
            def compatible(x):
                target=visible_text(x); target_num=prefix(target)
                if bibliography_heading(label) and bibliography_heading(target):return True
                return not source_num or bool(target_num and source_num[1]==target_num[1])
            candidates=[x for x in later if x.localName=='p' and norm(visible_text(x))==norm(label) and compatible(x)]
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
            shared = _shared_manual_counter(p, rows, later)
            # A row may be the only readable occurrence of its numbered
            # title (e.g. scanned pages, or heading joined to an entry).
            # Wait for strict.prepare to normalize an actual standalone target.
            aliases=[(x,label) for x,label in rows if bibliography_heading(label)]
            if len(aliases)==1:
                pending_bibliography=aliases[0]
            for x,label in rows:
                pp=ensure(x,'pPr');m=prefix(label);level=min(3,m[1].count('.')+1) if m else 1
                ensure(pp,'pStyle',{'val':'TOC'+str(level)})
                ensure(pp,'outlineLvl',{'val':9})
                if x not in shared:
                    ensure(ensure(pp,'numPr'),'numId',{'val':0})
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
    if pending_bibliography is not None:
        row,label=pending_bibliography
        targets=[x for x in later if x.parentNode is body and x.localName=='p'
                 and bibliography_heading(visible_text(x))]
        if len(targets)==1 and visible_text(targets[0]).strip()=='Список литературы':
            # Leave leaders and the original page suffix intact.
            m_label=re.match(r'^\s*'+re.escape(label),text(row))
            if m_label and label!='Список литературы' and replace_range(row,0,m_label.end(),[text_run(row,'Список литературы')]):
                changes.append('bibliography_heading_canonicalized')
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
