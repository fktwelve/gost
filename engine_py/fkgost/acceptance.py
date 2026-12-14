"""Independent, read-only comparison of input and output OPC packages.

This module accepts no formatter-generated expected text or table plan. It
reports ambiguous semantic changes separately from exact object loss. It does
not certify rendered layout, including page numbers and repeated headers.
"""
from collections import Counter
from decimal import Decimal, InvalidOperation
import hashlib
import re
from .opc import Package, W, M, REL, children, first
from .analyze import visible_text, paragraph_style
from .integrity import fingerprint, chart_styling
from .fields import has_field
from .word import value

NUM = re.compile(r'^[+-]?\d+(?:[,.]\d+)?(?:[eE][+-]?\d+)?$')
PREFIX = re.compile(r'^\s*(?:\d+(?:\.\d+)*[.)]?|\[\d+\])\s+')
CAP = re.compile(r'^\s*(?:табл(?:ица)?\.?|рис(?:унок)?\.?)\s*№?\s*(?:[а-яa-z]\.)?\d+\s*[.\-–—:]?\s*', re.I)
CONT = re.compile(r'^\s*продолжение таблицы\s+', re.I)
MANUAL = re.compile(r'^(.+?)(?:[.\u2026 ]{3,}|\t+)\d+\s*$', re.S)

def norm(s):
    return ' '.join(s.casefold().split())

def heading_key(s):
    # Audit-approved exact label equivalence, separate from formatter logic.
    v = norm(s).rstrip('.:')
    if re.fullmatch(r'(?:\d{1,3}[.)]?\s+)?(?:список (?:литературы|(?:использованной|используемой) литературы|(?:использованных |используемых )?источников(?: и литературы)?)|библиографический список)',v):
        return 'список литературы'
    return norm(s)


def cell_value(s):
    s = ' '.join(s.split())
    if NUM.fullmatch(s):
        try: return ('number', Decimal(s.replace(',', '.')))
        except InvalidOperation: pass
    return ('text', s)

def body(pkg): return first(pkg.document.documentElement, W, 'body')

def rows(table):
    return [tuple((tuple(cell_value(visible_text(p)) for p in children(c,W,'p') if visible_text(p).strip()),
                   tuple((k,value(first(first(c,W,'tcPr'),W,k))) for k in ('gridSpan','vMerge','hMerge') if first(first(c,W,'tcPr'),W,k) is not None))
                  for c in children(r,W,'tc')) for r in children(table,W,'tr')]

def tables(pkg):
    """Merge only explicit adjacent continuations with identical marked headers.
    Retain nested tables separately; no global deduplication of rows."""
    groups=[]; last=None; caption=''
    for n in children(body(pkg)):
        if n.localName=='p':
            if visible_text(n).strip(): caption=visible_text(n); last=None if not CONT.match(caption) else last
            continue
        if n.localName!='tbl':
            last=None; continue
        rr=rows(n); head=[]
        for r, signature in zip(children(n,W,'tr'),rr):
            h=first(first(r,W,'trPr'),W,'tblHeader')
            if h is None or value(h) in ('0','false','off'): break
            head.append(signature)
        if last is not None and CONT.match(caption) and head and head==last[1] and rr[:len(head)]==head:
            last[0].extend(rr[len(head):])
        else:
            last=[list(rr),head]; groups.append(last)
        caption=''
        for t in n.getElementsByTagNameNS(W,'tbl'):
            groups.append([rows(t),[]])
    return [g[0] for g in groups]

def paragraphs(pkg):
    result=[]
    blocks=children(body(pkg))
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
            if len(cand)!=1:cand=[k for k,t in later if heading_key(PREFIX.sub('',t))==heading_key(PREFIX.sub('',label))]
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
        if CONT.match(s): continue
        if i in manual_bibliography_rows:
            result.append((i,manual_bibliography_rows[i]));continue
        if n.getElementsByTagNameNS(M,'oMath') and re.fullmatch(r'\(?\d+\)?|форм\.\s*\d+',s,re.I): continue
        if CAP.match(s): s=CAP.sub('',s,count=1)
        # Only a sequential literal reference number is layout metadata.
        # Preserve unexpected numbers and leave bibliography at the first other heading.
        if heading_key(s)=='список литературы':
            bibliography_index=0
        elif bibliography_index is not None:
            if re.match(r'^приложение(?:\s|$)',norm(s)) or re.search(r'Heading[1-9]$|FKUnnumbered$|FKAppendix$',style):
                bibliography_index=None
            else:
                bibliography_index+=1
                m=re.match(r'^\s*(?:(\d{1,3})[.)]|\[(\d{1,3})\])\s+',s)
                if m and int(m[1] or m[2])==bibliography_index:s=s[m.end():]
                elif not m and not style.endswith('FKBibliography'):
                    bibliography_index=None
        # Only strip a leading number when the block has actual numbering/outline
        # or is in a bibliography. Other leading numbers remain content.
        pp=first(n,W,'pPr')
        if (value(first(first(pp,W,'numPr'),W,'numId')) not in ('','0') and not re.fullmatch(r'.+?[.\u2026 ]{3,}\d+\s*',s)) or value(first(pp,W,'outlineLvl')) in set(map(str,range(9))) or (re.search(r'Heading[1-9]$|FKBibliography$',style) and not re.fullmatch(r'.+?[.\u2026 ]{3,}\d+\s*',s)) or re.match(r'^\d+[.)]\s+список',s,re.I):
            s=PREFIX.sub('',s,count=1)
        s=heading_key(s)
        if s: result.append((i,s))
    return result

def contents_inventory(pkg):
    """Independent checks of the physical TOC region and its actual link targets."""
    nodes=children(body(pkg));headers=[];manual=[];field_rows=[];bad_links=[]
    bookmarks={value(x,'name'):x.parentNode for x in pkg.document.getElementsByTagNameNS(W,'bookmarkStart')}
    for i,n in enumerate(nodes):
        if n.localName!='p':continue
        s=norm(visible_text(n));is_header=bool(re.fullmatch(r'(?:содержание|оглавление)(?:\s*стр\.?)?',s.rstrip('.:')))
        # Contextual misspelling: only near the beginning and followed by leader rows.
        if not is_header and i<100 and len(s)==len('содержание') and sum(a!=b for a,b in zip(s,'содержание'))<=1:
            nearby=[visible_text(x).strip() for x in nodes[i+1:i+7] if x.localName=='p'];is_header=sum(bool(MANUAL.fullmatch(t)) for t in nearby)>=2
        if is_header:headers.append(i)
        if has_field(n,'TOC'):field_rows.append(i)
        if has_field(n,'PAGEREF'):
            for link in n.getElementsByTagNameNS(W,'hyperlink'):
                name=value(link,'anchor')
                if not name.startswith(('fk_toc_','_Toc')):continue
                target=bookmarks.get(name)
                if target is None or MANUAL.fullmatch(visible_text(target).strip()):bad_links.append(i)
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

def compare(source, output):
    a,b=source if isinstance(source,Package) else Package(source),output if isinstance(output,Package) else Package(output); issues=[]
    def issue(code, severity='review', **detail): issues.append(dict(code=code,severity=severity,**detail))
    old_toc=contents_inventory(a);new_toc=contents_inventory(b)
    if len(new_toc[0])>max(1,len(old_toc[0])) or (new_toc[1] and new_toc[2] and not (old_toc[1] and old_toc[2])):
        issue('duplicate_contents','error')
    if new_toc[3] and new_toc[3]!=old_toc[3]:issue('invalid_contents_target','error',count=len(new_toc[3]))
    if new_toc[1] and not new_toc[2]:issue('manual_contents_unverified')
    old,new=tables(a),tables(b)
    if old!=new:
        issue('table_cells_or_order_changed','error',source_tables=len(old),output_tables=len(new),source_rows=sum(map(len,old)),output_rows=sum(map(len,new)))
    if [fingerprint(n) for n in a.document.getElementsByTagNameNS(M,'oMath')]!=[fingerprint(n) for n in b.document.getElementsByTagNameNS(M,'oMath')]: issue('omml_changed','error')
    if drawing_ids(a)!=drawing_ids(b): issue('drawing_identity_or_order_changed','error')
    for path,data in a.parts.items():
        if a.content_type(path).endswith('.chart+xml') and (path not in b.parts or fingerprint(a.dom(path).documentElement,chart_styling)!=fingerprint(b.dom(path).documentElement,chart_styling)): issue('chart_data_changed','error',part=path)
        if any(x in path for x in ('/media/','/embeddings/')) and b.parts.get(path)!=data: issue('embedded_payload_changed','error',part=path)
    pa,pb=paragraphs(a),paragraphs(b)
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
    return {'status':'FAIL' if any(x['severity']=='error' for x in issues) else ('REVIEW' if issues else 'PASS'), 'issues':issues, 'rendered_layout':'UNVERIFIED'}


def repeat_signature(data):
    p=Package(data)
    return {'tables':tables(p),'paragraphs':[s for _,s in paragraphs(p)],
            'toc_fields':sum(1 for n in p.document.getElementsByTagNameNS(W,'instrText') if re.match(r'^\s*TOC\b',''.join(c.data for c in n.childNodes if c.nodeType==c.TEXT_NODE))),
            'captions':[norm(visible_text(n)) for n in children(body(p),W,'p') if CAP.match(visible_text(n)) or CONT.match(visible_text(n))],
            'drawings':drawing_ids(p)}
