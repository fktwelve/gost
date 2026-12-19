"""Conservative, pure-Python table fragmentation. Never clone unique objects."""
import re,math
from .opc import W,M,children,first,PackageError
from .word import ensure,element,save,value
from .analyze import text,protected_front,paragraph_style
from .integrity import fingerprint,table_semantics
from .fields import text_run
from .page_model import Model,protected_table,apply_image_plan



# The continuation must have the complete source ID (7.2, not 7).
# Do not split unsupported suffixes such as 7.2а at the first period.
CAPTION_NUMBER = r"((?:[А-ЯЁA-Z]\.)?\d+(?:[.-]\d+)*)\b(?![.-]\d)"
CONTINUATION = re.compile(r"^\s*Продолжение таблицы\s+"+CAPTION_NUMBER,re.I)
TABLE_CAPTION = re.compile(r"^\s*Таблица\s+"+CAPTION_NUMBER,re.I)

def _continuation_marker(body,style,number,profile):
    """Emit the final direct formatting now, not only after another export."""
    from .strict import direct_run_format
    p=element(body,'p');pp=ensure(p,'pPr')
    ensure(pp,'pStyle',{'val':style})
    for key in ('keepNext','pageBreakBefore'):ensure(pp,key,{'val':1})
    for key in ('adjustRightInd','snapToGrid'):ensure(pp,key,{'val':0})
    ensure(pp,'spacing',{'before':0,'after':0,'line':240,'lineRule':'auto',
                         'beforeAutospacing':0,'afterAutospacing':0})
    ensure(pp,'ind',{'left':0,'right':0,'firstLine':0})
    ensure(pp,'jc',{'val':'left'})
    direct_run_format(ensure(pp,'rPr'),profile)
    r=text_run(p,'Продолжение таблицы '+number)
    direct_run_format(ensure(r,'rPr'),profile,True)
    p.appendChild(r)
    return p


def generated_continuation(blocks,index,profile):
    """Only our exact single-run layout paragraph between matching fragments."""
    if index<3 or index+1>=len(blocks) or not profile or not {'font','font_half_points'}<=profile.keys():return False
    caption,before,gap,p,after=blocks[index-3:index+2]
    if [(n.namespaceURI,n.localName) for n in (caption,before,gap,p,after)] != [
            (W,'p'),(W,'tbl'),(W,'p'),(W,'p'),(W,'tbl')]:return False
    if any((n.namespaceURI,n.localName)!=(W,'pPr') for n in children(gap)) or gap.getElementsByTagNameNS(W,'sectPr'):
        return False
    style=paragraph_style(p)
    if not re.fullmatch(r'(?:FK_)*FKTableCaption',style) or paragraph_style(caption)!=style:return False
    match=TABLE_CAPTION.match(text(caption)) or CONTINUATION.fullmatch(text(caption))
    if not match or text(p)!='Продолжение таблицы '+match[1]:return False
    if p.ownerDocument.documentElement.getAttribute('xmlns:w')!=W:return False
    for tag in ('tblGrid','tblPr'):
        a,b=first(before,W,tag),first(after,W,tag)
        if a is None or b is None or fingerprint(a)!=fingerprint(b):return False
    expected=_continuation_marker(p.parentNode,style,match[1],profile)
    return fingerprint(p)==fingerprint(expected)


def is_continued_fragment(table):
    """Detect an existing continuation group without touching table rows."""
    cap=table.previousSibling
    while cap is not None and cap.nodeType!=cap.ELEMENT_NODE:cap=cap.previousSibling
    if cap is None or cap.localName!='p':return False
    label=text(cap)
    if CONTINUATION.match(label):return True
    first_cap=TABLE_CAPTION.match(label)
    if first_cap is None:return False
    nxt=table.nextSibling
    while nxt is not None and (nxt.nodeType!=nxt.ELEMENT_NODE or (nxt.localName=='p' and not text(nxt).strip() and not nxt.getElementsByTagNameNS(W,'drawing') and not nxt.getElementsByTagNameNS(W,'sectPr'))):nxt=nxt.nextSibling
    following=CONTINUATION.match(text(nxt)) if nxt is not None and nxt.localName=='p' else None
    return bool(following and following[1].casefold()==first_cap[1].casefold())


def add_continuations(pkg,profile):
    model=Model(pkg,profile);body=model.body;front=protected_front(body);changes=[]
    original_tables=list(pkg.document.getElementsByTagNameNS(W,'tbl')); replacements={}
    layout=model.plan(min_scale=1); flow=[n for n in model.blocks if n.localName in ('p','tbl')]
    positions={flow[r['block']]:r for r in layout['blocks'] if r['block']<len(flow)}
    dirty=False
    for table in children(body,W,'tbl'):
        # Replan only after earlier tables have actually been fragmented.
        if dirty:
            model=Model(pkg,profile);layout=model.plan(min_scale=1);flow=[n for n in model.blocks if n.localName in ('p','tbl')]
            positions={flow[r['block']]:r for r in layout['blocks'] if r['block']<len(flow)}
            dirty=False
        if table in front or table in model.column_sections or protected_table(table) or table.getElementsByTagNameNS(W,'tbl'):continue
        if value(first(first(table,W,'tblPr'),W,'tblCaption'))=='Формула fkgost':continue
        cap=table.previousSibling
        while cap is not None and cap.nodeType!=cap.ELEMENT_NODE:cap=cap.previousSibling
        if cap is None or cap.localName!='p':continue
        match=TABLE_CAPTION.match(text(cap)) or CONTINUATION.match(text(cap))
        if not match:continue
        # Already fragmented groups are not candidates for a second split.
        # A new split here would create another continuation caption/header on
        # every format pass. Keep the existing group for renderer verification.
        if is_continued_fragment(table):
            pkg.warnings.append('table_continuation_needs_word_check');continue
        g=model.geometries[table];block=model.table(table,g.width); ch=model.para(cap,g.width).height
        rows=children(table,W,'tr');headers=rows[:block.header_count];rh=block.row_heights
        # A long table can fit alone yet strand a short closing paragraph on a
        # nearly empty following page. Preserve that paragraph with a meaningful
        # continuation instead of leaving a page containing only a few lines.
        pos=positions.get(table,{}); tail=table.nextSibling
        while tail is not None and (tail.nodeType!=tail.ELEMENT_NODE or (tail.localName=='p' and not text(tail).strip() and not tail.getElementsByTagNameNS(W,'drawing') and not tail.getElementsByTagNameNS(W,'sectPr'))):tail=tail.nextSibling
        tailpos=positions.get(tail,{})
        orphan=(len(rows)>=20 and pos.get('page')==pos.get('end_page') and tail is not None and tail.localName=='p' and tailpos.get('kind')=='text' and 1<=tailpos.get('lines',0)<=5 and tailpos.get('page',0)>pos.get('end_page',0) and layout['free_twips'].get(tailpos.get('page'),0)>g.height*.65 and not model.para(tail,g.width).forced)
        # Use the available part of the preceding sheet instead of keeping a
        # large table whole when it would leave most of that sheet blank.
        prior_page=pos.get('page',0)-1
        preceding_free=layout['free_twips'].get(prior_page,0)
        partial=(len(rows)>=25 and pos.get('page')==pos.get('end_page') and prior_page>=3 and preceding_free>g.height*.40 and positions.get(cap,{}).get('page')==pos.get('page') and not model.para(cap,g.width).forced)
        if model.section_starts.get(cap) in ('nextPage','oddPage','evenPage') or model.section_starts.get(table) in ('nextPage','oddPage','evenPage'):partial=False
        if len(pos.get('segments',[]))<=1 and block.height+ch<=g.height*.98 and not orphan and not partial:continue
        if headers and (any(r.getElementsByTagNameNS(W,t) for r in headers for t in ('bookmarkStart','bookmarkEnd','fldChar','fldSimple','drawing','object','hyperlink','commentRangeStart','commentRangeEnd','commentReference','footnoteReference','endnoteReference','vMerge','ins','del','sdt')) or any(r.getElementsByTagNameNS(M,'oMath') for r in headers)):continue
        gap_height=math.ceil(profile['font_half_points']*10*1.14)
        limit=g.height-max(ch,340)-gap_height; header_height=sum(rh[:len(headers)])
        start=0;chunks=[]
        if orphan:
            # Move only the minimum safe number of data rows needed to attach
            # the conclusion. Do not arbitrarily reserve a quarter of a table.
            target=len(rows)-2
            candidates=[e for e in block.safe_boundaries if len(headers)+2<=e<=target and sum(rh[:e])+ch+gap_height<=g.height and sum(rh[e:])+header_height+tailpos['height_twips']+ch+gap_height<=g.height]
            if candidates:
                cut=max(candidates);chunks=[(0,cut),(cut,len(rows))];start=len(rows)
        if partial and not orphan:
            candidates=[e for e in block.safe_boundaries if len(headers)+2<=e<=len(rows)-2 and sum(rh[:e])+ch+gap_height+40<=preceding_free]
            if candidates:
                cut=max(candidates);chunks=[(0,cut)];start=cut
            else:continue
        if not chunks and len(pos.get('segments',[]))>1:
            seg=pos['segments'][0];pg=seg['page'];end=seg['end_row_exclusive']
            free=layout['free_twips'].get(pg,0)
            # Use measured remainder on the actual first page; allow for one mandatory gap.
            budget=sum(rh[:end])+free-gap_height
            candidates=[e for e in block.safe_boundaries if len(headers)+2<=e<len(rows)-1 and sum(rh[:e])<=budget]
            if candidates:cut=max(candidates);chunks=[(0,cut)];start=cut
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
                p=_continuation_marker(body,paragraph_style(cap) or 'FKTableCaption',match[1],profile)
                body.insertBefore(p,anchor);frag=table.cloneNode(False)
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
                ensure(ensure(row,'trPr'),'cantSplit',{'val':'on'})
                for cell in children(row,W,'tc'):
                    for p in children(cell,W,'p'):ensure(ensure(p,'pPr'),'keepNext',{'val':int(i < len(headers))})
        dirty=True;replacements[table]=fragments;changes.append({'table':match[1],'rows':len(rows),'fragments':len(fragments),'repeated_header_rows':len(headers)*(len(fragments)-1)})
    if list(pkg.document.getElementsByTagNameNS(W,'tbl'))!=[f for t in original_tables for f in replacements.get(t,[t])]:raise PackageError('Нарушена последовательность таблиц.')
    save(pkg,pkg.main,pkg.document)
    return changes,table_semantics(pkg.document)


def reclaim_for_next_row(pkg,profile):
    """Use at most 5% of a preceding raster figure to gain one complete row.
    Recalculate the entire plan and accept only a better first fragment without
    increasing the estimated page count. No font or margin manipulation.
    """
    applied=[]; seen=set()
    for _ in range(8):
        model=Model(pkg,profile);plan=model.plan(min_scale=1)
        nodes=[n for n in model.blocks if n.localName in ('p','tbl')]
        proposal=None
        for pos in plan['blocks']:
            if pos['kind']!='table' or len(pos.get('segments',[]))<2:continue
            node=nodes[pos['block']]
            if node in seen or node in model.column_sections or protected_table(node):continue
            seen.add(node);g=model.geometries[node];b=model.table(node,g.width)
            if len(b.row_heights)<20:continue
            seg=pos['segments'][0];end=seg['end_row_exclusive'];page=seg['page']
            if seg['first_row']!=0:continue
            gap=math.ceil(profile['font_half_points']*10*1.14)
            budget=sum(b.row_heights[:end])+plan['free_twips'].get(page,0)-gap
            candidates=[e for e in b.safe_boundaries if b.header_count+2<=e<len(b.row_heights)-1]
            current=max((e for e in candidates if sum(b.row_heights[:e])<=budget),default=0)
            nxt=min((e for e in candidates if e>current),default=0)
            if not current or not nxt:continue
            deficit=sum(b.row_heights[:nxt])-budget+40
            for image in reversed(plan['blocks'][:pos['block']]):
                if image['page']!=page:break
                if image['kind']!='image':continue
                para=nodes[image['block']];ib=model.para(para,g.width)
                if ib.image_height<=0 or deficit<=0 or deficit>min(ib.image_height*.05,170):continue
                candidate={'block':image['block'],'kind':'scale_image','height_twips':ib.image_height-deficit}
                from .opc import Package
                trial=Package(pkg.write())
                if not apply_image_plan(trial,{'suggestions':[candidate]},min_scale=.95):continue
                tm=Model(trial,profile);tp=tm.plan(min_scale=1)
                new=next((x for x in tp['blocks'] if x['block']==pos['block']),{})
                segments=new.get('segments',[])
                if not segments or segments[0]['page']!=page or tp['pages']>plan['pages']:continue
                newend=segments[0]['end_row_exclusive']
                newbudget=sum(b.row_heights[:newend])+tp['free_twips'].get(page,0)-gap
                if newbudget<sum(b.row_heights[:nxt]):continue
                proposal=candidate;break
            if proposal:break
        if proposal is None:break
        applied.extend(apply_image_plan(pkg,{'suggestions':[proposal]},min_scale=.95))
    return applied
