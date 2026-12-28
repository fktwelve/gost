"""Independent, read-only comparison of input and output OPC packages.

This module accepts no formatter-generated expected text or table plan. It
reports ambiguous semantic changes separately from exact object loss. It does
not certify rendered layout, including page numbers and repeated headers.
"""
from collections import Counter
from decimal import Decimal, InvalidOperation
import hashlib
import re
from .opc import Package, W, M, A, C, REL, children, first
from .analyze import visible_text, paragraph_style
from .integrity import fingerprint, chart_styling
from .fields import has_field, field_instructions
from .word import value

NUM = re.compile(r'^[+-]?\d+(?:[,.]\d+)?(?:[eE][+-]?\d+)?$')
PREFIX = re.compile(r'^\s*(?:\d+(?:\.\d+)*[.)]?|\[\d+\])\s+')
CAP = re.compile(r'^\s*(?:табл(?:ица)?\.?|рис(?:унок)?\.?)\s*№?\s*(?:[а-яa-z]\.)?\d+\s*[.\-–—:]?\s*', re.I)
CONT = re.compile(r'^\s*продолжение таблицы\s+', re.I)
TABLE_ID = r'((?:[А-ЯЁA-Z]\.)?\d+(?:[.-]\d+)*)'
CONT_ID = re.compile(r'^\s*продолжение таблицы\s+(?:№\s*)?'+TABLE_ID+r'\.?\s*$',re.I)
TABLE_CAP_ID = re.compile(r'^\s*табл(?:ица)?\.?\s*(?:№\s*)?'+TABLE_ID+r'(?![\w\d])',re.I)
MANUAL = re.compile(r'^(.+?)(?:[.\u2026 ]{3,}|\t+)\d+\s*$', re.S)
FORMULA_LABEL = re.compile(r'^(?:(?:форм\.|формула|№)\s*)?(?:\((\d+)\)|\[(\d+)\]|(\d+)[.)]?|—\s+(\d{1,5}))$',re.I)
HEADING_LABEL = re.compile(r'^(\d{1,3}(?:\.\d{1,3})*)(?:[.)])?\s+(\S.*)$')

def norm(s):
    return ' '.join(s.casefold().split())

def heading_key(s):
    # Audit-approved exact label equivalence, separate from formatter logic.
    v = norm(s).rstrip('.:')
    if re.fullmatch(r'(?:\d{1,3}[.)]?\s+)?(?:список (?:литературы|(?:использованной|используемой) литературы|(?:использованных |используемых )?источников(?: и литературы)?|нормативных документов)|библиографический список|(?:использованная )?литература|(?:использованные )?источники)',v):
        return 'список литературы'
    return norm(s)


def cell_value(s):
    s = ' '.join(s.split())
    if NUM.fullmatch(s):
        sign = s[0] if s[0] in '+-' else ''
        integer = re.match(r'\d+', s.lstrip('+-'))[0]
        # A padded identifier must not be accepted as the shorter number.
        # Numeric comparison otherwise permits a decimal separator or trailing
        # fractional zero to change, but not a literal sign.
        if len(integer) > 1 and integer.startswith('0'):
            return ('text', s)
        try: return ('number', sign, Decimal(s.replace(',', '.')))
        except InvalidOperation: pass
    return ('text', s)

def body(pkg): return first(pkg.document.documentElement, W, 'body')

def rows(table):
    return [tuple((tuple(cell_value(visible_text(p)) for p in children(c,W,'p') if visible_text(p).strip()),
                   tuple((k,value(first(first(c,W,'tcPr'),W,k))) for k in ('gridSpan','vMerge','hMerge') if first(first(c,W,'tcPr'),W,k) is not None))
                  for c in children(r,W,'tc')) for r in children(table,W,'tr')]

def tables(pkg,verified_markers=None, *, omit_proven_padding=False):
    """Merge only explicit adjacent continuations with identical marked headers.
    Retain nested tables separately; no global deduplication of rows."""
    groups=[]; last=None; caption=''; caption_index=None
    for i,n in enumerate(children(body(pkg))):
        if n.localName=='p':
            label=visible_text(n).strip()
            fields_present=bool(n.getElementsByTagNameNS(W,'fldChar') or n.getElementsByTagNameNS(W,'fldSimple'))
            instructions=field_instructions(n) if fields_present else []
            known_caption_fields=(paragraph_style(n).endswith('FKTableCaption') and bool(instructions)
                and (CONT_ID.fullmatch(label) or TABLE_CAP_ID.match(label))
                and all(re.fullmatch(r'(?:SEQ\s+FKTable(?:App\d+)?(?:\s+\\\*\s+ARABIC)?|REF\s+fk_FKTable(?:App\d+)?_\d+(?:\s+\\[hn])?)',s.strip(),re.I)
                        for s in instructions))
            if any(n.getElementsByTagNameNS(W,k) for k in ('sectPr','drawing','object')) or n.getElementsByTagNameNS(M,'oMath') or (fields_present and not known_caption_fields):
                last=None;caption='';caption_index=None
            elif label:
                caption=label;caption_index=i
                if not CONT_ID.fullmatch(caption):last=None
            continue
        if n.localName!='tbl':
            last=None; continue
        table=n
        if omit_proven_padding and any(first(first(r,W,'trPr'),W,'gridAfter') is not None
                                       for r in children(n,W,'tr')):
            from .objects import trim_invisible_right_grid
            candidate=n.cloneNode(True)
            if trim_invisible_right_grid(candidate, proven=True):
                table=candidate
        rr=rows(table); head=[]
        for r, signature in zip(children(n,W,'tr'),rr):
            h=first(first(r,W,'trPr'),W,'tblHeader')
            if h is None or value(h) in ('0','false','off'): break
            head.append(signature)
        continuation=CONT_ID.fullmatch(caption)
        if last is not None and continuation and continuation[1].casefold()==last[2] and head and head==last[1] and rr[:len(head)]==head:
            last[0].extend(rr[len(head):])
            if verified_markers is not None and caption_index is not None:verified_markers.add(caption_index)
        else:
            match=TABLE_CAP_ID.match(caption)
            last=[list(rr),head,match[1].casefold() if match else None]; groups.append(last)
        caption='';caption_index=None
        for t in n.getElementsByTagNameNS(W,'tbl'):
            groups.append([rows(t),[],None])
    return [g[0] for g in groups]

def _literal_plain_rows(table):
    """Only rectangular, text-only rows. No inferred or discarded header."""
    def only(node, names):
        return all(c.namespaceURI == W and c.localName in names for c in children(node))
    grid = first(table,W,'tblGrid')
    if not only(table, {'tblPr','tblGrid','tr'}) or grid is None or not only(grid, {'gridCol'}):
        return None
    cols = len(children(grid,W,'gridCol'))
    if not cols or any(table.getElementsByTagNameNS(W, name) for name in (
            'tblHeader','gridBefore','gridAfter','vMerge','hMerge','gridSpan','sectPr',
            'vanish','webHidden','ins','del','moveFrom','moveTo')):
        return None
    out=[]
    for tr in children(table,W,'tr'):
        cells=children(tr,W,'tc')
        if not only(tr, {'trPr','tc'}) or len(cells)!=cols:
            return None
        row=[]
        for cell in cells:
            ps=children(cell,W,'p')
            if not ps or not only(cell, {'tcPr','p'}):
                return None
            if any(not only(p, {'pPr','r'}) or
                   any(not only(run, {'rPr','t'}) for run in children(p,W,'r')) for p in ps):
                return None
            row.append(tuple(visible_text(p) for p in ps))
        out.append(tuple(row))
    return out


def _headerless_proof(a, b, old, new):
    """Prove subdivisions from the actual original, not labels or a formatter plan.

    Every output table is consumed once, in order, at the exact original row
    boundaries. Do not mix this proof with nested tables or header removal.
    """
    left, right = children(body(a)), children(body(b))
    src=[i for i,n in enumerate(left) if (n.namespaceURI,n.localName)==(W,'tbl')]
    dst=[i for i,n in enumerate(right) if (n.namespaceURI,n.localName)==(W,'tbl')]
    if len(new)<=len(old) or len(src)!=len(old) or len(dst)!=len(new):
        return None
    if any(len(pkg.document.getElementsByTagNameNS(W,'tbl'))!=count
           for pkg,count in ((a,len(src)),(b,len(dst)))):
        return None
    source_ids=Counter()
    for i in src:
        if i and left[i-1].localName=='p':
            match=TABLE_CAP_ID.match(visible_text(left[i-1]))
            if match:source_ids[match[1].casefold()]+=1
    proven=set(); grouped=[]; j=0
    for i, original in zip(src,old):
        if j>=len(new):return None
        if new[j]==original:
            grouped.append(new[j]);j+=1;continue
        pos=dst[j]
        if not i or not pos or not 0<len(new[j])<len(original):return None
        cap, target = left[i-1],right[pos-1]
        if any((n.namespaceURI,n.localName)!=(W,'p') for n in (cap,target)):return None
        label=visible_text(cap).strip()
        match=TABLE_CAP_ID.match(label)
        if (not match or source_ids[match[1].casefold()]!=1 or not CAP.sub('',label,count=1).strip()
                or visible_text(target).strip()!=label or not paragraph_style(target).endswith('FKTableCaption')
                or any(not re.fullmatch(r'SEQ\s+FKTable(?:App\d+)?(?:\s+\\\*\s+ARABIC)?',code.strip(),re.I)
                       for code in field_instructions(target))):
            return None
        source_rows=_literal_plain_rows(left[i])
        if not source_rows or len(source_rows)!=len(original):return None
        actual=[]; grid=first(right[pos],W,'tblGrid'); props=first(right[pos],W,'tblPr')
        if grid is None or props is None:return None
        while len(actual)<len(original):
            if j>=len(new) or len(new[j])<2:return None
            k=dst[j]
            if actual:
                # One empty inter-table gap, then one unambiguous layout marker.
                if k-dst[j-1]!=3:return None
                gap, marker=right[k-2:k]
                if any((n.namespaceURI,n.localName)!=(W,'p') for n in (gap,marker)):return None
                if any(n.getElementsByTagNameNS(W,tag) for n in (gap,marker)
                       for tag in ('sectPr','vanish','webHidden','ins','del','moveFrom','moveTo')):return None
                if any((n.namespaceURI,n.localName)!=(W,'pPr') for n in children(gap)):return None
                pp=first(marker,W,'pPr')
                runs=children(marker,W,'r')
                if (not paragraph_style(marker).endswith('FKTableCaption')
                        or any(value(first(pp,W,tag)) not in ('1','on','true') for tag in ('pageBreakBefore','keepNext'))
                        or len(children(marker))!=2 or len(runs)!=1
                        or any(n.namespaceURI!=W or n.localName not in ('rPr','t') for n in children(runs[0]))
                        or len(children(runs[0],W,'t'))!=1
                        or visible_text(marker)!='Продолжение таблицы '+match[1]):
                    return None
                if any(first(right[k],W,tag) is None or fingerprint(first(right[k],W,tag))!=fingerprint(node)
                       for tag,node in [('tblGrid',grid),('tblPr',props)]):return None
                proven.add(k-1)
            part=_literal_plain_rows(right[k])
            start=len(actual);end=start+len(new[j])
            if not part or part!=source_rows[start:end] or new[j]!=original[start:end]:
                return None
            actual.extend(new[j]);j+=1
        grouped.append(actual)
    return (grouped,proven) if proven and j==len(new) and grouped==old else None


def paragraphs(pkg,verified_markers=None):
    result=[]
    blocks=children(body(pkg))
    if verified_markers is None:
        verified_markers=set()
        tables(pkg,verified_markers)
    excluded=set(); manual_bibliography_rows={}
    # Independently identify a contiguous manual TOC only if ALL rows have
    # unique, ordered matching labels later in the source. Full numbered
    # labels disambiguate identical section names. Do not ignore a lone line.
    header_ids=set(contents_inventory(pkg)[0])
    for i,n in enumerate(blocks):
        if n.localName!='p' or i not in header_ids:continue
        entries=[]
        for j,m in enumerate(blocks[i+1:],i+1):
            if m.localName!='p':break
            if not visible_text(m).strip() and not m.getElementsByTagNameNS(W,'drawing') and not m.getElementsByTagNameNS(M,'oMath'):continue
            hit=MANUAL.fullmatch(visible_text(m).strip())
            if not hit:break
            entries.append((j,hit[1]))
        if len(entries)<2:continue
        for j,label in entries:
            if heading_key(label)=='список литературы':
                row=visible_text(blocks[j]).strip(); page=re.search(r'(\d+)\s*$',row)
                if page:manual_bibliography_rows[j]='список литературы .... '+page[1]
        later=[(j,visible_text(m)) for j,m in enumerate(blocks[entries[-1][0]+1:],entries[-1][0]+1) if m.localName=='p']
        matched=[]
        for j,label in entries:
            cand=[k for k,t in later if heading_key(t)==heading_key(label)]
            if len(cand)!=1:
                # Never exempt a conflicting numbered source row from the
                # text audit merely because its unnumbered title matches.
                left=HEADING_LABEL.fullmatch(label.strip())
                cand=[]
                for k,t in later:
                    right=HEADING_LABEL.fullmatch(t.strip())
                    if left and (not right or left[1]!=right[1]) and heading_key(label)!='список литературы':continue
                    if heading_key(PREFIX.sub('',t))==heading_key(PREFIX.sub('',label)):cand.append(k)
            if len(cand)!=1:break
            matched.append(cand[0])
        if len(matched)==len(entries) and sorted(set(matched))==matched:excluded.update(j for j,_ in entries)
    bibliography_index=None
    for i,n in enumerate(blocks):
        if n.localName!='p':
            bibliography_index=None
            continue
        s=visible_text(n).strip(); style=paragraph_style(n)
        if not s or i in excluded or i in header_ids: continue
        if norm(s) in ('содержание','содержание стр.','содержаниестр.'):continue
        if has_field(n,'TOC') or (has_field(n,'PAGEREF') and any(value(h,'anchor').startswith(('fk_toc_','_Toc')) for h in n.getElementsByTagNameNS(W,'hyperlink'))):
            continue
        if i in verified_markers: continue
        if i in manual_bibliography_rows:
            result.append((i,manual_bibliography_rows[i]));continue
        if n.getElementsByTagNameNS(M,'oMath') and FORMULA_LABEL.fullmatch(s): continue
        if CAP.match(s): s=CAP.sub('',s,count=1)
        # Only a sequential literal reference number is layout metadata.
        # Preserve unexpected numbers and leave bibliography at the first other heading.
        if heading_key(s)=='список литературы':
            bibliography_index=0
        elif bibliography_index is not None:
            if re.match(r'^приложение(?:\s|$)',norm(s)) or re.search(r'Heading[1-9]$|FKUnnumbered$|FKAppendix$',style):
                bibliography_index=None
            else:
                m=re.match(r'^\s*(?:(\d{1,3})[.)]|\[(\d{1,3})\])\s+',s)
                if m and int(m[1] or m[2])==bibliography_index+1:
                    bibliography_index+=1
                    s=s[m.end():]
                elif style.endswith('FKBibliography') and value(first(first(first(n,W,'pPr'),W,'numPr'),W,'numId')) not in ('','0'):
                    bibliography_index+=1
                # Unnumbered continuation paragraphs retain their complete
                # text and do not consume a bibliography entry number.
        # numPr is generated list numbering, not proof that the literal
        # leading digits are a redundant prefix. In an ordinary numbered
        # list, a value such as "4217 измерений" is still source data.
        # Sequential bibliography labels were handled above. A real heading
        # may have a short chapter prefix; do not strip large plain numbers.
        pp=first(n,W,'pPr')
        heading=(value(first(pp,W,'outlineLvl')) in set(map(str,range(9))) or bool(re.search(r'Heading[1-9]$|FKUnnumbered$|FKAppendix$',style)))
        if heading and not MANUAL.fullmatch(s):
            s=re.sub(r'^\s*(?:\d{1,2}(?:\.\d{1,3})*[.)]?|\[\d{1,3}\])\s+', '', s, count=1)
        s=heading_key(s)
        if s: result.append((i,s))
    return result

def contents_inventory(pkg, *, stable_errors=False):
    """Independent checks of the physical TOC region and its actual link targets."""
    nodes=children(body(pkg));headers=[];manual=[];field_rows=[];bad_links=[]
    bookmark_nodes={}
    for marker in pkg.document.getElementsByTagNameNS(W,'bookmarkStart'):
        bookmark_nodes.setdefault(value(marker,'name'),[]).append(marker.parentNode)
    for i,n in enumerate(nodes):
        if n.localName!='p':continue
        s=norm(visible_text(n));is_header=bool(re.fullmatch(r'(?:содержание|оглавление)(?:\s*стр\.?)?',s.rstrip('.:')))
        # Contextual misspelling: only near the beginning and followed by leader rows.
        if not is_header and i<100 and len(s)==len('содержание') and sum(a!=b for a,b in zip(s,'содержание'))<=1:
            nearby=[visible_text(x).strip() for x in nodes[i+1:i+7] if x.localName=='p'];is_header=sum(bool(MANUAL.fullmatch(t)) for t in nearby)>=2
        if is_header:headers.append(i)
        if has_field(n,'TOC'):field_rows.append(i)
        if has_field(n,'PAGEREF') or re.fullmatch(r'(?:FK_)*TOC[1-9]',paragraph_style(n),re.I):
            # The link and the page field must identify the same destination.
            # A syntactically valid bookmark alone does not prove correctness.
            fields=set()
            for code in field_instructions(n):
                hit=re.match(r'^\s*PAGEREF\s+(?:"([^"\s]+)"|([^\s]+))',code,re.I)
                if hit:fields.add(hit[1] or hit[2])
            links=[h for h in n.getElementsByTagNameNS(W,'hyperlink')
                   if value(h,'anchor').startswith(('fk_toc_','_Toc'))]
            names={value(h,'anchor') for h in links}
            invalid=bool(links and fields and names!=fields)
            # A row has one destination, even when Word stores the label and
            # page number in separate hyperlinks.
            invalid |= len(names)>1
            for link in links:
                name=value(link,'anchor'); targets=bookmark_nodes.get(name,[])
                if len(targets)!=1:
                    invalid=True;continue
                target=targets[0]; label=visible_text(link).strip(); actual=visible_text(target).strip()
                if target.localName!='p' or MANUAL.fullmatch(actual):invalid=True;continue
                if name.startswith('fk_toc_') and label and not label.isdecimal():
                    # Our generated link contains just the heading label. A
                    # live Word counter may add a prefix not stored in w:t.
                    # Never equate contradictory *literal* prefixes.
                    left,right=HEADING_LABEL.fullmatch(label),HEADING_LABEL.fullmatch(actual)
                    if heading_key(label)==heading_key(actual):continue
                    if left and not right and heading_key(left[2])==heading_key(actual):continue
                    invalid=True
            if invalid:
                if stable_errors:
                    # Moving an unchanged bad row by editing unrelated cover
                    # spacing must not be reported as a new corrupt link.
                    # Compare the source label, instruction and destinations,
                    # not a page number cache or document block offsets.
                    bad_links.append((tuple(sorted(fields)), tuple(
                        (value(h, 'anchor'), norm(visible_text(h)), tuple(
                            norm(visible_text(target))
                            for target in bookmark_nodes.get(value(h, 'anchor'), ())))
                        for h in links)))
                else:
                    bad_links.append(i)
    for i in headers:
        count=0
        for n in nodes[i+1:]:
            if n.localName!='p' or n.getElementsByTagNameNS(W,'drawing'):break
            if not norm(visible_text(n)):continue
            if MANUAL.fullmatch(visible_text(n).strip()) and not has_field(n,'PAGEREF'):count+=1
            else:break
        if count>=2:manual.append(i)
    return headers,manual,field_rows,bad_links

def drawing_ids(pkg):
    result=[]
    for d in pkg.document.getElementsByTagNameNS(W,'drawing'):
        ids=[]
        for n in d.getElementsByTagName('*'):
            for a in n.attributes.values():
                if a.namespaceURI==REL[:-1] and a.localName in ('embed','link','id'):
                    r=pkg.rels.get(pkg.main,{}).get(a.value)
                    ids.append((r[0],r[1],r[2],hashlib.sha256(pkg.parts[r[1]]).hexdigest() if not r[2] and r[1] in pkg.parts and '/media/' in r[1] else '') if r else ('unresolved',a.value))
        result.append(tuple(ids))
    return result

def external_hyperlinks(pkg):
    """Independent inventory of live external links in the main document.

    Compare destinations, not relationship IDs (which may be regenerated).
    Keep the displayed text and occurrence count, not just unique URLs.
    No URL or source text is emitted in audit diagnostics.
    """
    result=Counter()
    rels=pkg.rels.get(pkg.main,{})
    for link in pkg.document.getElementsByTagNameNS(W,'hyperlink'):
        ident=link.getAttributeNS(REL[:-1],'id')
        if not ident:continue
        rel=rels.get(ident)
        if rel and rel[2]:
            result[(rel[0],rel[1],visible_text(link))]+=1
    return result

def note_inventory(pkg):
    """Track note anchors, protected note XML, and their live relationships."""
    refs = tuple((n.localName, value(n, 'id')) for n in pkg.document.getElementsByTagNameNS(W, '*')
                 if n.localName in {'footnoteReference', 'endnoteReference'})
    content = []
    for relation, part, external in sorted(pkg.rels.get(pkg.main, {}).values()):
        if relation not in {REL+'footnotes', REL+'endnotes'}:
            continue
        if external or part not in pkg.parts:
            content.append((relation, part, external, None))
            continue
        root = pkg.dom(part).documentElement
        live = []
        for node in [root, *root.getElementsByTagName('*')]:
            for attr in node.attributes.values():
                if attr.namespaceURI == REL[:-1]:
                    link = pkg.rels.get(part, {}).get(attr.value)
                    live.append((attr.localName, link))
        content.append((relation, part, external, (fingerprint(root), tuple(live))))
    return refs, content

def scientific_indices(pkg):
    """Direct Word super/subscripts, allowing consecutive runs to be split."""
    inventory = Counter()
    for para in pkg.document.getElementsByTagNameNS(W, 'p'):
        containers = [para, *children(para, W, 'hyperlink')]
        for parent in containers:
            kind, segment = None, ''
            for node in [*children(parent, W), None]:
                if node is not None and node.localName == 'proofErr':
                    continue  # non-rendered spellcheck marker between runs
                align = (value(first(first(node, W, 'rPr'), W, 'vertAlign'))
                         if node is not None and node.localName == 'r' else None)
                if align != kind:
                    if kind in {'superscript', 'subscript'} and segment.strip():
                        inventory[(kind, segment.strip())] += 1
                    kind, segment = align, ''
                if align in {'superscript', 'subscript'}:
                    segment += visible_text(node)
    return inventory

def _index_positions(pkg):
    """Match unchanged paragraph occurrences, not run boundaries or page layout.

    The same text can occur multiple times, even in adjacent cells. Include
    unmarked copies in document order so a script cannot jump to a duplicate.
    Keep table and non-table paragraphs separate. Ignore whitespace and Word
    proofing/run boundaries, but never normalize ² into an ordinary 2.
    """
    groups = {}
    marks = {'superscript': '^', 'subscript': '_'}
    for para in pkg.document.getElementsByTagNameNS(W, 'p'):
        cell = para.parentNode
        while cell is not None and (cell.namespaceURI, cell.localName) != (W, 'tc'):
            cell = cell.parentNode
        text, layout = [], []
        for leaf in para.getElementsByTagNameNS(W, 't'):
            # Descendant text includes hyperlinks in reading order, but a text
            # box can have its own paragraphs. Count those only in their scope.
            owner = leaf.parentNode
            while owner is not para and (owner.namespaceURI, owner.localName) != (W, 'p'):
                owner = owner.parentNode
            if owner is not para:
                continue
            fragment = ''.join(visible_text(leaf).split())
            align = value(first(first(leaf.parentNode, W, 'rPr'), W, 'vertAlign'))
            text.append(fragment)
            layout.append(marks.get(align, '.') * len(fragment))
        key = cell is not None, ''.join(text)
        if key[1]:
            groups.setdefault(key, []).append(''.join(layout))
    return groups


def _index_moved(a, b):
    old, new = _index_positions(a), _index_positions(b)
    # Do not speculate about rewritten captions or generated contents. Global
    # loss, edits and changes of kind are still checked by scientific_indices.
    return any(len(old[k]) == len(new[k]) and old[k] != new[k] for k in old.keys() & new.keys())


def equation_labels(pkg):
    """Audit displayed labels independently of punctuation and OMML runs."""
    labels=[]
    for math in pkg.document.getElementsByTagNameNS(M,'oMath'):
        para=math.parentNode
        while para is not None and (para.namespaceURI,para.localName)!=(W,'p'):
            para=para.parentNode
        m=FORMULA_LABEL.fullmatch(visible_text(para).strip()) if para is not None else None
        labels.append(next((s for s in m.groups() if s is not None),None) if m else None)
    return labels


def duplicate_object_labels(pkg):
    """Count displayed labels, not in-text references or individual OMML runs."""
    figures, equations = Counter(), Counter()
    caption = re.compile(r'^рис(?:унок|\.)\s*№?\s*((?:[А-ЯЁA-Z]\.)?\d+(?:[.-]\d+)*)'
                         r'(?=\s*(?:$|[–—:-]|\.\s))', re.I)
    for p in children(body(pkg), W, 'p'):
        value = visible_text(p).strip()
        if p.getElementsByTagNameNS(M, 'oMath'):
            m = FORMULA_LABEL.fullmatch(value)
            if m:
                equations[next(x for x in m.groups() if x)] += 1
        elif paragraph_style(p).endswith('FKFigureCaption') and (m := caption.match(value)):
            figures[m[1].upper()] += 1
    for kind, counts in (('figure', figures), ('equation', equations)):
        duplicates = [number for number, count in counts.items() if count > 1]
        if duplicates:
            yield 'duplicate_' + kind + '_number', duplicates

def exact_linked_heading_wraps(a, b, pa, pb):
    """Independently prove two visual heading fragments became one.

    Require agreement between both source links, their adjacent source
    paragraphs, the preserved bookmark and a matching output page link.
    Reconcile only the two audited strings, never remove their tokens.
    """
    controls = children(body(a), W, 'sdt')
    if not controls:
        return pa
    original = children(body(a))
    output = children(body(b))
    incoming, outgoing = dict(pa), dict(pb)
    def bookmarks(blocks):
        names = {}
        for i, n in enumerate(blocks):
            if n.localName == 'p':
                for marker in children(n, W, 'bookmarkStart'):
                    names.setdefault(value(marker, 'name'), []).append(i)
        return names
    old, new = bookmarks(original), bookmarks(output)
    emitted = {}
    for row in output:
        if row.localName != 'p' or not has_field(row, 'PAGEREF'):
            continue
        for link in children(row, W, 'hyperlink'):
            name = value(link, 'anchor')
            if name.startswith('fk_toc_') and len(new.get(name, ())) == 1:
                if any(code.strip().split()[:2] == ['PAGEREF', name] for code in field_instructions(row)):
                    emitted[new[name][0]] = norm(visible_text(link))
    joins = {}
    for control in controls:
        if value(first(first(first(control, W, 'sdtPr'), W, 'docPartObj'), W, 'docPartGallery')) != 'Table of Contents':
            continue
        contents = first(control, W, 'sdtContent')
        rows = children(contents) if contents is not None else []
        for left, right in zip(rows, rows[1:]):
            lhs, rhs = children(left, W, 'hyperlink'), children(right, W, 'hyperlink')
            if len(lhs) != 1 or len(rhs) != 1:
                continue
            anchor = value(lhs[0], 'anchor')
            if (not anchor or value(rhs[0], 'anchor') != anchor or len(old.get(anchor, ())) != 1
                    or len(new.get(anchor, ())) != 1 or any(h.hasAttributeNS(REL[:-1], 'id') for h in (lhs[0], rhs[0]))):
                continue
            i, j = old[anchor][0], new[anchor][0]
            suffix = re.fullmatch(r'(.+?)\t+\d+', visible_text(rhs[0]).strip())
            if (not suffix or i+1 not in incoming or i not in incoming or j not in outgoing
                    or any(paragraph_style(n) != 'Heading1' for n in (original[i], original[i+1], output[j]))
                    or first(first(original[i+1], W, 'pPr'), W, 'numPr') is not None):
                continue
            fragments = norm(visible_text(lhs[0])), norm(suffix[1])
            joined = ' '.join(fragments)
            if ((incoming[i], incoming[i+1]) == fragments and outgoing[j] == joined
                    and re.sub(r'^\d+\. ', '', emitted.get(j, '')) == joined):
                joins[i] = joined
    return [(i, joins.get(i, label)) for i, label in pa if i-1 not in joins]


def heading_number_controls(a, b, pa, pb):
    """Reconcile unique, adjoined headings only when the actual label matches.

    Unknown external Word numbering is not considered proof of equivalence.
    """
    aa,bb=children(body(a)),children(body(b))
    sources={}
    targets={}
    numbers={}
    # A separately verified 1), 2), … series under a single assignment and
    # solution heading uses local IDs. Expanding one into N.1 retains that ID.
    headings=[norm(visible_text(n)) if n.localName=='p' else '' for n in aa]
    assignments=[i for i,t in enumerate(headings) if re.fullmatch(r'задание(?:(?:[.:])(?:\s+.*)?)?',t)]
    solutions=[i for i,t in enumerate(headings) if t.rstrip(':.')=='решение']
    local_steps=set()
    if len(assignments)==len(solutions)==1 and assignments[0]<solutions[0]:
        begin=solutions[0]+1
        end=next((i for i in range(begin,len(aa)) if headings[i].rstrip(':.') in {'вывод','выводы','заключение'} or heading_key(headings[i])=='список литературы'),len(aa))
        literal=[(i,m[1]) for i in range(begin,end) if (m:=re.match(r'^(\d{1,2})\)\s+\S',headings[i]))]
        if len(literal)>=2 and [n for _,n in literal]==list(map(str,range(1,len(literal)+1))) and all(y>x+1 and any(headings[j] or aa[j].localName=='tbl' or aa[j].getElementsByTagNameNS(M,'oMath')
            or aa[j].getElementsByTagNameNS(W,'drawing') for j in range(x+1,y)) for (x,_),(y,_) in zip(literal,literal[1:])):
            local_steps={i for i,_ in literal}
    for kind,path,external in b.rels.get(b.main,{}).values():
        if kind!=REL+'numbering' or external or path not in b.parts:continue
        root=b.dom(path).documentElement
        defs={}
        for definition in children(root,W,'abstractNum'):
            if value(first(definition,W,'name'))!='fkgost Headings':continue
            levels=children(definition,W,'lvl')
            valid={
                int(value(lvl,'ilvl'))
                for lvl in levels
                if value(lvl,'ilvl').isdecimal()
                and value(first(lvl,W,'start'))=='1'
                and value(first(lvl,W,'numFmt'))=='decimal'
                and first(lvl,W,'lvlRestart') is None
                and value(first(lvl,W,'lvlText'))=='.'.join('%'+str(i) for i in range(1,int(value(lvl,'ilvl'))+2))+'.'
            }
            if valid==set(range(9)):defs[value(definition,'abstractNumId')]=valid
        for num in children(root,W,'num'):
            if value(first(num,W,'abstractNumId')) in defs and not children(num,W,'lvlOverride'):
                numbers[value(num,'numId')]=[0]*9
    for i,n in enumerate(aa):
        if n.localName!='p':continue
        raw=norm(visible_text(n))
        m=HEADING_LABEL.fullmatch(raw)
        if m:sources.setdefault(m[2],[]).append((i,m[1]))
    for i,n in enumerate(bb):
        if n.localName!='p':continue
        pp=first(n,W,'pPr')
        explicit=bool(re.search(r'Heading[1-9]$',paragraph_style(n)))
        if not explicit and value(first(pp,W,'outlineLvl')) not in set(map(str,range(9))):continue
        raw=norm(visible_text(n));m=HEADING_LABEL.fullmatch(raw)
        num=first(pp,W,'numPr');numeral=value(first(num,W,'numId'));depth=value(first(num,W,'ilvl'))
        if not numeral or numeral=='0':
            targets.setdefault(m[2] if m else raw,[]).append((i,m[1] if m else None))
        elif numeral in numbers and depth in set(map(str,range(9))) and not m:
            seq=numbers[numeral];k=int(depth);seq[k]+=1;seq[k+1:]=[0]*(8-k)
            targets.setdefault(raw,[]).append((i,'.'.join(map(str,seq[:k+1])) if all(seq[:k+1]) else None))
    source_equivalent={};target_equivalent={};changed=0
    for label, src in sources.items():
        dst=targets.get(label,[])
        if len(src)!=1 or len(dst)!=1:continue
        (i,original), (j,observed)=src[0],dst[0]
        if original==observed or (i in local_steps and observed and '.' in observed and observed.rsplit('.',1)[1]==original):
            source_equivalent[i]=label;target_equivalent[j]=label
        else:
            # The same heading text was paired uniquely. Its number changed,
            # which is reported below as heading_identifier_changed; do not
            # also count the number as missing/added prose in this paragraph.
            changed+=1
            source_equivalent[i]=label;target_equivalent[j]=label
    return ([(i,source_equivalent.get(i,s)) for i,s in pa],
            [(i,target_equivalent.get(i,s)) for i,s in pb],changed)

def exact_chart_title_captions(a,b):
    """Prove that a new caption repeats unchanged data from its own chart."""
    aa,bb=children(body(a)),children(body(b))
    figure_start=re.compile(r'^\s*(?:рисунок|рис\.)\s*(?:№\s*)?\d+',re.I)
    figure=re.compile(r'^\s*(?:рисунок|рис\.)\s*(?:№\s*)?\d+\s*[-–—:.]\s*(\S.*)$',re.I)
    def chart_blocks(pkg,blocks):
        hits=[]
        for i,n in enumerate(blocks):
            if n.localName!='p' or visible_text(n).strip():continue
            charts=n.getElementsByTagNameNS(C,'chart')
            if len(charts)!=1 or len(n.getElementsByTagNameNS(W,'drawing'))!=1:continue
            relation=pkg.rels.get(pkg.main,{}).get(charts[0].getAttributeNS(REL[:-1],'id'))
            if relation and relation[0]==REL+'chart' and not relation[2] and relation[1] in pkg.parts:
                hits.append((i,relation[1]))
        return hits
    before,after=chart_blocks(a,aa),chart_blocks(b,bb)
    if [p for _,p in before]!=[p for _,p in after]:return set()
    def adjacent(blocks,i,step):
        j=i+step
        while 0<=j<len(blocks):
            n=blocks[j]
            if n.localName!='p':return None
            if visible_text(n).strip():return j
            if any(n.getElementsByTagNameNS(W,k) for k in ('drawing','br','sectPr','fldChar','object','bookmarkStart','bookmarkEnd','footnoteReference')) or n.getElementsByTagNameNS(M,'oMath'):return None
            j+=step
        return None
    allowed=set()
    for (x,path),(y,_) in zip(before,after):
        next_caption=adjacent(bb,y,1)
        if next_caption is None or not paragraph_style(bb[next_caption]).endswith('FKFigureCaption'):continue
        if any(j is not None and figure_start.match(visible_text(aa[j]).strip())
               for j in (adjacent(aa,x,-1),adjacent(aa,x,1))):continue
        m=figure.fullmatch(visible_text(bb[next_caption]).strip())
        old=a.dom(path).documentElement;new=b.dom(path).documentElement
        if not m or fingerprint(old,chart_styling)!=fingerprint(new,chart_styling):continue
        title=first(first(old,C,'chart'),C,'title')
        if title is None:continue
        markers=title.getElementsByTagNameNS(A,'t') or title.getElementsByTagNameNS(C,'v')
        name=' '.join(''.join(n.data for n in el.childNodes if n.nodeType==n.TEXT_NODE) for el in markers)
        if name.strip() and ' '.join(name.split())==' '.join(m[1].split()):allowed.add(next_caption)
    return allowed

def exact_training_cover(a,b):
    """Prove the two template labels and preserve all other exact title text."""
    city=re.compile(r'^(Москва)[ ,–-]*((?:19|20|21)\d{2})(\s*(?:г\.?)?)$',re.I)
    ministry=['МИНИСТЕРСТВО НАУКИ И ВЫСШЕГО ОБРАЗОВАНИЯ','РОССИЙСКОЙ ФЕДЕРАЦИИ']
    educational=re.compile(r'^федеральное государственное (?:(?:автономное|бюджетное) )?образовательное учреждение(?: высшего образования)?$',re.I)
    institution=re.compile(r'^[«"]?(?:институт|университет|академия) [а-яё][^.;]{4,140}$',re.I)
    fictional=re.compile(r'\bсведения о(?:б)? [^.]{0,180}?\b(?:институте|университете|академии|учебном заведении)\b[^.]{0,110}?\bвымышлены\b',re.I)
    plain={'p','pPr','r','rPr','t','tab','br','lastRenderedPageBreak'}
    def compress(t):return ' '.join(t.split())
    def normal_city(match):
        return match[1]+', '+match[2]+match[3]
    def parse(pkg, allow_footer=False):
        rows=[]
        for i,n in enumerate(children(body(pkg))[:42]):
            if n.namespaceURI!=W or n.localName!='p':return None
            raw=visible_text(n)
            label=compress(raw)
            if hit:=city.fullmatch(label):
                return i,rows,normal_city(hit),None
            if re.fullmatch(r'(?:содержание|оглавление)(?:\s*стр\.?)?',label,re.I):
                if not allow_footer or not i:return None
                sections=pkg.document.getElementsByTagNameNS(W,'sectPr')
                if not sections:return None
                toggle=first(sections[0],W,'titlePg')
                if toggle is None or value(toggle) in {'0','false','off'}:return None
                refs=[ref for ref in children(sections[0],W,'footerReference') if value(ref,'type')=='first']
                if len(refs)!=1:return None
                link=pkg.rels[pkg.main].get(refs[0].getAttributeNS(REL[:-1],'id'))
                if not link or link[0]!=REL+'footer' or link[2]:return None
                parent=pkg.dom(link[1]).documentElement
                ps=children(parent)
                if len(ps)!=1 or ps[0].localName!='p' or any(n.localName in {'drawing','fldChar','fldSimple','object','hyperlink','sectPr','tab','br'} for n in ps[0].getElementsByTagNameNS(W,'*')):
                    return None
                hit=city.fullmatch(compress(visible_text(ps[0])))
                return (i-1,rows,normal_city(hit),link[1]) if hit else None
            if (any(c.localName not in plain for c in children(n))
                    or any(v.localName not in plain for run in children(n,W,'r') for v in children(run))
                    or n.getElementsByTagNameNS(W,'sectPr')):
                return None
            if any(value(br,'type') not in ('','textWrapping') for br in n.getElementsByTagNameNS(W,'br')):
                return None
            rows.extend(clean for raw_line in re.split(r'[\r\n\t]+',raw) if (clean:=compress(raw_line)))
        return None
    original,revised=parse(a,True),parse(b)
    if not original or not revised or original[2]!=revised[2]:
        return None
    src=original[1]
    if (revised[1][:2]!=ministry or len(src)<5 or not educational.fullmatch(src[0])
            or not institution.fullmatch(src[1]) or
            not any(re.match(r'^(?:факультет|кафедра)\b',r,re.I) for r in src) or
            not any(re.match(r'^(?:отч[её]т|домашнее задание|.*? работа)\b',r,re.I) for r in src) or
            not any(re.match(r'^(?:выполнил[аи]?|проверил[аи]?|исполнитель)\s*:',r,re.I) for r in src) or
            not any(fictional.search(compress(visible_text(n))) for n in children(body(a))[original[0]+1:original[0]+66] if n.localName=='p')):
        return None
    if ' '.join(src)!=' '.join(revised[1][2:]):
        return None
    if original[3]:
        footer=original[3]
        if footer not in b.parts:return None
        actual=b.dom(footer).documentElement
        if visible_text(actual).strip() or any(actual.getElementsByTagNameNS(W,k) for k in ('drawing','object','fldChar','fldSimple')):
            return None
    return original[0],revised[0]


def exact_first_footer_city_move(a,b):
    """Prove the movement of one literal cover line, not its rendered position."""
    city=re.compile(r'Москва,? (?:19|20|21)[0-9]{2}')
    toc=re.compile(r'(?:содержание|оглавление)(?: стр\.?)?',re.I)
    work=re.compile(r'^(?:отч[её]т|домашнее задание|расч[её]тное задание|'
                    r'(?:расч[её]тно-графическая|курсовая|лабораторная|контрольная|практическая) работа)\b',re.I)
    role=re.compile(r'^((?:выполнил[аи]?|проверил[аи]?|исполнитель)\s*:) (\S.*)$',re.I)
    off={'0','false','off'}
    footer_type='application/vnd.openxmlformats-officedocument.wordprocessingml.footer+xml'
    # Only ordinary paragraph/run formatting. No revisions, fields, links,
    # section breaks, numbering, hidden runs or independently meaningful objects.
    p_fmt={'pStyle','spacing','ind','jc','keepLines','keepNext','widowControl','snapToGrid','pageBreakBefore'}
    r_fmt={'rFonts','sz','szCs','b','bCs','i','iCs','caps','smallCaps','color','highlight','u','strike','dstrike'}
    def compress(p):return ' '.join(visible_text(p).split())
    def flat(p, allow_tab=False):
        if (p.namespaceURI,p.localName)!=(W,'p'):return False
        for n in p.getElementsByTagNameNS('*','*'):
            parent=n.parentNode.localName
            if n.namespaceURI!=W or n.localName not in {
                'p':{'pPr','r'},'r':{'rPr','t'}|({'tab'} if allow_tab else set()),
                'pPr':p_fmt|{'rPr'},'rPr':r_fmt,
            }.get(parent,set()):return False
            if n.localName in {'strike','dstrike','pageBreakBefore'} and value(n) not in off:return False
        return True

    def boundary(pkg, revised):
        blocks=children(body(pkg))
        stop=next((i for i,p in enumerate(blocks[:40]) if
                   paragraph_style(p)=='FKTOCHeader' and toc.fullmatch(compress(p))),None)
        if stop is None or stop<5:return None
        paragraph=blocks[stop]
        page=first(first(paragraph,W,'pPr'),W,'pageBreakBefore')
        if page is None or value(page) not in {'','true','1','on'}:return None
        end=stop-int(revised)
        prefix=blocks[:end]
        if not all(paragraph_style(p).startswith('FKTitle') and flat(p,True) for p in prefix):return None
        lines=[line for p in prefix if (line:=compress(p))]
        if not (lines and re.match(r'^министерство\b',lines[0],re.I)
                and any(work.match(line) for line in lines)):return None
        spots=[p for p in pkg.document.getElementsByTagNameNS(W,'p') if city.fullmatch(compress(p))]
        if revised and (spots!=[blocks[end]] or paragraph_style(blocks[end])!='FKTitleCity' or not flat(blocks[end])):
            return None
        if not revised and spots:return None
        return end,lines,compress(blocks[end]) if revised else None

    def bindings(pkg):
        docbody=body(pkg)
        sections=pkg.document.getElementsByTagNameNS(W,'sectPr')
        if not sections:return None
        records=[]
        for section in sections:
            prop=section.parentNode
            if not (prop is docbody or ((prop.namespaceURI,prop.localName)==(W,'pPr')
                    and prop.parentNode.parentNode is docbody)):return None
            flags=children(section,W,'titlePg')
            if len(flags)>1 or (flags and value(flags[0]) not in (off|{'','true','1','on'})):return None
            distinct=bool(flags and value(flags[0]) not in off)
            refs={}
            for ref in children(section,W,'footerReference'):
                kind=value(ref,'type')
                ident=ref.getAttributeNS(REL[:-1],'id')
                target=pkg.rels[pkg.main].get(ident)
                if (kind not in {'first','default','even'} or kind in refs or not target
                    or target[0]!=REL+'footer' or target[2] or target[1] not in pkg.parts
                    or pkg.content_type(target[1])!=footer_type):return None
                refs[kind]=(ident,target[1])
            records.append((distinct,refs))
        if not records[0][0] or 'first' not in records[0][1]:return None
        ident,path=records[0][1]['first']
        # A later section with distinct first pages inherits the first story
        # unless an explicit new first reference changes the effective binding.
        effective=None
        for i,(distinct,refs) in enumerate(records):
            effective=refs.get('first',effective)
            if i and ((distinct and effective and effective[1]==path)
                      or any(target==path for _,target in refs.values())):return None
        if any(target==path for k,(_,target) in records[0][1].items() if k!='first'):return None
        if [(story,rid) for story,rels in pkg.rels.items() for rid,(_,part,external) in rels.items()
            if not external and part==path]!=[(pkg.main,ident)] or pkg.rels.get(path):return None
        return path,records

    src=boundary(a,False)
    if not src:return None
    dst=boundary(b,True)
    if not dst:return None
    original=bindings(a); revised=bindings(b)
    if not original or original!=revised:return None
    path=original[0]
    def other_footers(pkg):
        return {part:(data,pkg.rels.get(part)) for part,data in pkg.parts.items()
                if part!=path and pkg.content_type(part)==footer_type}
    if other_footers(a)!=other_footers(b):return None
    old,new=(pkg.dom(path).documentElement for pkg in (a,b))
    if any((n.namespaceURI,n.localName)!=(W,'ftr') for n in (old,new)):return None
    op,np=children(old),children(new)
    if (len(op)!=1 or not flat(op[0]) or not city.fullmatch(compress(op[0]))
            or compress(op[0])!=dst[2] or len(np)!=1 or (np[0].namespaceURI,np[0].localName)!=(W,'p')
            or np[0].hasAttributes() or np[0].hasChildNodes()):return None
    # Match each exact title line, permitting only the two-part split after
    # an explicit role label. Never consume a different author line.
    i=0
    for line in src[1]:
        if dst[1][i:i+1]==[line]:i+=1
        elif (split:=role.fullmatch(line)) and dst[1][i:i+2]==list(split.groups()):i+=2
        else:return None
    return (src[0]-1,dst[0]) if i==len(dst[1]) else None


def unchanged_cover_lines(a,b):
    """Prove exact text preservation through explicitly labeled cover splits."""
    city=re.compile(r'^москва(?:\s*[,–-])?\s+(?:19|20|21)\d{2}(?:\s*г\.?)?$',re.I)
    work=re.compile(r'^(?:отч[её]т\b|(?:расч[её]тно[-–]графическая|курсовая|лабораторная|контрольная|практическая) работа|домашнее задание|расч[её]тное задание|расч[её]тная работа)',re.I)
    protected=('drawing','object','ins','del','sectPr','fldChar','fldSimple','hyperlink','sdt','footnoteReference','commentRangeStart')
    def cover(pkg,split):
        lines=[];has_work=False;had_break=False
        for i,n in enumerate(children(body(pkg))[:36]):
            if n.localName!='p' or any(n.getElementsByTagNameNS(W,k) for k in protected) or n.getElementsByTagNameNS(M,'oMath'):
                return None
            raw=visible_text(n).strip()
            if city.fullmatch(' '.join(raw.split())):
                return (i,lines+[' '.join(raw.split())],had_break) if has_work and i>=3 else None
            if not raw:continue
            if any(value(br,'type') not in ('','textWrapping') for br in n.getElementsByTagNameNS(W,'br')):
                return None
            has_work|=bool(work.match(raw))
            if split and any(n.getElementsByTagNameNS(W,k) for k in ('br','cr','tab')):
                pieces=[s for part in re.split(r'[\r\n\t]+',raw) if (s:=' '.join(part.split()))]
                had_break|=len(pieces)>1
                lines.extend(pieces)
            else:
                lines.append(' '.join(raw.split()))
        return None
    before,after=cover(a,True),cover(b,False)
    if before and after:
        # The user-approved full name is allowed only for a proved Gubkin
        # opening and exact canonical output. Independently compare every
        # remaining word, including names, credentials and actual discipline.
        from .cover_contract import GUBKIN_LINES, MINISTRY_LINES, gubkin_header, academic_sentence_case
        old,new=before[1],after[1]
        approved=(*MINISTRY_LINES,*GUBKIN_LINES)
        if tuple(new[:len(approved)])==approved:
            body_at=next((i for i,line in enumerate(old) if re.match(
                r'^(?:факультет|кафедра|курс|дисциплина|вариант)\b',line,re.I) or work.match(line)),None)
            if body_at is not None:
                if gubkin_header(old[:body_at]):
                    parts=[]; seen_work=False
                    for line in old[body_at:]:
                        seen_work |= bool(work.match(line))
                        if not seen_work:
                            # Omit an explicit year-of-study suffix, never a
                            # named discipline or any number in body text.
                            line=re.sub(r'(?:^| )курс(?: обучения)?(?: *[:：–—-] *| )'
                                        r'(?:[1-6](?: *[-–](?:й|ый|ой|ий))?|I{1,3}|IV|VI?)'
                                        r'(?: +курса?| *\(курс обучения\))?\.?$', '',line,flags=re.I)
                        line=academic_sentence_case(line)
                        parts.append(re.sub(r'^домашнее задание\b','Домашнее задание',line,flags=re.I))
                    original=' '.join(' '.join(parts).split())
                    from .title import ACADEMIC_FIELDS
                    tail=new[len(approved):]
                    for slot in ACADEMIC_FIELDS:
                        if slot in tail and slot not in old and tail.index(slot)<next((i for i,t in enumerate(tail) if work.match(t)),0):
                            tail.remove(slot)
                    revised=' '.join(' '.join(academic_sentence_case(line) for line in tail).split())
                    student_name=(r'(?:[А-ЯЁ][а-яё-]+ [А-ЯЁ]\. *[А-ЯЁ]\.'
                                  r'|[А-ЯЁ]\. *[А-ЯЁ]\. [А-ЯЁ][а-яё-]+'
                                  r'|[А-ЯЁ][а-яё-]+(?: [А-ЯЁ][а-яё-]+){2})')
                    original=re.sub(
                        rf'((?i:выполнил[аи]?: студент(?:ка)?)) ({student_name}) '
                        r'(?i:группа|группы|гр\.) ([А-ЯЁA-Z0-9]+(?:[-–][А-ЯЁA-Z0-9]+)+)'
                        r'(?= (?i:проверил[аи]?:))',r'\1 группы \3 \2',original)
                    if len(re.findall(r'(?<!\w)(?:выполнил[аи]?|проверил[аи]?|исполнитель)\s*:',original,re.I))==2:
                        def named_student(m):
                            role,name,group=m.groups()
                            student='студентка' if role.casefold()=='выполнила:' else 'студент'
                            return f'{role} {student} группы {group} {name}'
                        original=re.sub(
                            rf'((?i:выполнила?:)) ({student_name}) '
                            r'(?i:группа|группы|гр\.) ([А-ЯЁA-Z0-9]+(?:[-–][А-ЯЁA-Z0-9]+)+)'
                            r'(?= (?i:проверил[аи]?:))',named_student,original,count=1)
                    def canonical_city(s):
                        return re.sub(r'(Москва) *(?:[,–-] *)?((?:19|20|21)\d{2})((?: г\.?)?)$',
                                      r'\1, \2\3',s)
                    if canonical_city(original)==canonical_city(revised):
                        return before[0],after[0]

    if before and after:
        # A combined ministry/university header has an explicit institutional
        # boundary independent of a soft break. Accept the split only at the
        # exact ministry ending and before a federal institution declaration.
        ministry=re.compile(r'^(Министерство науки и высшего образования)( Российской Федерации)(?: (Федеральное .+))?$',re.I)
        lines=before[1]; out=after[1]
        m=ministry.fullmatch(lines[0]) if lines else None
        if m and out!=lines:
            university=([m[3]] if m[3] else [])
            for parts in (university,
                          list(re.fullmatch(r'(Федеральное .+?) («.+»)',m[3],re.I).groups())
                          if m[3] and re.fullmatch(r'(Федеральное .+?) («.+»)',m[3],re.I) else university):
                if [m[1],m[2].lstrip(),*parts,*lines[1:]]==out:
                    return before[0],after[0]
    if before and after:
        old,new=before[1],after[1]
        # The web formatter can prepend the ministry and split the role
        # labels in one pass. Compare the rest of the cover line by line.
        inserted_ministry=tuple(new[:2])==MINISTRY_LINES and not re.match(r'^министерство\b',old[0],re.I)
        if inserted_ministry:
            new=new[2:]
        if (before[2] or inserted_ministry) and old==new:
            return before[0],after[0]
        split=[]
        for line in old:
            role=re.fullmatch(r'((?:выполнил[аи]?|проверил[аи]?|исполнитель)\s*:)\s+(\S.*)',line,re.I)
            if role:split.extend(role.groups())
            else:split.append(line)
        if (before[2] or inserted_ministry) and split==new:return before[0],after[0]
    if before and after and re.match(r'^министерство\b',before[1][0],re.I):
        candidates=[before[1]]
        # Also validate multiple independent boundaries in the same revision.
        if m:
            candidates.append([m[1],m[2].lstrip(),*([m[3]] if m[3] else []),*lines[1:]])
        for original in candidates:
            exact=[]
            role_kind=None
            seen_work=False
            person=re.compile(r'^((?:выполнил[аи]?|проверил[аи]?|исполнитель)\s*:) *(.*)$',re.I)
            explicit_name=(r'(?:[А-ЯЁ][а-яё-]+(?: [А-ЯЁ][а-яё-]+){2}'
                           r'|[А-ЯЁ][а-яё-]+ [А-ЯЁ]\. *[А-ЯЁ]\.'
                           r'|[А-ЯЁ]\. *[А-ЯЁ]\. [А-ЯЁ][а-яё-]+)')
            group=r'(?i:(?:студент(?:ка)? группы|групп[аы]|гр\.) [а-яёa-z0-9]+(?:[-–][а-яёa-z0-9]+)+)'
            credential=re.compile(r'\b(?:доцент|профессор|ассистент|преподаватель|кандидат|доктор)\b|\b[кд]\. *[а-я]+\. *н\.|\b(?:доц|проф)\.',re.I)
            for line in original:
                seen_work |= bool(work.match(line))
                if not seen_work and re.match(r'^факультет\b',line,re.I):
                    exact.extend(re.split(r' +(?=кафедра\b|(?:курс|дисциплина) *[:：])',line,flags=re.I))
                    continue
                if found:=person.fullmatch(line):
                    label,line=found.groups()
                    exact.append(label)
                    role_kind='reviewer' if label.casefold().startswith('проверил') else 'student'
                    if not line:continue
                if role_kind=='student' and (pair:=re.fullmatch(rf'({group}) ({explicit_name})',line)):
                    exact.extend(pair.groups())
                    continue
                if role_kind=='reviewer' and (pair:=re.fullmatch(rf'(.+?) ({explicit_name})',line)) and credential.search(pair[1]):
                    exact.extend(pair.groups())
                    continue
                exact.append(line)
            if exact==after[1] and ' '.join(original)==' '.join(exact):
                return before[0],after[0]
    return None


def approved_ministry_header(a, b, pa, pb):
    from .analyze import find_cover, protected_front, suspected_cover
    from .cover_contract import MINISTRY_LINES, GUBKIN_LINES, _MINISTRY_LABEL, gubkin_header

    def opening(pkg, limit=2):
        rows = []
        for i, node in enumerate(children(body(pkg))[:12]):
            if node.localName in ('bookmarkStart', 'bookmarkEnd'):
                continue
            if node.localName != 'p':
                break
            label = ' '.join(visible_text(node).split())
            if label:
                rows.append((i, label))
                if len(rows) == limit:
                    break
        return rows

    front = body(a)
    if find_cover(front) or protected_front(front) or suspected_cover(front):
        canonical=(*MINISTRY_LINES,*GUBKIN_LINES)
        final=opening(b,len(canonical))
        if tuple(label for _,label in final)==canonical:
            original=opening(a,12)
            for count in range(len(original),0,-1):
                if gubkin_header([label for _,label in original[:count]]):
                    old_ids={i for i,_ in original[:count]}
                    new_ids={i for i,_ in final}
                    return [(i,s) for i,s in pa if i not in old_ids], [(i,s) for i,s in pb if i not in new_ids]
    final = opening(b)
    if tuple(label for _, label in final) != MINISTRY_LINES:
        return pa, pb
    original = opening(a)
    old_ids = set()
    if original and _MINISTRY_LABEL.fullmatch(original[0][1]):
        old_ids.add(original[0][0])
        if len(original) == 2 and norm(original[1][1]) == norm(MINISTRY_LINES[1]):
            old_ids.add(original[1][0])
    front = body(a)
    if not (old_ids or find_cover(front) or protected_front(front) or suspected_cover(front)):
        return pa, pb
    new_ids = {i for i, _ in final}
    return [(i, s) for i, s in pa if i not in old_ids], [(i, s) for i, s in pb if i not in new_ids]

def exact_assignment_line_split(a,b,pa,pb):
    """Align the same assignment prose only when its explicit bold label split."""
    aa,bb=children(body(a)),children(body(b))
    def clean(n):
        return n.localName=='p' and all(c.namespaceURI==W and
            (c.localName=='pPr' or (c.localName=='r' and all(
             x.namespaceURI==W and x.localName in {'rPr','t'} for x in children(c))))
            for c in children(n)) and first(first(n,W,'pPr'),W,'sectPr') is None
    def words(n):return ' '.join(visible_text(n).split())
    solutions=[i for i,n in enumerate(aa) if clean(n) and norm(words(n)).rstrip(':.')=='решение']
    if len(solutions)!=1:return pb
    sources=[]
    for i,n in enumerate(aa[:solutions[0]]):
        if not clean(n):continue
        matched=re.fullmatch(r'(Задание[.:]) (\S.*)',words(n),re.I)
        if not matched:continue
        run=next((r for r in children(n,W,'r') if words(r)),None)
        bold=first(first(run,W,'rPr'),W,'b')
        if run is not None and words(run)==matched[1] and bold is not None and value(bold) not in ('0','false','off'):
            sources.append((i,matched))
    if len(sources)!=1:return pb
    i,matched=sources[0]
    targets=[j for j,n in enumerate(bb[:-1]) if n.localName=='p' and
        words(n)==matched[1] and re.search(r'Heading1$',paragraph_style(n)) and
        clean(bb[j+1]) and words(bb[j+1])==matched[2]]
    if len(targets)!=1:return pb
    j=targets[0]
    if not any(k==i for k,_ in pa):return pb
    ids={k for k,_ in pb}
    if j not in ids or j+1 not in ids:return pb
    return [(k,heading_key(words(aa[i])) if k==j else t) for k,t in pb if k!=j+1]

def caption_relocations(source, output):
    """Prove bounded caption moves without discarding changes to body text.

    The authored caption is unique and unchanged, only an ordinary paragraph
    separates it from the correct object, and the same object is uniquely
    identifiable in the output. Layout itself is still unverified.
    """
    cap=re.compile(r'^(таблица|табл\.?|рисунок|рис\.?)\s*(?:№\s*)?'
                   r'((?:[а-яa-z]\.)?\d+)(?!\d)(?:\s*[.\-–—:]\s*|\s+)(\S.*)$',re.I)
    forbidden={'drawing','object','fldChar','fldSimple','hyperlink','sectPr',
               'bookmarkStart','bookmarkEnd','footnoteReference','commentRangeStart',
               'commentRangeEnd','commentReference','ins','del','sdt','numPr','outlineLvl'}
    def keys(nodes):
        result={}
        for i,n in enumerate(nodes):
            if n.namespaceURI!=W or n.localName!='p':continue
            if (m:=cap.fullmatch(norm(visible_text(n)))) and not n.getElementsByTagNameNS(M,'oMath'):
                key=('table' if m[1].casefold().startswith('табл') else 'figure',m[2],m[3])
                result.setdefault(key,[]).append(i)
        return result

    def plain(n):
        return (n.namespaceURI==W and n.localName=='p' and
            not any(c.localName in forbidden for c in n.getElementsByTagNameNS(W,'*'))
            and not n.getElementsByTagNameNS(M,'oMath')
            and not re.search(r'Heading[1-9]$|FKUnnumbered(?:Sub)?$|FKAppendix$|TOC\d*$',paragraph_style(n)))
    def at(nodes,i,step):
        for j in range(i+step,i+9*step,step):
            if not 0<=j<len(nodes):return None
            n=nodes[j]
            if not plain(n) or visible_text(n).strip():return j
        return None

    def key_for(pkg,n,kind):
        if kind=='table':
            if n.namespaceURI!=W or n.localName!='tbl' or n.getElementsByTagNameNS(W,'tbl'):return None
            r=rows(n)
            return tuple(r) if len(r)>=2 and any(c[0] for row in r for c in row) else None
        if n.namespaceURI!=W or n.localName!='p' or visible_text(n).strip():return None
        drawings=n.getElementsByTagNameNS(W,'drawing')
        blips=drawings[0].getElementsByTagNameNS(A,'blip') if len(drawings)==1 else []
        if len(blips)!=1 or blips[0].getAttributeNS(REL[:-1],'link'):return None
        rel=pkg.rels.get(pkg.main,{}).get(blips[0].getAttributeNS(REL[:-1],'embed'))
        if not rel or rel[0]!=REL+'image' or rel[2] or rel[1] not in pkg.parts:return None
        return hashlib.sha256(pkg.parts[rel[1]]).digest()

    aa,bb=children(body(source)),children(body(output))
    src,dst=keys(aa),keys(bb)
    catalogue_a={kind:{i:q for i,n in enumerate(aa) if (q:=key_for(source,n,kind)) is not None}
                     for kind in ('table','figure')}
    catalogue_b={kind:{i:q for i,n in enumerate(bb) if (q:=key_for(output,n,kind)) is not None}
                     for kind in ('table','figure')}
    verified=[]
    for key,positions in src.items():
        targets=dst.get(key,[])
        if len(positions)!=1 or len(targets)!=1:continue
        kind=key[0]; step=1 if kind=='table' else -1
        i,j=positions[0],targets[0]
        if not paragraph_style(bb[j]).endswith('FKTableCaption' if step==1 else 'FKFigureCaption'):continue
        mid=at(aa,i,step)
        if mid is None or not plain(aa[mid]):continue
        content=norm(visible_text(aa[mid]))
        if not content or cap.fullmatch(content) or CONT.match(content):continue
        peer=at(aa,mid,step)
        op=at(aa,i,-step)
        target=at(bb,j,step)
        qa=catalogue_a[kind];qb=catalogue_b[kind]
        if op in qa or peer not in qa or target not in qb:continue
        chosen,placed=qa[peer],qb[target]
        eq=(lambda x,y:x[:len(y)]==y) if kind=='table' else (lambda x,y:x==y)
        if not eq(chosen,placed):continue
        if sum(eq(x,placed) for x in qa.values())!=1:continue
        if sum(eq(chosen,x) for x in qb.values())!=1:continue
        # The intervening prose must still be the same and remain on the
        # original side of the object. Only the caption can change position.
        moved=at(bb,j,-step)
        if moved is None or not plain(bb[moved]) or norm(visible_text(bb[moved]))!=content:continue
        if sum(norm(visible_text(n))==content for n in aa if plain(n))!=1:continue
        if sum(norm(visible_text(n))==content for n in bb if plain(n))!=1:continue
        verified.append((i,j))
    return verified


def _compound_caption_ids(pkg):
    """Keep ordered literal IDs even when the generic token audit strips labels."""
    pattern = re.compile(
        r'^\s*(табл(?:ица)?\.?|рис(?:унок)?\.?)\s*№?\s*'
        r'((?:[А-ЯЁA-Z]\.)?\d+(?:(?:[.-]\d+)+[А-ЯЁA-Z]?|[А-ЯЁA-Z]))\b', re.I)
    return [('table' if m[1].casefold().startswith('табл') else 'figure', m[2])
            for n in children(body(pkg), W, 'p') if (m := pattern.match(visible_text(n)))]


def _lost_inherited_list_markers(a, b):
    """Read both packages afresh; detect surviving text stripped of list markers."""
    from .word import numbered_paragraph_styles
    styles = numbered_paragraph_styles(a)
    if not styles:
        return 0
    def direct(p):
        return first(first(first(p, W, 'pPr'), W, 'numPr'), W, 'numId')
    required = Counter(visible_text(p) for p in body(a).getElementsByTagNameNS(W, 'p')
                       if paragraph_style(p) in styles and direct(p) is None)
    if not required:
        return 0
    active, bare = Counter(), Counter()
    dest_styles = numbered_paragraph_styles(b)
    for p in body(b).getElementsByTagNameNS(W, 'p'):
        label = visible_text(p)
        if not label.strip() or label not in required:
            continue
        num = direct(p)
        style = paragraph_style(p)
        if (style in dest_styles if num is None else value(num).strip('0')):
            active[label] += 1
        elif style in styles or not style or re.fullmatch(r'(?:FK_|FK_R6_)*(?:Normal|FKCell(?:Text|Header|Number))', style):
            bare[label] += 1
    return sum(((required - active) & bare).values())


def compare(source, output, *, verified_caption_edits=None):
    a,b=source if isinstance(source,Package) else Package(source),output if isinstance(output,Package) else Package(output); issues=[]
    def issue(code, severity='review', **detail): issues.append(dict(code=code,severity=severity,**detail))
    lost = _lost_inherited_list_markers(a, b)
    if lost:
        issue('inherited_list_numbering_lost', 'error', count=lost)
    literal = _compound_caption_ids(a)
    if literal != _compound_caption_ids(b):
        issue('caption_identifier_changed', 'error')
    elif literal:
        # Preserving a label is not proof of a working cross-reference.
        issue('compound_caption_preserved')
    # A protected form can include a signed table or fixed-length signature
    # line. Do not silently certify their inherited or non-profile typography.
    from .analyze import protected_front
    protected=protected_front(body(b))
    if protected:
        for n in children(body(b)):
            if n not in protected:break
            label=norm(visible_text(n))
            if label=='задание на практику':break
            # A protected form is deliberately not reflowed. For explicit
            # academic/person labels, require proof of 14 pt on actual text.
            # Do not infer the size of inherited styles or resize the form.
            # Punctuation, an empty signature and tab runs are not labels.
            if (n.localName=='p' and re.match(
                    r'^(?:факультет|кафедра|дисциплина|тема|на тему|выполнил[аи]?|'
                    r'проверил[аи]?|исполнитель|студент(?:ка)? группы|руководитель|'
                    r'преподаватель|оценка|рейтинг)\b',label)
                    and any(any(c.isalnum() for c in visible_text(run))
                            and value(first(first(run,W,'rPr'),W,'sz'))!='28'
                            for run in n.getElementsByTagNameNS(W,'r'))):
                issue('protected_cover_requires_layout_review',reason='label_size_unverified')
                break
            if n.localName=='tbl' or any(
                    # Word may store an alignment tab and a signature in one run.
                    # Do not let a tab hide the line or count towards its length.
                    re.fullmatch(r'[_ .–-]{12,}',visible_text(run).strip('\t'))
                    and value(first(first(run,W,'rPr'),W,'sz'))!='28'
                    for run in children(n,W,'r')):
                issue('protected_cover_requires_layout_review')
                break
    old_toc=contents_inventory(a,stable_errors=True);new_toc=contents_inventory(b,stable_errors=True)
    if len(new_toc[0])>max(1,len(old_toc[0])) or (new_toc[1] and new_toc[2] and not (old_toc[1] and old_toc[2])):
        issue('duplicate_contents','error')
    if new_toc[3]:
        if Counter(new_toc[3])-Counter(old_toc[3]):issue('invalid_contents_target','error',count=len(new_toc[3]))
        else:issue('invalid_contents_target_preserved',count=len(new_toc[3]))
    if new_toc[1] and not new_toc[2]:issue('manual_contents_unverified')
    # A reproduced blank caption is not a confirmed scientific title. Read
    # final visible labels separately from the formatter and keep the full
    # source/output token comparison below (including the placeholder text).
    unfilled=[]
    for node in children(body(b),W,'p'):
        if not paragraph_style(node).endswith('FKTableCaption'):continue
        if visible_text(node).strip()=='[Название таблицы]':
            issue('table_caption_missing')
            continue
        # Some author captions contain only the numbered label. Preserve
        # that label (and its references), but never certify an absent title.
        match=re.fullmatch(
            r'Таблица\s+((?:[А-ЯЁA-Z]\.)?[0-9]{1,5}(?:[.-][0-9]{1,5})*[А-ЯЁа-яёA-Za-z]?)'
            r'(?:\s*[–—.:-])?(?:\s*\[Название таблицы\])?',
            visible_text(node).strip(),
        )
        if match:unfilled.append(match[1])
    if unfilled:issue('table_title_unconfirmed',numbers=unfilled,count=len(unfilled))
    old_markers,new_markers=set(),set()
    old,new=tables(a,old_markers),tables(b,new_markers)
    if old!=new:
        trimmed_markers=set()
        trimmed=tables(a,trimmed_markers,omit_proven_padding=True)
        if trimmed==new and trimmed!=old:
            old,old_markers=trimmed,trimmed_markers
    proven=set()
    if len(new)>len(old) and not old_markers and not new_markers:
        lossless=_headerless_proof(a,b,old,new)
        if lossless is not None:
            new,proven=lossless
            new_markers.update(proven)
    if old!=new:
        issue('table_cells_or_order_changed','error',source_tables=len(old),output_tables=len(new),source_rows=sum(map(len,old)),output_rows=sum(map(len,new)))
    if [fingerprint(n) for n in a.document.getElementsByTagNameNS(M,'oMath')]!=[fingerprint(n) for n in b.document.getElementsByTagNameNS(M,'oMath')]: issue('omml_changed','error')
    label_changes=sum(x is not None and x!=y for x,y in zip(equation_labels(a),equation_labels(b)))
    if label_changes:issue('equation_label_changed',count=label_changes)
    for code, numbers in duplicate_object_labels(b):
        issue(code, numbers=numbers, count=len(numbers))
    drawing_match=drawing_ids(a)==drawing_ids(b)
    if not drawing_match: issue('drawing_identity_or_order_changed','error')
    old_links,new_links=external_hyperlinks(a),external_hyperlinks(b)
    missing_links=old_links-new_links; added_links=new_links-old_links
    if missing_links:issue('external_hyperlinks_changed','error',missing=sum(missing_links.values()))
    if added_links:issue('external_hyperlinks_added',count=sum(added_links.values()))
    source_notes, output_notes = note_inventory(a), note_inventory(b)
    if source_notes[0] != output_notes[0]:issue('note_references_changed','error')
    if source_notes[1] != output_notes[1]:issue('note_content_changed','error')
    source_indices = scientific_indices(a)
    if source_indices != scientific_indices(b) or (source_indices and _index_moved(a, b)):
        issue('scientific_indices_changed', 'error')
    for path,data in a.parts.items():
        if a.content_type(path).endswith('.chart+xml') and (path not in b.parts or fingerprint(a.dom(path).documentElement,chart_styling)!=fingerprint(b.dom(path).documentElement,chart_styling)): issue('chart_data_changed','error',part=path)
        if any(x in path for x in ('/media/','/embeddings/')) and b.parts.get(path)!=data: issue('embedded_payload_changed','error',part=path)
    pa,pb=paragraphs(a,old_markers),paragraphs(b,new_markers)
    if drawing_match:
        repeated_titles=exact_chart_title_captions(a,b)
        pb=[(i,s) for i,s in pb if i not in repeated_titles]
    # Partial audit exclusion only for explicit, independently verified author
    # edits to previously empty captions. Never exclude authored input text.
    if verified_caption_edits:
        blocks = children(body(b))
        pb = [(i, s) for i, s in pb if i not in verified_caption_edits
              or not paragraph_style(blocks[i]).endswith('FKTableCaption')
              or visible_text(blocks[i]).strip() != verified_caption_edits[i][1]]
    pb=exact_assignment_line_split(a,b,pa,pb)
    pa=exact_linked_heading_wraps(a,b,pa,pb)
    pa,pb,heading_changes=heading_number_controls(a,b,pa,pb)
    if heading_changes:issue('heading_identifier_changed',count=heading_changes)
    from .title import blank_title_prefix
    from .analyze import find_cover,protected_front,suspected_cover
    generated=blank_title_prefix(body(b))
    if (generated is not None and not find_cover(body(a)) and not protected_front(body(a))
            and not suspected_cover(body(a))):
        pb=[(i,s) for i,s in pb if i>generated]
    footer_city=exact_first_footer_city_move(a,b)
    cover=footer_city or unchanged_cover_lines(a,b) or exact_training_cover(a,b)
    if cover:
        pa=[(i,s) for i,s in pa if i>cover[0]]
        pb=[(i,s) for i,s in pb if i>cover[1]]
    else:
        pa,pb=approved_ministry_header(a,b,pa,pb)
        # Accept only the exact surname and both source initials in the output cover.
        source_cover, target_cover = find_cover(body(a)), find_cover(body(b))
        if source_cover and target_cover:
            from .cover_contract import ROLE
            from .title import ACADEMIC_FIELDS
            slots={norm(t) for t in ACADEMIC_FIELDS}
            slots.difference_update(s for i,s in pa if i<source_cover[0])
            front=children(body(b))[:target_cover[0]]
            for i,node in enumerate(front):
                if paragraph_style(node)=='FKTitleWork':break
                label=norm(visible_text(node))
                if label in slots and paragraph_style(node)=='FKTitleMain':
                    pb=[pair for pair in pb if pair!=(i,label)]
                    slots.remove(label)
            targets = {s for i,s in pb if i < target_cover[0]}
            signatures = False
            for i,node in enumerate(children(body(a))[:source_cover[0]]):
                raw = ' '.join(visible_text(node).split())
                signatures |= bool(ROLE.match(raw))
                if not signatures:
                    continue
                m = re.search(r'(?<![\w-])([А-ЯЁ][а-яё]+(?:-[А-ЯЁ][а-яё]+)?) ([А-ЯЁ])[а-яё]+ ([А-ЯЁ])[а-яё]+(?:ович|евич|овна|евна|ична|ич)$',raw)
                if m:
                    short = norm(f'{m[1]} {m[2]}. {m[3]}.')
                    if short in targets or norm(raw[:m.start()]+short) in targets:
                        pa = [(idx, text.replace(norm(m[0]),short) if idx==i else text) for idx,text in pa]
    proved_relocations=0
    legacy_order_diff=[s for _,s in pa]!=[s for _,s in pb]
    if legacy_order_diff and drawing_match and old==new:
        relations=caption_relocations(a,b)
        active_a=set(i for i,_ in pa);active_b=set(i for i,_ in pb)
        allowed=[(i,j) for i,j in relations if i in active_a and j in active_b]
        ai={i for i,_ in allowed};bi={j for _,j in allowed}
        if allowed:
            pa_new=[(i,s) for i,s in pa if i not in ai]
            pb_new=[(i,s) for i,s in pb if i not in bi]
            if [s for _,s in pa_new]==[s for _,s in pb_new]:
                pa,pb=pa_new,pb_new
                proved_relocations=len(allowed)
    old_s=[s for _,s in pa]; new_s=[s for _,s in pb]
    # Compare independently tokenized text (not concatenated XML text). Keep
    # punctuation in numbers; report differences rather than silently accepting.
    tokens=lambda ps: Counter(re.findall(r'[+-]?\d+(?:[,.]\d+)?|[^\W\d_]+', ' '.join(ps), re.UNICODE))
    missing=tokens(old_s)-tokens(new_s); added=tokens(new_s)-tokens(old_s)
    if missing: issue('source_tokens_missing_or_rewritten',count=sum(missing.values()),examples=list(missing)[:12])
    if added: issue('output_tokens_added_or_rewritten',count=sum(added.values()),examples=list(added)[:12])
    new_set=set(new_s)
    for i in range(len(old_s)-1):
        left,right=old_s[i:i+2]
        if left in new_set and right in new_set: continue
        if left+' '+right in new_set or left+right in new_set:
            issue('paragraph_boundary_joined',source_blocks=[pa[i][0],pa[i+1][0]])
    if Counter(old_s)==Counter(new_s) and old_s!=new_s: issue('paragraph_order_changed')
    elif old_s!=new_s and not missing and not added: issue('paragraph_text_or_order_changed')
    # Separate physical layout requirement from XML-level content acceptance.
    audit={'status':'FAIL' if any(x['severity']=='error' for x in issues) else ('REVIEW' if issues else 'PASS'), 'issues':issues, 'rendered_layout':'UNVERIFIED'}
    if footer_city:audit['verified_first_footer_city_relocation']=True
    if proved_relocations:audit['verified_caption_relocations']=proved_relocations
    if proven:audit['verified_headerless_continuations']=len(proven)
    return audit


def repeat_signature(data):
    p=Package(data)
    return {'tables':tables(p),'paragraphs':[s for _,s in paragraphs(p)],
            'toc_fields':sum(1 for n in p.document.getElementsByTagNameNS(W,'instrText') if re.match(r'^\s*TOC\b',''.join(c.data for c in n.childNodes if c.nodeType==c.TEXT_NODE))),
            'captions':[norm(visible_text(n)) for n in children(body(p),W,'p') if CAP.match(visible_text(n)) or CONT.match(visible_text(n))],
            'drawings':drawing_ids(p)}
