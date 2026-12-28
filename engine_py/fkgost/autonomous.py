"""Shared, standard-library-only R6 entry point for native Python and Pyodide.
Page numbers are estimates; DOCX remains editable, Word fields remain live.
"""
import hashlib,re
from . import pipeline
from .opc import Package,PackageError,W,M,WP,C,REL,children,first,xml_job
from .word import ensure,save,value,remove,element
from .fields import has_field,text_run
from .analyze import figure_prose,text,protected_front,find_cover,paragraph_style
from .normalize_input import normalize
from .page_model import Model,apply_image_plan
from .integrity import validate,table_semantics
from .continuations import add_continuations


def _prepare(source, original=None, *, toc_depth=3):
    normalized, warnings = normalize(source, toc_depth=toc_depth)
    original, out = original or Package(source), Package(normalized)
    for ns,tag in [(W,'drawing'),(W,'object'),(M,'oMath'),(C,'chart')]:
        if len(original.document.getElementsByTagNameNS(ns,tag)) != len(out.document.getElementsByTagNameNS(ns,tag)):
            raise PackageError('Нарушена сохранность объектов при подготовке.')
    if table_semantics(original.document)!=table_semantics(out.document):
        raise PackageError('Нарушена сохранность таблиц при подготовке.')
    for key,data in original.parts.items():
        if key!=original.main and out.parts.get(key)!=data:
            raise PackageError('Изменена защищённая часть при подготовке.')
    return normalized,warnings,out


@xml_job()
def analyze(source, profile=None):
    from .analyze import analyze_package
    raw=Package(source);raw_map=analyze_package(raw)
    normalized, warnings, prepared=_prepare(source,raw)
    out=pipeline.analyze(normalized,profile,package=prepared)
    out['source_blocks']=raw_map['blocks']
    out['normalization_warnings']=warnings
    out['source_digest']=hashlib.sha256(source).hexdigest()
    out['warnings']=list(dict.fromkeys(out['warnings']+warnings))
    return out


def _place_cover_city(pkg,profile):
    """Ordinary body paragraph, with calculated vertical offset, never footer text."""
    body=first(pkg.document.documentElement,W,'body');cover=find_cover(body)
    if cover is None or protected_front(body):return False
    _,city=cover
    if paragraph_style(city)!='FKTitleCity':return False
    from .toc import compact_blank
    nxt=city.nextSibling
    while nxt is not None and compact_blank(nxt):
        n,nxt=nxt,nxt.nextSibling;body.removeChild(n)
    if nxt is not None and nxt.localName=='p':ensure(ensure(nxt,'pPr'),'pageBreakBefore',{'val':1})
    pp=ensure(city,'pPr');ensure(pp,'spacing',{'before':0,'after':0,'line':360,'lineRule':'auto'})
    model=Model(pkg,profile);g=model.geometries[city]
    blocks=children(body)[:cover[0]+1]
    used=sum(model.para(p,g.width).height for p in blocks if p.localName=='p')
    # A long, ordinary title can overflow even with zero space before its
    # final city line. Borrow only from our own empty spacer paragraphs.
    # Never touch visible runs, protected forms, fields, section breaks or
    # imported blank styles. Do nothing if this cannot fit the whole cover.
    if used>g.height and all(
            n.localName=='p' and paragraph_style(n).startswith('FKTitle')
            and not n.getElementsByTagNameNS(W,'sectPr')
            and all(c.localName=='pPr' or (c.localName=='r'
                    and all(v.localName in ('rPr','t') for v in children(c)))
                    for c in children(n)) for n in blocks):
        spacers=[]
        for n in blocks:
            if paragraph_style(n)!='FKTitleBlank' or any(
                    c.localName!='pPr' for c in children(n)):continue
            sp=first(first(n,W,'pPr'),W,'spacing')
            if tuple(value(sp,k) for k in ('before','after','line','lineRule'))!=('0','0','360','auto'):continue
            spacers.append((sp,model.para(n,g.width).height))
        # Reserve 8 pt for rendering differences. Keep each blank at least
        # 1.5 pt high and distribute the reduction evenly across all gaps.
        if spacers:
            cut=(used-g.height+160+len(spacers)-1)//len(spacers)
            if all(height-cut>=30 for _,height in spacers):
                for sp,height in spacers:
                    ensure(sp.parentNode,'spacing',{'line':height-cut,'lineRule':'exact'})
    # Reserve roughly one body line. Updating the native contents in Word can
    # repaginate the title, where a few points of clearance is not enough.
    ensure(pp,'spacing',{'before':max(0,g.height-used-profile.get('body_line',360)),'after':0,'line':360,'lineRule':'auto'})
    save(pkg,pkg.main,pkg.document);return True


def _fit_protected_cover(pkg, profile):
    """Compress only empty filler on paragraph-only protected covers.
    Never remove an anchor, signature, form table or text.
    """
    from .toc import compact_blank
    body=first(pkg.document.documentElement,W,'body');cover=find_cover(body)
    if not cover or not protected_front(body):return False
    blocks=children(body)[:cover[0]+1];city=cover[1]
    if any(n.localName not in ('p','bookmarkStart','bookmarkEnd') or n.getElementsByTagNameNS(W,'sectPr') for n in blocks):return False
    blocks=[n for n in blocks if n.localName=='p']
    pp=ensure(city,'pPr');ensure(pp,'spacing',{'before':0,'after':0,'line':240,'lineRule':'auto'})
    ensure(pp,'ind',{'left':0,'right':0,'firstLine':0,'hanging':0});ensure(pp,'jc',{'val':'center'})
    model=Model(pkg,profile);g=model.geometries[city]
    heights={n:model.para(n,g.width).height for n in blocks}
    remaining=sum(heights.values())-g.height+420
    for n in reversed(blocks[:-1]):
        if remaining<=0:break
        if not compact_blank(n):continue
        old=heights[n];new=max(80,old-max(0,remaining))
        if new>=old:continue
        props=ensure(n,'pPr');ensure(props,'spacing',{'before':0,'after':0,'line':new,'lineRule':'exact'})
        ensure(props,'keepNext',{'val':0});ensure(props,'widowControl',{'val':0});remaining-=old-new
    if remaining>0:pkg.warnings.append('protected_cover_requires_layout_review')
    save(pkg,pkg.main,pkg.document);return True


def _format_pdf_equations(pkg,profile):
    from .styles import add_tab,formatting
    for p in pkg.document.getElementsByTagNameNS(W,'p'):
        marks=p.getElementsByTagNameNS(WP,'docPr')
        if len(marks)!=1:continue
        match=re.fullmatch(r'PDF equation (\d+)',marks[0].getAttribute('name'))
        if not match or text(p).strip():continue
        pp=ensure(p,'pPr');remove(pp,'tabs');add_tab(pp,profile['object_width_twips']//2,'center');add_tab(pp,profile['object_width_twips'],'right')
        ensure(pp,'jc',{'val':'left'});ensure(pp,'ind',{'left':0,'right':0,'firstLine':0});ensure(pp,'spacing',{'before':0,'after':0,'line':240,'lineRule':'auto'});ensure(pp,'keepNext',{'val':0})
        drawing=p.getElementsByTagNameNS(W,'drawing')[0];run=drawing.parentNode
        if run.parentNode is not p:continue
        tab=element(p,'r');tab.appendChild(element(tab,'tab'));p.insertBefore(tab,run)
        tab=element(p,'r');tab.appendChild(element(tab,'tab'));p.appendChild(tab)
        r=text_run(p,'('+match[1]+')');formatting(ensure(r,'rPr'),profile['font'],profile['font_half_points']);p.appendChild(r)
    save(pkg,pkg.main,pkg.document)


def _balance_isolated_figure(pkg,profile):
    """When a subsection's graph is alone on the next page, move the subsection
    with its graph if the whole group fits a page, without adding a page."""
    for _ in range(3):
        m=Model(pkg,profile);plan=m.plan(min_scale=1);nodes=[n for n in m.blocks if n.localName in ('p','tbl')];rows=plan['blocks'];changed=False
        for i,r in enumerate(rows):
            if r['kind']!='image' or r['page']<3 or i<1:continue
            page=r['page'];prev=rows[i-1]
            if prev['page'] not in (page-1,page) or prev['kind']!='text':continue
            on=[x for x in rows if x['page']==page]
            if any(x['kind'] not in ('image','figure_caption','blank','text') for x in on):continue
            if sum(x['kind']=='text' for x in on)>2:continue
            if any(re.fullmatch(r'Heading[1-9]',paragraph_style(nodes[x['block']])) for x in on):continue
            g=m.geometries[nodes[r['block']]]
            if plan['free_twips'].get(page,0)<g.height*.35:continue
            for k in range(i-1,-1,-1):
                h=rows[k];node=nodes[h['block']]
                if h['page'] not in (page-1,page):break
                if re.fullmatch(r'Heading[2-9]',paragraph_style(node)) and h['page']==page-1:
                    group=rows[k:i]+[x for x in on if x['block']>=r['block']]
                    if sum(x['height_twips'] for x in group)+400<=g.height:
                        pp=ensure(node,'pPr');previous=value(first(pp,W,'pageBreakBefore'))
                        ensure(pp,'pageBreakBefore',{'val':1})
                        if Model(pkg,profile).plan(min_scale=1)['pages']<=plan['pages']:changed=True
                        else:
                            if previous:ensure(pp,'pageBreakBefore',{'val':previous})
                            else:remove(pp,'pageBreakBefore')
                    break
                if h['kind'] in ('table','image'):break
            if changed:break
        if not changed:break
    save(pkg,pkg.main,pkg.document)


def _final_object_gaps(pkg, profile, options):
    """One actual empty 14pt single-spaced paragraph after each final object.
    Applied after table fragmentation so every fragment has the same contract.
    """
    from .strict import empty
    from .styles import formatting
    body=first(pkg.document.documentElement,W,'body');front=protected_front(body)
    for n in list(children(body)):
        if n in front:continue
        if not ((n.localName=='tbl' and options.get('tables',True) and value(first(first(n,W,'tblPr'),W,'tblCaption'))!='Формула fkgost') or (n.localName=='p' and options.get('drawings',True) and not figure_prose(text(n)) and re.match(r'^\s*Рисунок\s+(?:[А-ЯA-Z]\.)?\d+\b',text(n),re.I))):continue
        following=n.nextSibling
        while following is not None and following.nodeType!=following.ELEMENT_NODE:following=following.nextSibling
        if following is not None and empty(following):
            gap=following
            nxt=gap.nextSibling
            while nxt is not None and nxt.nodeType==nxt.ELEMENT_NODE and empty(nxt):
                old,nxt=nxt,nxt.nextSibling;body.removeChild(old)
        else:
            gap=element(body,'p');body.insertBefore(gap,following)
        for child in list(children(gap)):gap.removeChild(child)
        pp=ensure(gap,'pPr');ensure(pp,'pStyle',{'val':'Normal'});ensure(pp,'spacing',{'before':0,'after':0,'line':240,'lineRule':'auto','beforeAutospacing':0,'afterAutospacing':0});ensure(pp,'ind',{'left':0,'right':0,'firstLine':0})
        for name in ('keepNext','keepLines','pageBreakBefore','widowControl'):ensure(pp,name,{'val':0})
        formatting(ensure(pp,'rPr'),profile['font'],profile['font_half_points'])
    save(pkg,pkg.main,pkg.document)


def _keep_short_tables(pkg, profile):
    """Keep a reasonably short data table intact without forcing a fixed break.
    Long tables and protected title forms retain their original flow.
    """
    model=Model(pkg,profile); front=protected_front(model.body); count=0
    from .page_model import protected_table
    from .continuations import is_continued_fragment
    for table in children(model.body,W,'tbl'):
        if table in front or protected_table(table) or is_continued_fragment(table):continue
        rows=children(table,W,'tr'); g=model.geometries[table]
        caption=table.previousSibling
        while caption is not None and caption.nodeType!=caption.ELEMENT_NODE:caption=caption.previousSibling
        caption_height=model.para(caption,g.width).height if caption is not None and caption.localName=="p" and re.match(r"^\s*(?:Таблица|Продолжение таблицы)\s+",text(caption),re.I) else 0
        height=model.table(table,g.width).height+caption_height
        if not (2<=len(rows)<=12 and height<=g.height*.98 or 13<=len(rows)<=24 and height<=g.height*.60):continue
        for i,row in enumerate(rows):
            for cell in children(row,W,'tc'):
                for para in children(cell,W,'p'):
                    ensure(ensure(para,'pPr'),'keepNext',{'val':int(i<len(rows)-1)})
        count+=1
    save(pkg,pkg.main,pkg.document)
    return count


def _avoid_orphan_page(pkg, profile):
    """Try shrinking a wide diagram to absorb a short spill before a new chapter.
    Never resize charts, never crop, and accept only a reduction of estimated pages.
    """
    from .objects import PIC
    attempts=[]
    for _ in range(3):
        model=Model(pkg,profile);plan=model.plan(min_scale=1)
        blocks=[n for n in model.blocks if n.localName in ('p','tbl')]
        proposals=[]
        for page,free in plan['free_twips'].items():
            if page<=2 or page>=plan['pages']:continue
            rows=[r for r in plan['blocks'] if r['page']==page and r['end_page']==page]
            if not rows or any(r['kind'] not in ('text','blank') for r in rows):continue
            if any(r['page']<page<=r['end_page'] for r in plan['blocks']):continue
            if not any(r['kind']=='text' for r in rows):continue
            if any(model.para(blocks[r['block']],model.geometries[blocks[r['block']]].width).forced for r in rows):continue
            g=model.geometries[blocks[rows[0]['block']]]
            if free<g.height*.79:continue
            prev=[r for r in plan['blocks'] if r['page']==page-1 and r['kind']=='image']
            if not prev:continue
            r=prev[-1];node=blocks[r['block']];b=model.para(node,g.width)
            if b.image_height<=0 or b.image_width/b.image_height<1.6 or len(node.getElementsByTagNameNS(PIC,'pic'))!=1:continue
            # Extra margin makes the decision less sensitive to line-metric error.
            deficit=g.height-free-plan['free_twips'].get(page-1,0)+120
            target=b.image_height-deficit
            if target<b.image_height*.58 or b.image_width*target/b.image_height<5100:continue
            proposals.append({'block':r['block'],'kind':'scale_image','height_twips':target})
            break
        if not proposals:break
        trial=Package(pkg.write());applied=apply_image_plan(trial,{'suggestions':proposals},min_scale=.58)
        if not applied or Model(trial,profile).plan(min_scale=1)['pages']>=plan['pages']:break
        # Transfer only the geometry, not an unrelated package rewrite.
        attempts.extend(apply_image_plan(pkg,{'suggestions':proposals},min_scale=.58))
    return attempts


def _protect_long_table_sections(pkg,profile):
    """Prevent a nearly full-page table-only continuous section from clipping.

    Some renderers truncate a table when a continuous section starts near the
    bottom of a page and ends on the next page. Use a next-page section start
    only for nearly full-page, ordinary single-column table sections with the
    same page geometry. Preserve section metadata, rows, cells and data.
    """
    from .page_model import protected_table
    model=Model(pkg,profile);sections=[];begin=0;changed=0
    for i,n in enumerate(model.blocks):
        sec=n if n.localName=='sectPr' else first(first(n,W,'pPr'),W,'sectPr')
        if sec is not None:
            sections.append((model.blocks[begin:i+1],sec));begin=i+1
    for (prev,previous),(group,sec) in zip(sections,sections[1:]):
        if not prev or not group or value(first(sec,W,'type'))!='continuous':continue
        if any(value(first(s,W,'cols'),'num') not in ('','1') for s in (previous,sec)):continue
        # No landscape/width change, headers/numbering or forms are altered.
        def geometry_signature(s):
            return tuple(first(s,W,k).toxml() if first(s,W,k) is not None else '' for k in ('pgSz','pgMar','cols'))
        if geometry_signature(previous)!=geometry_signature(sec):continue
        tables=[n for n in group if n.localName=='tbl']
        if len(tables)!=1 or protected_table(tables[0]):continue
        table=tables[0];g=model.geometries[table];h=model.table(table,g.width).height
        if not g.height*.8<=h<=g.height:continue
        caption=None;safe=True
        for n in group:
            if n is table or n.localName=='sectPr':continue
            if n.localName!='p':safe=False;break
            if any(n.getElementsByTagNameNS(ns,k) for ns,k in ((W,'drawing'),(W,'object'),(W,'pict'),(M,'oMath'),(W,'fldChar'),(W,'fldSimple'),(W,'hyperlink'))):safe=False;break
            if not text(n).strip():continue
            if caption is None and re.match(r'^\s*(?:Таблица|Продолжение таблицы)\s+\d',text(n),re.I) and group.index(n)<group.index(table):caption=n
            else:safe=False;break
        if not safe or caption is None or h+model.para(caption,g.width).height>g.height:continue
        ensure(sec,'type',{'val':'nextPage'});changed+=1
    if changed:save(pkg,pkg.main,pkg.document)
    return changed


def native_numeric_page_targets(package):
    """Known Word TOC rows with separate title and numeric hyperlinks."""
    if not has_field(package.document,'TOC'):
        return
    for row in package.document.getElementsByTagNameNS(W,'p'):
        if not re.fullmatch(r'(?:FK_)*TOC[1-9]',paragraph_style(row),re.I):continue
        links=children(row,W,'hyperlink')
        if len(links)!=2:continue
        label,number=links;anchor=value(label,'anchor')
        if not re.fullmatch(r'_Toc[0-9A-Za-z_]+',anchor) or value(number,'anchor')!=anchor:continue
        if any(link.getAttributeNS(REL[:-1],'id') for link in links) or not text(label).strip():continue
        runs=children(number,W,'r')
        if len(runs)!=1 or any(n.localName not in {'rPr','t'} for n in children(runs[0],W)):continue
        targets=children(runs[0],W,'t')
        if len(targets)!=1 or not re.fullmatch(r'[1-9][0-9]*',text(number)):continue
        yield anchor,targets[0]


def _fill_cache(package, pages, profile):
    from .styles import formatting
    from .fields import instruction_groups
    count=0
    # A user style can have an arbitrary (even numeric) id. StyleManager
    # recognises the paragraph by name. Resolve aliases lazily, once per pass.
    toc_aliases=None
    def generated_toc_style(ident):
        nonlocal toc_aliases
        if re.fullmatch(r'(?:FK_)*(?:FK_R6_)?TOC[1-9]',ident,re.I):
            return True
        if not ident:
            return False
        if toc_aliases is None:
            from .word import rel_part
            part=rel_part(package,'styles')
            styles=children(package.dom(part).documentElement,W,'style') if part else ()
            toc_aliases={value(s,'styleId') for s in styles if value(s,'type')=='paragraph'
                         and re.fullmatch(r'(?:Содержание|TOC) [1-3]',value(first(s,W,'name')),re.I)}
        return ident in toc_aliases
    for anchor,target in native_numeric_page_targets(package):
        if anchor not in pages:continue
        new=str(pages[anchor])
        if text_code(target)!=new:
            while target.firstChild:target.removeChild(target.firstChild)
            target.appendChild(package.document.createTextNode(new));count+=1
    # Native Word may instead encode the cached page as a complex PAGEREF
    # inside one hyperlink, or as w:fldSimple. Restrict native changes to
    # actual TOC rows; ordinary cross-references must remain untouched.
    def native_toc_field(node, anchor):
        if not has_field(package.document,'TOC'):return False
        while node is not None and node.nodeType==node.ELEMENT_NODE:
            if node.namespaceURI==W and node.localName=='hyperlink':
                if value(node,'anchor')!=anchor or node.getAttributeNS(REL[:-1],'id'):return False
            if node.namespaceURI==W and node.localName=='p':
                return bool(re.fullmatch(r'(?:FK_)*TOC[1-9]',paragraph_style(node),re.I))
            node=node.parentNode
        return False
    field_pattern=r'\s*PAGEREF\s+(fk_toc_\d+|_Toc[0-9A-Za-z_]+)(?:\s+\\h)?\s*'
    for field in package.document.getElementsByTagNameNS(W,'fldSimple'):
        m=re.fullmatch(field_pattern,value(field,'instr'),re.I)
        if not m or m[1] not in pages or not m[1].lower().startswith('_toc') or not native_toc_field(field,m[1]):continue
        runs=children(field,W,'r')
        if len(runs)!=1 or len(children(field))!=1 or any(n.localName not in {'rPr','t'} for n in children(runs[0],W)):continue
        targets=children(runs[0],W,'t')
        if len(targets)!=1 or not re.fullmatch(r'[1-9][0-9]*',text(field)):continue
        new=str(pages[m[1]])
        if text(field)!=new:
            target=targets[0]
            while target.firstChild:target.removeChild(target.firstChild)
            target.appendChild(package.document.createTextNode(new));count+=1
    for instruction,fragments in instruction_groups(package.document):
        code=fragments[-1]
        if any(n.parentNode.parentNode is not code.parentNode.parentNode for n in fragments):continue
        m=re.fullmatch(field_pattern,instruction,re.I)
        if not m or m[1] not in pages: continue
        native=m[1].lower().startswith('_toc')
        if native and not native_toc_field(code,m[1]):continue
        parent=code.parentNode.parentNode;run=code.parentNode.nextSibling; separated=False; targets=[]
        while run is not None:
            if run.nodeType==run.ELEMENT_NODE:
                kind=value(first(run,W,'fldChar'),'fldCharType')
                if kind=='end':
                    new_value=str(pages[m[1]])
                    if native:
                        # Only replace an uncomplicated existing numeric result.
                        if not separated or not targets or not re.fullmatch(r'[1-9][0-9]*',''.join(text_code(n) for n in targets)):break
                        if any(any(c.localName not in {'rPr','t'} for c in children(n.parentNode)) for n in targets):break
                    if ''.join(text_code(n) for n in targets)==new_value:
                        break
                    for n in targets:
                        old_run=n.parentNode
                        old_run.removeChild(n)
                        if all(x.localName=='rPr' for x in children(old_run)):
                            old_run.parentNode.removeChild(old_run)
                    replacement=text_run(parent,new_value)
                    props=ensure(replacement,'rPr')
                    formatting(props,profile['font'],profile['font_half_points'])
                    for tag,val in [('i',0),('iCs',0),('b',0),('bCs',0),('u','none'),('highlight','none'),('caps',0),('smallCaps',0)]:ensure(props,tag,{'val':val})
                    # These result runs are created after visual_contract. Match
                    # its strike defaults now, only on our linked TOC rows.
                    if (not native and parent.namespaceURI==W and parent.localName=='p'
                            and generated_toc_style(paragraph_style(parent))
                            and any(value(link,'anchor')==m[1] for link in children(parent,W,'hyperlink'))):
                        for tag in ('strike','dstrike'):
                            ensure(props,tag,{'val':0})
                    parent.insertBefore(replacement,run);count+=1;break
                if native and (kind=='begin' or (separated and (run.namespaceURI!=W or run.localName!='r' or any(n.localName not in {'rPr','t'} for n in children(run))))):break
                if separated:targets.extend(children(run,W,'t'))
                separated |= kind=='separate'
            run=run.nextSibling
    save(package,package.main,package.document)
    return count


def text_code(n):
    return ''.join(c.data for c in n.childNodes if c.nodeType==c.TEXT_NODE)


@xml_job()
def format_docx(source,profile,options=None):
    options=dict(options or {})
    profile=dict(profile, preserve_table_grid=True)
    if options.get('source_digest') and options['source_digest']!=hashlib.sha256(source).hexdigest():
        raise PackageError('Документ изменился. Повторите анализ.')
    from .analyze import analyze_package
    raw=Package(source);raw_map=analyze_package(raw)
    normalized,warnings,prepared=_prepare(source,raw,toc_depth=(options.get("toc_depth",profile["toc_depth"])
                                                       if options.get("toc",True) else None))
    options.pop('source_digest',None)
    # Generate contents for recognizable reports even if the source lacks it.
    # Preserve genuinely unstructured notes; explicit toc=False remains respected.
    body=first(raw.document.documentElement,W,'body')
    from .toc import manual_toc_region,toc_header_label
    had_toc=(has_field(raw.document,'TOC') or manual_toc_region(body) is not None
             or any(n.localName=='p' and toc_header_label(text(n)) for n in children(body)))
    if not had_toc and not options.get('force_toc',False):
        headings=[b for b in analyze_package(prepared)['blocks'] if b['kind'] in {'heading','unnumbered_heading','appendix'} and b['level']==1]
        # Our unedited blank cover alone must not trigger a TOC on a repeat.
        from .title import blank_title_prefix
        authored_cover = find_cover(body) is not None and blank_title_prefix(body) is None
        formal_report=bool(headings) and (authored_cover or len(headings)>=2)
        if not formal_report:
            options['toc']=False
            profile=dict(profile,chapter_new_page=False)
        else:
            profile=dict(profile,chapter_new_page=True)
    # Freeze recognition before style application. Report raw and normalized
    # maps separately; overrides use the normalized IDs shown by analyze().
    from .cover_contract import recover_cover_city
    if recover_cover_city(prepared):
        normalized=prepared.write()
        warnings.append('legacy_title_city_recovered')
    if options.get('web_narrow_landscape') and options.get('tables',True):
        from .section_flow import prefer_portrait_for_narrow_insert
        if prefer_portrait_for_narrow_insert(prepared,profile):
            normalized=prepared.write()
            warnings.append('narrow_landscape_to_portrait')
    recognition=analyze_package(prepared)
    recognition['source_digest']=hashlib.sha256(normalized).hexdigest()
    options.setdefault('round_table_values',False)
    result,pkg=pipeline.format_checked(normalized,profile,options,recognition=recognition,package=prepared,defer_figure_pairs=True)
    del prepared,normalized
    base=result['bytes']
    from .strict import visual_contract
    visual_contract(pkg,profile)
    from .cover_contract import enforce_title_sizes,enforce_web_title_header,normalize_cover,isolate_contents
    normalize_cover(pkg,profile,missing_placeholders=options.get("legacy_title_placeholders",False),
                    web_title=options.get("web_title_contract",False))
    isolate_contents(pkg,profile)
    if options.get("web_title_contract"):
        enforce_web_title_header(pkg,profile)
    enforce_title_sizes(pkg,profile)
    _place_cover_city(pkg,profile)
    _fit_protected_cover(pkg,profile)
    if options.get('web_chapter_flow'):
        from .chapter_flow import enforce_chapter_flow
        enforce_chapter_flow(pkg, profile)
    # Suppress only unmistakable draft-only headers; retain unrelated header contents.
    for sect in pkg.document.getElementsByTagNameNS(W,'sectPr'):
        for ref in list(children(sect,W,'headerReference')):
            rel=pkg.rels[pkg.main].get(ref.getAttributeNS(REL[:-1],'id'))
            if rel and not rel[2]:
                hdr=pkg.dom(rel[1]); label=text(hdr.documentElement).strip()
                if 'черновик' in label.casefold() and not any(hdr.getElementsByTagNameNS(W,k) for k in ('drawing','object','fldChar','fldSimple','hyperlink')):
                    sect.removeChild(ref)
    save(pkg,pkg.main,pkg.document)
    if options.get("tables",True):_keep_short_tables(pkg,profile)
    # Use the same deterministic plan on every platform; no shell, Word, fonts or network.
    plan=Model(pkg,profile).plan(min_scale=.72)
    if options.get('drawings',True):
        applied=apply_image_plan(pkg,plan)
    else: applied=[]
    _final_object_gaps(pkg,profile,options)
    if options.get("tables",True) and options.get("drawings",True):
        from .continuations import reclaim_for_next_row
        applied.extend(reclaim_for_next_row(pkg,profile))
    continuations, expected_tables = add_continuations(pkg,profile) if options.get("tables",True) else ([],table_semantics(pkg.document))
    if options.get('drawings',True):applied.extend(_avoid_orphan_page(pkg,profile))
    _format_pdf_equations(pkg,profile)
    _final_object_gaps(pkg,profile,options)
    if options.get('drawings',True):applied.extend(_avoid_orphan_page(pkg,profile))
    _balance_isolated_figure(pkg,profile)
    # Re-evaluate remaining space after table fragmentation and its required gaps.
    if options.get('drawings',True):
        applied.extend(apply_image_plan(pkg,Model(pkg,profile).plan(min_scale=.72)))
        from .objects import fit_captioned_pairs
        fit_captioned_pairs(pkg,profile)
    guarded_sections=_protect_long_table_sections(pkg,profile) if options.get('tables',True) else 0
    if options.get('web_chapter_flow'):
        enforce_chapter_flow(pkg, profile)
    # Recompute after changing geometry and after adding cached page digits.
    for _ in range(3):
        plan=Model(pkg,profile,precise_inline=True).plan(min_scale=1)
        if not _fill_cache(pkg,plan['bookmarks'],profile):break
    else:
        plan=Model(pkg,profile,precise_inline=True).plan(min_scale=1)
    output=pkg.write()
    checked=Package(output)
    audit=validate(base,checked,{'expected_tables':expected_tables})
    if audit['status']!='PASS':raise PackageError('Не пройдена проверка после расчёта страниц: '+str(audit['checks']))
    result.update(bytes=output,audit=audit,field_update_state='estimated',layout={'pages_estimated':plan['pages'],'images_scaled':len(applied),'table_continuations':continuations,'protected_table_sections':guarded_sections,'warnings':plan['warnings']})
    result['warnings']=list(dict.fromkeys(warnings+result['warnings']+pkg.warnings+plan['warnings']+['page_numbers_estimated']+(['table_continuation_needs_word_check'] if any(s['kind']=='table_continuation_review' for s in plan['suggestions']) else [])))
    from .acceptance import compare
    independent=compare(raw,checked)
    result['independent_acceptance']=independent
    result['recognition']={'blocks':recognition['blocks'], 'basis':'normalized_input', 'source_blocks':raw_map['blocks'], 'normalization_warnings':warnings}
    if independent['status']!='PASS':
        result['warnings'].append('independent_acceptance_'+independent['status'].lower())
        result['warnings'].extend('Контроль: '+i['code'] for i in independent['issues'])
    ambiguous=[b['id'] for b in recognition['blocks'] if b.get('review_required') and str(b['id']) not in options.get('overrides',{})]
    if ambiguous: result['warnings'].append('Неоднозначные блоки (ID): '+', '.join(map(str,ambiguous)))
    return result
