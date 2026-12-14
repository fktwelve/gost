"""Region-level fallback for born-digital PDF pages. No inferred numeric values.
The ordinary strict importer runs first. This fallback isolates ambiguous math,
retains actual cell geometry, and never rasterizes a text page merely because
several independent objects share a horizontal band.
"""
from collections import Counter
import re
import math
import fitz


def count(s): return Counter(c for c in s if not c.isspace() and c!='\x00')
def rect(b): return fitz.Rect(b)
def union(rs):
    out=fitz.Rect(rs[0])
    for r in rs[1:]:out |= r
    return out

def inside(p,r,tol=.5):return r.x0-tol<=p.x<=r.x1+tol and r.y0-tol<=p.y<=r.y1+tol

def intersect(a,b):return (a & b).get_area()>0.5

def midpoint(r):return fitz.Point((r.x0+r.x1)/2,(r.y0+r.y1)/2)

def source_page_footer(page, value, box):
    """Recognize a physical footer just above the ordinary bottom band only
    when a neighbouring page repeats the physical page number at the same
    position. Avoid deleting isolated numeric data in body or table cells.
    """
    value=value.strip();box=rect(box);h=page.rect.height;w=page.rect.width
    if not re.fullmatch(r'\d{1,4}[а-яa-z]?|[ivxlcdm]{1,6}|[А-ЯA-Z]-\d{1,4}',value,re.I):return False
    if box.y0<h*.90:return False
    doc=page.parent
    # The number must be a standalone line in a margin, not part of a row.
    def isolated(pg, candidate):
        for b in pg.get_text('dict',flags=fitz.TEXTFLAGS_DICT & ~fitz.TEXT_PRESERVE_IMAGES)['blocks']:
            if b['type']!=0:continue
            for l in b['lines']:
                for span in l['spans']:
                    if not span['text'].strip():continue
                    r=rect(span['bbox'])
                    if abs(midpoint(r).y-midpoint(candidate).y)<5 and not inside(midpoint(r),candidate,1):return False
        return True
    if not isolated(page,box):return False
    if box.y0>h*.93:return True
    if (doc is None or value!=str(page.number+1)
        or abs(midpoint(box).x-w/2)>w*.10):return False
    for n in (page.number-1,page.number+1):
        if not 0<=n<len(doc):continue
        other=doc[n]
        if abs(other.rect.height-h)>2 or abs(other.rect.width-w)>2:continue
        for b in other.get_text('dict',flags=fitz.TEXTFLAGS_DICT & ~fitz.TEXT_PRESERVE_IMAGES)['blocks']:
            if b['type']!=0:continue
            for l in b['lines']:
                v=''.join(s['text'] for s in l['spans']).strip();r=rect(l['bbox'])
                if v==str(n+1) and abs(r.y0-box.y0)<3 and abs(midpoint(r).x-midpoint(box).x)<8 and isolated(other,r):return True
    return False

def inspect(page,reason):
    raw=page.get_text('rawdict',flags=fitz.TEXTFLAGS_RAWDICT & ~fitz.TEXT_PRESERVE_IMAGES)
    lines=[]; allchars=[]; removed=0
    for block in raw['blocks']:
        if block['type']!=0:continue
        for l in block['lines']:
            chars=[(c['c'],rect(c['bbox']),s['font'],s['flags']) for s in l['spans'] for c in s['chars'] if c['c']!='\x00']
            value=''.join(c[0] for c in chars).strip()
            if not value:continue
            # Source page numbers may start at y=94%, not necessarily 95%.
            if source_page_footer(page,value,union([c[1] for c in chars if not c[0].isspace()])):
                removed+=1;continue
            lines.append((chars,l['dir']));allchars.extend(c for c in chars if not c[0].isspace())
    if not allchars:return None
    blocks=[]; tables=[]
    try: found=page.find_tables().tables
    except Exception: found=[]
    for t in found:
        box=rect(t.bbox)
        if any(intersect(box,b) for b in tables):continue
        vals=t.extract();cells=[(r,c,rect(cell)) for r,row in enumerate(t.rows) for c,cell in enumerate(row.cells) if cell is not None]
        if not vals or len(vals[0])<2 or not cells:continue
        # Character centres, rather than whole word bounding boxes, handle subscripts
        # and tightly spaced independent cells. Validate every table independently.
        observed=count(''.join(c for c,b,*_ in allchars if inside(midpoint(b),box)))
        expected=count(''.join(str(v or '') for row in vals for v in row))
        if observed!=expected:
            # Re-extract per cell using glyph centre assignment. A missing glyph in a
            # border area must not be dropped; fall back only for this table.
            rebuilt=[['' if v is not None else None for v in row] for row in vals]
            for i,j,cr in cells:
                parts=[]
                for chars,_ in lines:
                    selected=[(c,b) for c,b,*_ in chars if inside(midpoint(b),cr,0)]
                    if any(c.strip() for c,b in selected):parts.append(''.join(c for c,b in selected).strip())
                rebuilt[i][j]='\n'.join(parts)
            if count(''.join(str(v or '') for row in rebuilt for v in row))==observed:vals=rebuilt
            else:
                blocks.append({'kind':'visual','box':list(box),'reason':'uncertain_table_region'});tables.append(box);continue
        # Empty separator columns/rows from side-by-side spreadsheet printouts are
        # removed only when every entry is empty and no merged cell spans them.
        if all(v is not None for row in vals for v in row):
            keep=[j for j in range(len(vals[0])) if any(row[j].strip() for row in vals)]
            if len(keep)>=2: vals=[[row[j] for j in keep] for row in vals if any(v.strip() for v in row)]
            merges=[]
        else:
            # Independent stacked tables with different column geometries often
            # appear as one complex grid in a PDF detector. Split only if each
            # band has its own complete rectangular row geometry; no content is
            # duplicated or lost.
            groups=[]
            for ri in range(len(vals)):
                current=[(j,r) for i,j,r in cells if i==ri and (vals[i][j] or '').strip()]
                sig=tuple((round(r.x0,1),round(r.x1,1)) for j,r in current)
                if groups and groups[-1][0]==sig:groups[-1][1].append(ri)
                else:groups.append((sig,[ri]))
            if len(groups)>1 and all(len(indices)>=2 for _,indices in groups) and not any((vals[i][j] or '').strip() and r.height>1.8*min(q.height for ii,jj,q in cells if ii==i) for i,j,r in cells):
                recovered=[]
                for _,indices in groups:
                    band=[(i,j,r) for i,j,r in cells if i in indices and (vals[i][j] or '').strip()]
                    local=[[vals[i][j] or '' for ii,j,r in band if ii==i] for i in indices]
                    if not local or len(set(map(len,local)))!=1:break
                    keep=[j for j in range(len(local[0])) if any(row[j].strip() for row in local)]
                    if len(keep)<2:break
                    local=[[row[j] for j in keep] for row in local]
                    recovered.append({'kind':'table','box':list(union([r for i,j,r in band])),'rows':local,'merges':[]})
                if len(recovered)==len(groups) and count(''.join(v for b in recovered for row in b['rows'] for v in row))==observed:
                    blocks.extend(recovered);tables.append(box);continue
            # Preserve actual merged geometry using a union grid of cell boundaries.
            xs=sorted(set(round(cr.x0,2) for _,_,cr in cells)|set(round(cr.x1,2) for _,_,cr in cells))
            ys=sorted(set(round(cr.y0,2) for _,_,cr in cells)|set(round(cr.y1,2) for _,_,cr in cells))
            grid=[['']*(len(xs)-1) for _ in range(len(ys)-1)];merges=[]
            for i,j,cr in cells:
                a,b=xs.index(round(cr.x0,2)),xs.index(round(cr.x1,2));u,v=ys.index(round(cr.y0,2)),ys.index(round(cr.y1,2))
                grid[u][a]=vals[i][j] or ''
                if b-a>1 or v-u>1:merges.append([u,a,v-1,b-1])
            vals=grid
        tables.append(box);blocks.append({'kind':'table','box':list(box),'rows':vals,'merges':merges})
    # Drawings and images form independent visual regions. Fraction bars must stay
    # with their nearby glyphs, not become false figures.
    paths=[]
    for d in page.get_drawings():
        r=rect(d['rect']);r.x1+=.1;r.y1+=.1
        if any(inside(midpoint(r),t,2) and r.x0>=t.x0-3 and r.x1<=t.x1+3 and r.y0>=t.y0-3 and r.y1<=t.y1+3 for t in tables):continue
        paths.append(d)
    graphics=[]; thin=[]
    for r in page.cluster_drawings(drawings=paths) if paths else []:
        r=rect(r)
        if r.width>45 and r.height>20:graphics.append(r)
        else:thin.append(r)
    for im in page.get_image_info():
        r=rect(im['bbox'])
        if not any(intersect(r,t) for t in tables):graphics.append(r)
    def merge_rects(rs,gap=2):
        out=[]
        for r in rs:
            r=rect(r);i=0
            while i<len(out):
                q=out[i]
                if (r+(-gap,-gap,gap,gap)).intersects(q):r|=out.pop(i);i=0
                else:i+=1
            out.append(r)
        return out
    graphics=merge_rects(graphics,3)
    # Remaining text is grouped into vertical bands only when ink overlaps. When
    # formulas have corrupt encoding, crop the affected band, not the page.
    units=[]
    for chars,direction in lines:
        rest=[(c,b,f,k) for c,b,f,k in chars if not any(inside(midpoint(b),t) for t in tables)]
        ink=[c for c in rest if not c[0].isspace()]
        if not ink:continue
        r=union([c[1] for c in ink]);s=''.join(c[0] for c in rest).strip()
        angle=math.degrees(math.atan2(direction[1],direction[0]))
        rotated=abs(angle)>1
        # Modest skew of a single normal text line is layout, not a reason to rasterize it.
        mild=rotated and abs(angle)<=5
        bad=bool(re.search(r'[\ufffd\ue000-\uf8ff]|[!"#$%&]{2,}',s)) or any('symbol' in c[2].lower() or 'math' in c[2].lower() for c in ink) or (rotated and not mild)
        units.append({'box':r,'text':s,'bold':all(c[3]&16 for c in ink),'bad':bad,'rotated':rotated,'mild':mild,'angle':angle})
    # Expand graphic boundaries to include labels overlapping the actual graph.
    for _ in range(3):
        for i,r in enumerate(graphics):
            attached=[u for u in units if intersect(u['box'],r) or (u['box'].x0>=r.x0-6 and u['box'].x1<=r.x1+6 and 0<=r.y0-u['box'].y1<8)]
            if attached:graphics[i]=union([r]+[u['box'] for u in attached]);units=[u for u in units if u not in attached]
        graphics=merge_rects(graphics,2)
    for r in graphics:
        angled=any(abs(math.degrees(math.atan2(direction[1],direction[0])))>1 and any(inside(midpoint(b),r) for c,b,*_ in chars if not c.isspace()) for chars,direction in lines)
        blocks.append({'kind':'visual','box':list((r+(-2,-2,2,2))&page.rect),'reason':'rotated_text_region' if angled else 'regional_graphic'})
    # Preserve isolated angled text/stamps as cropped visuals. A large diagonal
    # bounding box must not merge unrelated horizontal lines into an image.
    for u in list(units):
        if not u['rotated'] or u['mild']:continue
        r=(u['box']+(-2,-2,2,2))&page.rect
        if any(intersect(r,v['box']) for v in units if v is not u):continue
        blocks.append({'kind':'visual','box':list(r),'reason':'rotated_text_region','covered_text':u['text']});units.remove(u)
    bands=[]
    for u in sorted(units,key=lambda u:(u['box'].y0,u['box'].x0)):
        r=u['box']; joined=[]
        for i,(b,ls) in enumerate(bands):
            # Actual vertical overlap rather than proximity between separate lines.
            if min(b.y1,r.y1)-max(b.y0,r.y0)>2:joined.append(i)
        ls=[u]
        for i in reversed(joined):b,l=bands.pop(i);r|=b;ls+=l
        bands.append((r,ls))
    for r in thin:
        # A fraction line often has zero height. Attach to nearest overlapping band.
        candidates=[(i,b,ls) for i,(b,ls) in enumerate(bands) if r.x0<=b.x1+3 and r.x1>=b.x0-3 and r.y0<=b.y1+3 and r.y1>=b.y0-3]
        if candidates:
            i,b,ls=candidates[0];bands[i]=(b|r,ls);ls[0]['bad']=True
        elif r.width>2 or r.height>2:blocks.append({'kind':'visual','box':list(r+(-1,-1,1,1)),'reason':'unassigned_vector_region'})
    # Require two or more consecutive aligned pairs separated by a broad
    # gutter before choosing column-major order. Never treat a single
    # fragmented caption, numbered formula, or boxed table as prose columns.
    def column_pair(ls):
        if len(ls)!=2:return None
        ordered=sorted(ls,key=lambda u:u['box'].x0)
        a,b=ordered
        if any(u['bad'] or u['rotated'] or len(u['text'])<8 or not re.search(r'[A-Za-zА-Яа-яЁё]',u['text']) or re.search(r'[=∑∫Δ√²³]',u['text']) for u in ordered):return None
        if b['box'].x0-a['box'].x1<max(55,page.rect.width*.14):return None
        return ordered
    ordered_bands=sorted(bands,key=lambda x:(x[0].y0,x[0].x0))
    replacements=[]; i=0
    while i<len(ordered_bands):
        r,ls=ordered_bands[i]; first_pair=column_pair(ls)
        if first_pair is None:
            replacements.append((r,ls,None));i+=1;continue
        j=i+1
        while j<len(ordered_bands):
            b,units_j=ordered_bands[j]; pair=column_pair(units_j)
            if pair is None or b.y0-ordered_bands[j-1][0].y1>35 or any(abs(u['box'].x0-v['box'].x0)>14 for u,v in zip(first_pair,pair)):break
            j+=1
        zone=union([b for b,_ in ordered_bands[i:j]])
        if j-i>=2 and not any(intersect(zone,rect(b['box'])) for b in blocks):
            for col in range(2):
                for k,(_,u) in enumerate(ordered_bands[i:j]):
                    piece=column_pair(u)[col]
                    replacements.append((piece['box'],[piece],(round(zone.y0/4),zone.x0,col,k)))
            i=j
        else:
            replacements.append((r,ls,None));i+=1
    for r,ls,reading_order in replacements:
        ls.sort(key=lambda u:u['box'].x0)
        s=' '.join(u['text'] for u in ls)
        # Overlapping baselines or conflicting glyph encodings are preserved in a
        # compact image; plain text elsewhere is still editable.
        if any(u['bad'] for u in ls) or any(intersect(a['box'],b['box']) and min(a['box'].x1,b['box'].x1)-max(a['box'].x0,b['box'].x0)>2 for k,a in enumerate(ls) for b in ls[k+1:]):
            blocks.append({'kind':'visual','box':list((r+(-1,-1,1,1))&page.rect),'reason':'overlapping_rotated_text_region' if any(u['rotated'] for u in ls) else 'math_line_region','covered_text':s});continue
        bold=all(u['bold'] for u in ls);m=re.match(r'^\s*(\d{1,2}(?:\.\d{1,2})*)[.)]?\s+\S',s)
        heading=min(3,len(m[1].split('.'))) if m and bold else 0
        if any(u['rotated'] for u in ls) and len(ls)>1:
            blocks.append({'kind':'visual','box':list((r+(-2,-2,2,2))&page.rect),'reason':'overlapping_rotated_text_region','covered_text':s});continue
        block={'kind':'paragraph','box':list(r),'text':s,'bold':bold,'heading':heading,'align':'left','centered':False}
        if ls[0]['mild']:block['angle_deg']=round(ls[0]['angle'],2)
        if reading_order is not None:block['_column_order']=reading_order
        blocks.append(block)
    blocks.sort(key=lambda b:b.get('_column_order',(round(b['box'][1]/4),b['box'][0],0,0)))
    # Rejoin only obvious broken words in ordinary text. No guessed equations.
    out=[]
    for b in blocks:
        p=out[-1] if out else None
        if p and p['kind']==b['kind']=='paragraph' and (not (p.get('_column_order') or b.get('_column_order')) or (p.get('_column_order',(None,))[:-1]==b.get('_column_order',(None,))[:-1])) and not p['heading'] and not b['heading'] and re.search(r'[а-яё]-$',p['text']) and re.match(r'^[а-яё]',b['text']) and b['box'][1]-p['box'][3]<20:
            p['text']=p['text'][:-1]+b['text'];p['box']=list(rect(p['box'])|rect(b['box']))
        else:out.append(b)
    # Coverage is audited against every non-space glyph centre. Any uncovered
    # glyph is an explicit error, never a successful silent conversion.
    uncovered=[(c,b) for c,b,*_ in allchars if not any(inside(midpoint(b),rect(o['box']),1) for o in out)]
    if uncovered:
        for c,b in uncovered:out.append({'kind':'visual','box':list(b+(-1,-1,1,1)),'reason':'uncovered_glyph_region'})
        out.sort(key=lambda b:b.get('_column_order',(round(b['box'][1]/4),b['box'][0],0,0)))
    return {'kind':'mixed' if any(b['kind']=='visual' for b in out) else 'editable','reason':'regional_recovery:'+reason,'blocks':out,'source_chars':len(allchars),'removed_footer':bool(removed),'uncovered_glyphs':len(uncovered),'regional_recovery':True}
