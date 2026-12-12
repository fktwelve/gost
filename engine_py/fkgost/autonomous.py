"""Shared, standard-library-only R6 entry point for native Python and Pyodide.
Page numbers are estimates; DOCX remains editable, Word fields remain live.
"""
import hashlib,re
from . import pipeline
from .opc import Package,PackageError,W,M,WP,C,REL,children,first
from .word import ensure,save,value,remove,element
from .fields import has_field,text_run
from .analyze import text,protected_front,find_cover,paragraph_style
from .normalize_input import normalize
from .page_model import Model,apply_image_plan
from .integrity import validate,table_semantics
from .continuations import add_continuations


def _prepare(source):
    normalized, warnings = normalize(source)
    original, out = Package(source), Package(normalized)
    for ns,tag in [(W,'drawing'),(W,'object'),(M,'oMath'),(C,'chart')]:
        if len(original.document.getElementsByTagNameNS(ns,tag)) != len(out.document.getElementsByTagNameNS(ns,tag)):
            raise PackageError('Нарушена сохранность объектов при подготовке.')
    if table_semantics(original.document)!=table_semantics(out.document):
        raise PackageError('Нарушена сохранность таблиц при подготовке.')
    for key,data in original.parts.items():
        if key!=original.main and out.parts.get(key)!=data:
            raise PackageError('Изменена защищённая часть при подготовке.')
    return normalized,warnings


def analyze(source, profile=None):
    normalized, warnings=_prepare(source)
    out=pipeline.analyze(normalized,profile)
    out['source_digest']=hashlib.sha256(source).hexdigest()
    out['warnings']=list(dict.fromkeys(out['warnings']+warnings))
    return out


def _place_cover_city(pkg):
    body=first(pkg.document.documentElement,W,'body'); cover=find_cover(body)
    if cover is None or protected_front(body):return False
    _,city=cover
    # Preserve unusual complex city lines; only move ordinary text to an empty first-page footer.
    if any(city.getElementsByTagNameNS(W,t) for t in ('drawing','object','fldChar','hyperlink','bookmarkStart','sectPr')):return False
    section=pkg.document.getElementsByTagNameNS(W,'sectPr')[0]
    ref=next((x for x in children(section,W,'footerReference') if value(x,'type')=='first'),None)
    if ref is None:return False
    relation=pkg.rels[pkg.main].get(ref.getAttributeNS(REL[:-1],'id'))
    if relation is None or relation[2]:return False
    footer=pkg.dom(relation[1]);root=footer.documentElement
    from .toc import compact_blank
    if not all(compact_blank(x) for x in children(root)):return False
    for n in children(root):root.removeChild(n)
    line=element(root,'p');pr=ensure(line,'pPr');ensure(pr,'pStyle',{'val':paragraph_style(city)});ensure(pr,'jc',{'val':'center'});ensure(pr,'ind',{'left':0,'right':0,'firstLine':0});ensure(pr,'spacing',{'before':0,'after':425,'line':240,'lineRule':'auto'});line.appendChild(text_run(line,text(city).strip()));root.appendChild(line)
    prev=city.previousSibling
    while prev is not None and compact_blank(prev):
        n,prev=prev,prev.previousSibling;body.removeChild(n)
    nxt=city.nextSibling
    while nxt is not None and compact_blank(nxt):
        n,nxt=nxt,nxt.nextSibling;body.removeChild(n)
    body.removeChild(city)
    if nxt is not None and nxt.localName=='p':ensure(ensure(nxt,'pPr'),'pageBreakBefore',{'val':1})
    save(pkg,relation[1],footer);save(pkg,pkg.main,pkg.document)
    return True


def _keep_short_tables(pkg, profile):
    """Keep a reasonably short data table intact without forcing a fixed break.
    Long tables and protected title forms retain their original flow.
    """
    model=Model(pkg,profile); front=protected_front(model.body); count=0
    from .page_model import protected_table
    for table in children(model.body,W,'tbl'):
        if table in front or protected_table(table):continue
        rows=children(table,W,'tr'); g=model.geometries[table]
        caption=table.previousSibling
        while caption is not None and caption.nodeType!=caption.ELEMENT_NODE:caption=caption.previousSibling
        caption_height=model.para(caption,g.width).height if caption is not None and caption.localName=="p" and re.match(r"^\s*(?:Таблица|Продолжение таблицы)\s+",text(caption),re.I) else 0
        if len(rows)<2 or model.table(table,g.width).height+caption_height>g.height*.98:continue
        for i,row in enumerate(rows):
            for cell in children(row,W,'tc'):
                for para in children(cell,W,'p'):
                    ensure(ensure(para,'pPr'),'keepNext',{'val':int(i<len(rows)-1)})
        count+=1
    save(pkg,pkg.main,pkg.document)
    return count


def _fill_cache(package, pages):
    count=0
    for code in package.document.getElementsByTagNameNS(W,'instrText'):
        m=re.fullmatch(r'\s*PAGEREF (fk_toc_\d+) \\h\s*',text_code(code),re.I)
        if not m or m[1] not in pages: continue
        parent=code.parentNode.parentNode;run=code.parentNode.nextSibling; separated=False; targets=[]
        while run is not None:
            if run.nodeType==run.ELEMENT_NODE:
                kind=value(first(run,W,'fldChar'),'fldCharType')
                if kind=='end':
                    for n in targets:n.parentNode.removeChild(n)
                    replacement=text_run(parent,str(pages[m[1]]))
                    props=ensure(replacement,'rPr')
                    for tag,val in [('i',0),('iCs',0),('b',0),('bCs',0),('u','none'),('sz',28),('szCs',28)]:ensure(props,tag,{'val':val})
                    parent.insertBefore(replacement,run);count+=1;break
                if separated:targets.extend(children(run,W,'t'))
                separated |= kind=='separate'
            run=run.nextSibling
    save(package,package.main,package.document)
    return count


def text_code(n):
    return ''.join(c.data for c in n.childNodes if c.nodeType==c.TEXT_NODE)


def format_docx(source,profile,options=None):
    options=dict(options or {})
    if options.get('source_digest') and options['source_digest']!=hashlib.sha256(source).hexdigest():
        raise PackageError('Документ изменился. Повторите анализ.')
    normalized,warnings=_prepare(source)
    options.pop('source_digest',None)
    # Preserve short documents without contents. Manual TOC converted by the
    # preparer is an existing TOC, not a request to add a new one.
    raw=Package(source); body=first(raw.document.documentElement,W,'body')
    had_toc=has_field(raw.document,'TOC') or any(n.localName=='p' and text(n).strip().casefold()=='содержание' for n in children(body))
    if not had_toc and not options.get('force_toc',False):
        options['toc']=False
        profile=dict(profile,chapter_new_page=False)
    result=pipeline.format_docx(normalized,profile,options)
    base=result['bytes'];pkg=Package(base)
    _place_cover_city(pkg)
    if options.get("tables",True):_keep_short_tables(pkg,profile)
    # Use the same deterministic plan on every platform; no shell, Word, fonts or network.
    plan=Model(pkg,profile).plan(min_scale=.72)
    if options.get('drawings',True):
        applied=apply_image_plan(pkg,plan)
    else: applied=[]
    continuations, expected_tables = add_continuations(pkg,profile) if options.get("tables",True) else ([],table_semantics(pkg.document))
    # Recompute after changing geometry and after adding cached page digits.
    for _ in range(3):
        plan=Model(pkg,profile).plan(min_scale=1)
        if not _fill_cache(pkg,plan['bookmarks']):break
    plan=Model(pkg,profile).plan(min_scale=1)
    output=pkg.write()
    audit=validate(base,output,{'expected_tables':expected_tables})
    if audit['status']!='PASS':raise PackageError('Не пройдена проверка после расчёта страниц: '+str(audit['checks']))
    result.update(bytes=output,audit=audit,field_update_state='estimated',layout={'pages_estimated':plan['pages'],'images_scaled':len(applied),'table_continuations':continuations,'warnings':plan['warnings']})
    result['warnings']=list(dict.fromkeys(warnings+result['warnings']+plan['warnings']+['page_numbers_estimated']+(['table_continuation_needs_word_check'] if any(s['kind']=='table_continuation_review' for s in plan['suggestions']) else [])))
    return result
