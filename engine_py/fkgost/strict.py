"""Semantic normalization and explicit visual contract, independent of input styles."""
import re
from .opc import W,M,WP,C,children,first
from .word import ensure,remove,value,save,element
from .fields import text_run,has_field
from .styles import formatting
from .references import LITERAL_ID
from .analyze import figure_prose,text,visible_text,find_cover,protected_front,paragraph_style,bibliography_heading

CAP=re.compile(r'^\s*(таблица|табл\.?|рисунок|рис\.?)\s*№?\s*('+LITERAL_ID+r')\s*(?:[.\-–—:/]\s*)?(.*)$',re.I)
EQ=re.compile(r'^\s*(?:форм\.?\s*|№\s*)?[\[(]?\s*(\d{1,5})\s*[\])]?\.?\s*$',re.I)
HEAD=re.compile(r'^(\s*\d{1,3}(?:\.\d{1,3})*)(?:[.)])?\s+(\S.*)$')

def simple(n):
    return all(c.namespaceURI==W and (c.localName=='pPr' or (c.localName=='r' and all(r.localName in {'rPr','t'} for r in children(c)))) for c in children(n))

def replace(n,s):
    for r in children(n,W,'r'):n.removeChild(r)
    n.appendChild(text_run(n,s))

def replace_heading_label(n, label):
    """Preserve boundary bookmarks and proofing markers; reject complex content."""
    nodes=children(n); runs=[r for r in nodes if r.namespaceURI==W and r.localName=='r']
    if not runs:return False
    a,b=nodes.index(runs[0]),nodes.index(runs[-1])
    for i,c in enumerate(nodes):
        if c.namespaceURI!=W:return False
        if c.localName=='r':
            if any(x.namespaceURI!=W or x.localName not in {'rPr','t','tab'} for x in children(c)):return False
        elif c.localName in {'pPr','proofErr'}:continue
        elif c.localName in {'bookmarkStart','bookmarkEnd'} and (i<a or i>b):continue
        else:return False
    n.insertBefore(text_run(n,label),runs[0])
    for r in runs:n.removeChild(r)
    return True


def empty(n):
    return n.localName=='p' and not text(n).strip() and not n.getElementsByTagNameNS(M,'oMath') and all(c.localName=='pPr' or (c.localName=='r' and all(x.localName in {'rPr','t','br','tab','lastRenderedPageBreak'} for x in children(c))) for c in children(n)) and not n.getElementsByTagNameNS(W,'sectPr')

def adjacent(n,d):
    x=n.nextSibling if d>0 else n.previousSibling
    while x is not None and (x.nodeType!=x.ELEMENT_NODE or empty(x)):
        x=x.nextSibling if d>0 else x.previousSibling
    return x

def picture(n):return n is not None and n.localName=='p' and not text(n).strip() and bool(n.getElementsByTagNameNS(W,'drawing'))

def dash_label(n, s):
    """An em dash is a label separator only in a verified consecutive OMML series."""
    label = re.fullmatch(r'—\s+([1-9]\d{0,4})', s)
    if not label or len(children(n, M, 'oMath')) != 1:
        return None
    content = [c for c in children(n) if c.localName != 'pPr']
    if content[0].namespaceURI != M:
        return None
    for step in (-1, 1):
        p = n
        for _ in range(5):
            p = adjacent(p, step)
            if p is None or p.localName != 'p' or p.getElementsByTagNameNS(W, 'sectPr'):
                return None
            if p.getElementsByTagNameNS(M, 'oMath'):
                other = EQ.fullmatch(text(p))
                if not other or int(other[1]) != int(label[1]) + step:
                    return None
                break
        else:
            return None
    return label


def prepare(pkg):
    """Canonicalize only locally verified labels, without touching table/math data."""
    from .analyze import classify,named_roles
    doc=pkg.document;body=first(doc.documentElement,W,'body');front=protected_front(body);cover=find_cover(body)
    if cover:front.update(children(body)[:cover[0]+1])
    roles=named_roles(pkg); changes=[]
    # The ministry belongs only on a recognized academic title page. Never invent the institution.
    if cover:
        from .title import MINISTRY
        title_nodes=children(body)[:cover[0]+1]
        if title_nodes and title_nodes[0].localName=='p' and not protected_front(body):
            lines=title_nodes[:3]
            first_text=" ".join(visible_text(lines[0]).split())
            if (re.fullmatch(r'МИНИСТЕРСТВО\s+НАУКИ\s+И\s+ВЫСШЕГО\s+ОБРАЗОВАНИЯ(?:\s+(?:РОССИЙСКОЙ\s+ФЕДЕРАЦИИ|РФ))?',first_text,re.I) or re.match(r'^МИНИСТЕРСТВО\s+НАУКИ\s+И\s+ВЫСШЕГО\s+ОБРАЗОВАНИЯ\s+РОССИЙСКОЙ\s+ФЕДЕРАЦИИ\s+.*(?:университет|институт|академи|образовательное)',first_text,re.I)):
                if simple(lines[0]) and (re.search(r"РОССИЙСКОЙ\s+ФЕДЕРАЦИИ|\bРФ\b", first_text,re.I) or (len(lines)>1 and re.fullmatch(r"\s*РОССИЙСКОЙ ФЕДЕРАЦИИ\s*",text(lines[1]),re.I))):
                    suffix=re.sub(r'^МИНИСТЕРСТВО\s+НАУКИ\s+И\s+ВЫСШЕГО\s+ОБРАЗОВАНИЯ\s*(?:РОССИЙСКОЙ\s+ФЕДЕРАЦИИ|РФ)?\s*','',first_text,flags=re.I)
                    # Do not discard university text joined to the ministry paragraph.
                    if suffix and re.search(r'университет|институт|академи|образовательное',suffix,re.I):
                        inst=element(body,'p');inst.appendChild(text_run(inst,suffix));body.insertBefore(inst,lines[0].nextSibling);front.add(inst)
                    replace(lines[0], 'МИНИСТЕРСТВО НАУКИ И ВЫСШЕГО ОБРАЗОВАНИЯ')
                    if len(lines)>1 and re.fullmatch(r'\s*РОССИЙСКОЙ ФЕДЕРАЦИИ\s*',text(lines[1]),re.I):
                        pass
                    else:
                        line=element(body,'p');line.appendChild(text_run(line,'РОССИЙСКОЙ ФЕДЕРАЦИИ'));body.insertBefore(line,lines[0].nextSibling)
                    changes.append('ministry_two_lines')
            elif re.search(r'университет|институт|академи|образовательное учреждение',first_text,re.I):
                pkg.warnings.append('title_ministry_missing')
                changes.append('title_ministry_missing')
    # Manual TOC evidence is handled as a whole region in normalize_input.
    # A partial match is not evidence that an arbitrary body paragraph is a heading.
    def sentence_case(label):
        if label.islower():return label[:1].upper()+label[1:]
        if not label.isupper():return label
        acronyms={'РФ','СССР','СНГ','США','ЕС','НИУ','РГУ','МЧС','ГОСТ','ГРП','ГДИ','КВД','ПХГ','УКПГ','ДКС','НКТ','СПГ','ТЭК','ВИЭ','НГКМ','МПа','КПа','ОММL'}
        parts=re.split(r'(\W+)',label)
        out=''.join(x if x in acronyms else x.lower() for x in parts)
        return out[:1].upper()+out[1:] if parts[0] not in acronyms else out
    for n in list(children(body,W,'p')):
        if n in front:continue
        if re.fullmatch(r"(?:FK_)*TOC[1-9]",paragraph_style(n)):continue
        t=text(n).strip(); cap=CAP.fullmatch(t)
        if bibliography_heading(visible_text(n)) and ' '.join(t.casefold().split()).rstrip('.:') not in {'список литературы', 'нормативные источники', 'список использованных источников'}:
            if replace_heading_label(n,'Список литературы'):
                t=text(n).strip();changes.append('bibliography_heading_canonicalized')
            else:pkg.warnings.append('complex_bibliography_heading_preserved')
        if cap and simple(n) and not figure_prose(t):
            table=cap[1].casefold().startswith('табл'); before=adjacent(n,-1);after=adjacent(n,1)
            pred=lambda x: x is not None and x.localName=='tbl' if table else picture(x)
            # Prefer the correct side; move only if opposite neighbour is uniquely suitable.
            good=after if table else before; bad=before if table else after
            # Detached caption across one explanatory paragraph: only use a unique
            # candidate, with no intervening heading, formula, or other caption.
            if not pred(good) and not pred(bad):
                near=good
                if near is not None and near.localName=='p' and not CAP.fullmatch(text(near).strip()) and not near.getElementsByTagNameNS(M,'oMath') and classify(near,roles)[0]=='paragraph':
                    farther=adjacent(near,1 if table else -1)
                    if pred(farther):good=farther
            if pred(good) or pred(bad):
                label=('Таблица' if table else 'Рисунок')+' '+cap[2]
                title=sentence_case(cap[3].strip());title=title[:1].upper()+title[1:]
                # Preserve the original scientific indices and run boundaries.
                # A caption with them must not be reconstructed from flat text.
                if n.getElementsByTagNameNS(W,'vertAlign'):
                    from .references import replace_range
                    raw=text(n);match=CAP.fullmatch(raw)
                    if not match or not replace_range(n,0,match.start(3),[text_run(n,label+(' – ' if match[3].strip() else ''))]):
                        pkg.warnings.append('complex_caption_preserved');continue
                else:
                    replace(n,label+(' – '+title if title else ''))
                target=good if pred(good) else bad
                if target is not (after if table else before):
                    # If the caption was forced onto a separate page, that
                    # standalone break becomes redundant when it moves.
                    old=n.previousSibling
                    while old is not None and old.nodeType!=old.ELEMENT_NODE:old=old.previousSibling
                    if old is not None and empty(old) and any(value(b,'type')=='page' for b in old.getElementsByTagNameNS(W,'br')):
                        body.removeChild(old)
                    body.insertBefore(n,target if table else target.nextSibling)
                changes.append('caption_canonicalized')
            continue
        # Number labels attached to native display math, not ordinary inline formulae.
        if n.getElementsByTagNameNS(M,'oMath') and (label := EQ.fullmatch(t) or dash_label(n,t)) and all(c.namespaceURI==M or c.localName=='pPr' or (c.localName=='r' and all(r.localName in {'rPr','t','tab'} for r in children(c))) for c in children(n)):
            number=label[1];replace(n,'('+number+')');changes.append('equation_label_canonicalized');continue
        role,level,_=classify(n,roles); h=HEAD.fullmatch(t)
        if not h and simple(n) and (t.isupper() or t.islower()) and role in {'heading','unnumbered_heading','appendix','unnumbered_subheading'}:
            label=sentence_case(t)
            if role=='appendix':label=re.sub(r'([а-яa-z])$',lambda m:m[1].upper(),label) if ' ' in label else label
            if label!=t:replace(n,label);changes.append('heading_case_normalized')
        if h and simple(n) and role == 'heading':
            label=sentence_case(h[2])
            canonical=h[1].strip()+'. '+label
            if canonical!=t:replace(n,canonical);changes.append('heading_canonicalized')
            ensure(ensure(n,'pPr'),'outlineLvl',{'val':h[1].count('.')})
    # Remove redundant standalone manual page breaks immediately before a known heading / TOC.
    for n in list(children(body,W,'p')):
        if n in front or not empty(n) or not any(value(b,'type')=='page' for b in n.getElementsByTagNameNS(W,'br')):continue
        nxt=adjacent(n,1)
        if nxt is not None and nxt.localName=='p' and (classify(nxt,roles)[0] in {'heading','unnumbered_heading','appendix','toc'}):
            body.removeChild(n);changes.append('redundant_page_break_removed')
    # Remove standalone hard breaks introduced by detached captions, or in front of
    # a continuous section boundary. The layout engine supplies the actual breaks.
    for n in list(children(body,W,'p')):
        if n in front or not empty(n) or not any(value(b,'type')=='page' for b in n.getElementsByTagNameNS(W,'br')):continue
        a=adjacent(n,-1);b=adjacent(n,1)
        if (a is not None and (picture(a) or CAP.fullmatch(text(a).strip()))) or (b is not None and (picture(b) or CAP.fullmatch(text(b).strip()) or b.getElementsByTagNameNS(W,'sectPr'))):
            body.removeChild(n);changes.append('object_break_removed')
    save(pkg,pkg.main,doc);return changes


def _inline_crop_shift(pkg,p):
    # Only an isolated, known-size inline graphic may set the baseline of
    # its existing neighbouring prose. Neither the name nor JSON suffices.
    import json
    from .opc import A,REL
    marks=p.getElementsByTagNameNS(WP,'docPr')
    if not 1<=len(marks)<=3 or any(m.getAttribute('name')!='PDF inline formula' for m in marks):return
    if not text(p).strip() or any(n.namespaceURI!=W or n.localName not in ('pPr','r') for n in children(p)):return
    shifts=set()
    for run in children(p,W,'r'):
        drawing=first(run,W,'drawing')
        if not drawing:
            if not first(run,W,'t') or any(n.namespaceURI!=W or n.localName not in ('rPr','t') for n in children(run)):return
            rp=first(run,W,'rPr')
            if not rp or len(children(rp,W,'position'))!=1:return
            shifts.add(value(first(rp,W,'position')))
            continue
        if any(n.namespaceURI!=W or n.localName not in ('rPr','drawing') for n in children(run)):return
        inline=first(drawing,WP,'inline')
        if len(children(run,W,'drawing'))!=1 or not inline or children(drawing)!=[inline]:return
        mark=first(inline,WP,'docPr');extent=first(inline,WP,'extent')
        if not mark or not extent:return
        blips=inline.getElementsByTagNameNS(A,'blip')
        if len(blips)!=1 or blips[0].getAttributeNS(REL.rstrip('/'),'link'):return
        target=pkg.rels.get(pkg.main,{}).get(blips[0].getAttributeNS(REL.rstrip('/'),'embed'))
        if not target or target[0]!=REL+'image' or target[2] or target[1] not in pkg.parts:return
        try:
            meta=json.loads(mark.getAttribute('descr'))
            x,y,u,v=meta['bbox'];base=meta['baseline']
            if not all(type(a) in (float,int) and 0<=a<=20000 for a in (x,y,u,v,base)):return
            if (not 6<=u-x<=40 or not 10<=v-y<=26 or not y+3<base<v or v-base>8 or
                    abs(int(extent.getAttribute('cx'))-(u-x)*12700)>1 or
                    abs(int(extent.getAttribute('cy'))-(v-y)*12700)>1):return
            shift=round((v-base)*2)
            if not 1<=shift<=16:return
            shifts.add(str(shift))
        except (TypeError,KeyError,ValueError,RecursionError):return
    if len(shifts)==1:return shifts.pop()


def direct_run_format(rp, profile, bold=False):
    remove(rp,'rStyle','highlight','shd','bdr','caps','smallCaps','strike','dstrike','outline','shadow','emboss','imprint','effect','w','spacing','position','fitText','kern')
    formatting(rp,profile['font'],profile['font_half_points'])
    for k,v in [('b',int(bold)),('bCs',int(bold)),('i',0),('iCs',0),('u','none'),('caps',0),('smallCaps',0),('strike',0),('dstrike',0)]:ensure(rp,k,{'val':v})
    ensure(rp,'highlight',{'val':'none'})


def _format_decimal_markers(pkg, profile, body, front):
    """Style only explicit, single-level decimal markers used solely by body lists."""
    from .word import numbered_paragraph_styles, rel_part
    part = rel_part(pkg, 'numbering')
    if not part:
        return
    doc = pkg.dom(part)
    root = doc.documentElement
    levels = {}
    for abstract in children(root, W, 'abstractNum'):
        items = children(abstract, W, 'lvl')
        if len(items) != 1 or any(first(abstract, W, tag) for tag in ('styleLink', 'numStyleLink')):
            continue
        level = items[0]
        rp = first(level, W, 'rPr')
        if (rp is not None and value(level, 'ilvl') == '0'
                and value(first(level, W, 'numFmt')) == 'decimal'
                and value(first(level, W, 'lvlText')) in ('%1.', '%1)', '%1')
                and any(first(rp, W, key) for key in ('rFonts', 'sz', 'szCs', 'color'))):
            levels[value(abstract, 'abstractNumId')] = rp
    if not levels:
        return
    instances = {}
    for num in children(root, W, 'num'):
        key = value(first(num, W, 'abstractNumId'))
        if key in levels:
            instances.setdefault(key, []).append(num)
    styles = numbered_paragraph_styles(pkg)
    active, blocked = set(), set()

    def collect(paragraphs, allowed):
        for para in paragraphs:
            direct = first(first(first(para, W, 'pPr'), W, 'numPr'), W, 'numId')
            if direct is not None:
                blocked.add(value(direct).lstrip('0'))
            elif (num := styles.get(paragraph_style(para))):
                ordinary = para.parentNode.localName in ('body', 'tc')
                (active if allowed and ordinary else blocked).add(num)

    for block in children(body):
        if block.namespaceURI == W and block.localName == 'p':
            collect([block], block not in front)
        collect(block.getElementsByTagNameNS(W, 'p'), block not in front and block.localName == 'tbl')
    if not active:
        return
    # Never restyle a definition shared with a header, note or other story.
    for path in pkg.parts:
        if pkg.content_type(path).endswith(('.header+xml', '.footer+xml', '.footnotes+xml',
                                             '.endnotes+xml', '.comments+xml')):
            collect(pkg.dom(path).getElementsByTagNameNS(W, 'p'), False)
    exclusive = active - blocked
    for key, nums in instances.items():
        if (len(nums) == 1 and not first(nums[0], W, 'lvlOverride')
                and value(nums[0], 'numId') in exclusive):
            formatting(levels[key], profile['font'], profile['font_half_points'])
            save(pkg, part, doc)


def visual_contract(pkg,profile):
    """Explicit formatting overrides inherited/direct decoration; keep mathematical indices."""
    from .styles import add_tab
    from .analyze import named_roles
    doc=pkg.document;body=first(doc.documentElement,W,'body');front=protected_front(body);cover=find_cover(body)
    if cover:front.update(children(body)[:cover[0]+1])
    _format_decimal_markers(pkg, profile, body, front)
    roles=named_roles(pkg)
    # Word localizes TOC names and can serialize their style IDs as numbers.
    # Do not let the prose pass apply a first-line indent to those rows.
    from .word import rel_part
    part=rel_part(pkg,'styles')
    toc_aliases={value(n,'styleId') for n in children(pkg.dom(part).documentElement,W,'style')
                 if value(n,'type')=='paragraph' and re.fullmatch(
                     r'(?:fkgost – )?(?:Содержание|TOC) ?[1-9]',
                     value(first(n,W,'name')),re.I)} if part else set()
    def run_format(rp,bold=False):
        direct_run_format(rp,profile,bold)
    # Delete purely decorative filler only where a new-page heading already supplies the break.
    for n in list(children(body,W,'p')):
        if n in front or not empty(n):continue
        nxt=adjacent(n,1)
        if nxt is not None and nxt.localName=='p' and value(first(first(nxt,W,'pPr'),W,'pageBreakBefore'))=='1':body.removeChild(n)
    # Body notes keep their source position even when adjacent to an updated
    # TOC. A visual layout rule must never move them across a body heading.
    in_people=False
    for block in children(body):
        if block in front:
            # Keep complex institutional forms, signatures and embedded objects intact.
            # Simple cover paragraphs may still have imported run-level decoration.
            if cover and not protected_front(body) and block.localName=='p' and text(block).strip():
                pp=ensure(block,'pPr'); role=paragraph_style(block); t=text(block).strip()
                is_person=bool(re.match(r'^(?:выполнил[аи]?|проверил[аи]?|студент(?:ка)?(?:\s+группы)?)\b',t,re.I))
                if is_person or re.match(r'^исполнитель\b',t,re.I):in_people=True
                if in_people and block is not cover[1]:ensure(pp,'jc',{'val':'right'})
                else:ensure(pp,'jc',{'val':'center'})
                ensure(pp,'ind',{'left':0,'right':0,'firstLine':0})
                if re.match(r'^(?:расч[её]тно[-–]графическая работа|отч[её]т\s+по\s+)',t,re.I):
                    role='FKTitleWork'
                    ensure(pp,'spacing',{'before':1300,'after':0,'line':360,'lineRule':'auto'})
                if is_person and re.match(r'^выполнил|^проверила.*исполнитель',t,re.I):
                    ensure(pp,'spacing',{'before':800,'after':0,'line':360,'lineRule':'auto'})
                # Explicit cover style, not the incoming random alignment.
                if t.startswith('МИНИСТЕРСТВО НАУКИ') or t=='РОССИЙСКОЙ ФЕДЕРАЦИИ':
                    ensure(pp,'spacing',{'before':0,'after':0,'line':360,'lineRule':'auto'})

                for run in block.getElementsByTagNameNS(W,'r'):
                    if not run.getElementsByTagNameNS(W,'drawing'):run_format(ensure(run,'rPr'),role.endswith('FKTitleWork'))
            continue
        for p in ([block] if block.localName=='p' else list(block.getElementsByTagNameNS(W,'p'))):
            style=paragraph_style(p);t=text(p); pp=ensure(p,'pPr');cell=block.localName=='tbl';cap=None if figure_prose(t) else CAP.fullmatch(t.strip()); cont=bool(re.match(r'^Продолжение таблицы\s+',t,re.I)); fig=picture(p)
            # A numbered list item can itself be an explicit table caption.
            # Keep its original ordinal and title; never promote ordinary prose.
            ordered_prefix = None
            if not cell and not cap and re.fullmatch(r'(?:FK_)*FKTableCaption', style):
                label = re.match(r'^\s*\d+\.\s+(Таблица\s+'+LITERAL_ID+r')(?=\s+[–—-]\s+\S)', t, re.I)
                next_block = p.nextSibling
                while next_block is not None and next_block.nodeType != next_block.ELEMENT_NODE:
                    next_block = next_block.nextSibling
                if label and next_block is not None and (next_block.namespaceURI, next_block.localName) == (W,'tbl'):
                    cap = CAP.fullmatch(t[label.start(1):].strip())
                    ordered_prefix = label
            toc=style in toc_aliases or bool(re.search(r'TOC[1-9]$',style)); header=style.endswith('FKTOCHeader'); heading=style in roles and not toc and not header
            eq=bool(p.getElementsByTagNameNS(M,'oMath')) and bool(EQ.fullmatch(t.strip()))
            remove(pp,'shd','pBdr','mirrorIndents','contextualSpacing')
            ensure(pp,'snapToGrid',{'val':0});ensure(pp,'adjustRightInd',{'val':0})
            if cell or cap or cont or fig or eq:
                remove(pp,'ind');ensure(pp,'ind',{'left':0,'right':0,'firstLine':0})
                ensure(pp,'spacing',{'before':0,'after':0,'line':240,'lineRule':'auto','beforeAutospacing':0,'afterAutospacing':0})
                ensure(pp,'jc',{'val':'left' if eq or cont or (cap and cap[1].casefold().startswith('табл')) else 'center'})
                if cell or fig or eq:ensure(pp,'pageBreakBefore',{'val':0})
            if eq:
                remove(pp,'tabs');add_tab(pp,profile['object_width_twips']//2,'center');add_tab(pp,profile['object_width_twips'],'right')
                # Reuse our exact tab runs in place. Removing only the tab
                # left an extra empty formatted run on every repeat. Never
                # delete pre-existing empty runs, field marks or bookmarks.
                math=first(p,M,'oMath')
                left=math.previousSibling if math is not None else None
                right=math.nextSibling if math is not None else None
                tab=element(p,'r');tab.appendChild(element(tab,'tab'))
                plain=tab.toxml()
                run_format(ensure(tab,'rPr'))
                known=(plain,tab.toxml())
                kept=[]
                for r in children(p,W,'r'):
                    if (r is left or r is right) and r.toxml() in known:
                        kept.append(r)
                    else:
                        remove(r,'tab')
                if math is not None:
                    for current,anchor in ((left,math),(right,right)):
                        if current not in kept:p.insertBefore(tab.cloneNode(True),anchor)
            if not (cell or cap or cont or fig or eq or heading or toc or header) and not re.search(r'FKTitle|FKBlank|FKBibliography',style):
                remove(pp,'ind');ensure(pp,'ind',{'left':0,'right':0,'firstLine':profile['first_line_twips']});ensure(pp,'jc',{'val':'both'});ensure(pp,'spacing',{'before':0,'after':0,'line':360,'lineRule':'auto','beforeAutospacing':0,'afterAutospacing':0});ensure(pp,'pageBreakBefore',{'val':0})
            if header or t.strip().casefold()=='содержание':
                header=True;ensure(pp,'jc',{'val':'center'});remove(pp,'tabs');ensure(pp,'numPr');ensure(first(pp,W,'numPr'),'numId',{'val':0})
            if bibliography_heading(visible_text(p)) and not cell and not toc:
                ensure(ensure(pp,'numPr'),'numId',{'val':0})
            if style.endswith('FKBibliography'):
                remove(pp,'ind');ensure(pp,'ind',{'left':0,'right':0,'firstLine':profile['first_line_twips']})
            run_format(ensure(pp,'rPr'),heading or header)
            if not cell and not t.strip() and p.getElementsByTagNameNS(W,'sectPr') and not p.getElementsByTagNameNS(W,'drawing'):
                # The required paragraph carrying a section break is not a blank line of text.
                ensure(pp,'spacing',{'before':0,'after':0,'line':40,'lineRule':'exact'})
                ensure(pp,'keepNext',{'val':0})
            if empty(p) and style.endswith('FKBlank') and not cell:
                ensure(pp,'spacing',{'before':0,'after':0,'line':120,'lineRule':'exact'})
                ensure(pp,'keepNext',{'val':0})
            shift=_inline_crop_shift(pkg,p) if not (cell or cap or cont or fig or eq or heading or toc or header) else None
            offset=0
            # Caption label only: previous pass already splits runs; detect prefix length.
            prefix=ordered_prefix or re.match(r'^\s*(?:Таблица|Рисунок|Продолжение таблицы)\s+'+LITERAL_ID,t,re.I)
            for run in p.getElementsByTagNameNS(W,'r'):
                # Native OMML's internal Word runs, if any, are protected.
                ancestor=run.parentNode;inside=False
                while ancestor is not None and ancestor is not p:
                    if ancestor.namespaceURI==M:inside=True;break
                    ancestor=ancestor.parentNode
                if inside:continue
                content=text(run); bold=heading or header or bool((cap or cont) and prefix and offset<=prefix.end() and offset+len(content)<=prefix.end());offset+=len(content)
                run_format(ensure(run,'rPr'),bold)
                if shift and content:ensure(ensure(run,'rPr'),'position',{'val':shift})
        if block.localName=='tbl':
            for cell in block.getElementsByTagNameNS(W,'tc'):
                ps=children(cell,W,'p')
                if any(not empty(x) for x in ps):
                    for x in ps:
                        if empty(x):cell.removeChild(x)
            for n in block.getElementsByTagNameNS(W,'shd'):
                for a in list(n.attributes.values()):n.removeAttributeNode(a)
                from .word import attr
                attr(n,'val','clear');attr(n,'fill','FFFFFF')
    save(pkg,pkg.main,doc)
