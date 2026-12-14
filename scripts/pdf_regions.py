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

def column_candidate_text(text):
    return (len(text.strip())>=8 and bool(re.search(r'[A-Za-zА-Яа-яЁё]',text))
            and not re.search(r'[=∑∫Δ√²³]',text))


def source_page_footer(page, value, box):
    """Recognize a physical footer just above the ordinary bottom band only
    when a neighbouring page repeats the physical page number at the same
    position. Avoid deleting isolated numeric data in body or table cells.
    """
    value=value.strip();box=rect(box);h=page.rect.height;w=page.rect.width
    if not re.fullmatch(r'\d{1,4}[а-яa-z]?|[ivxlcdm]{1,6}|[А-ЯA-Z]-\d{1,4}',value,re.I):return False
    # Position alone is not evidence: a real numeric value can be at 97%.
    # Require a matching physical sequence on a neighbouring page, including
    # zero-padded page numbers. Unknown Roman / appendix labels stay in text.
    if not re.fullmatch(r'\d{1,4}',value) or int(value)!=page.number+1 or box.y0<h*.90:return False
    if abs(midpoint(box).x-w/2)>w*.08:return False
    doc=page.parent
    if doc is None:return False
    # Require a blank band around a terminal margin number. A nearby label,
    # table border or image is stronger evidence of content than numbering.
    def isolated(pg, candidate):
        last_band=fitz.Rect(pg.rect.x0,candidate.y0-20,pg.rect.x1,pg.rect.y1)
        for b in pg.get_text('dict',flags=fitz.TEXTFLAGS_DICT & ~fitz.TEXT_PRESERVE_IMAGES)['blocks']:
            if b['type']!=0:continue
            for l in b['lines']:
                for span in l['spans']:
                    if not span['text'].strip():continue
                    r=rect(span['bbox'])
                    if r.y1>last_band.y0 and not inside(midpoint(r),candidate,1):return False
        for d in pg.get_drawings():
            if rect(d['rect']).y1>last_band.y0:return False
        for im in pg.get_image_info():
            if rect(im['bbox']).y1>last_band.y0:return False
        return True
    if not isolated(page,box):return False
    for n in (page.number-1,page.number+1):
        if not 0<=n<len(doc):continue
        other=doc[n]
        if abs(other.rect.height-h)>2 or abs(other.rect.width-w)>2:continue
        for b in other.get_text('dict',flags=fitz.TEXTFLAGS_DICT & ~fitz.TEXT_PRESERVE_IMAGES)['blocks']:
            if b['type']!=0:continue
            for l in b['lines']:
                v=''.join(s['text'] for s in l['spans']).strip();r=rect(l['bbox'])
                if re.fullmatch(r'\d{1,4}',v) and int(v)==n+1 and abs(r.y0-box.y0)<3 and abs(midpoint(r).x-midpoint(box).x)<8 and isolated(other,r):return True
    return False

def _cell_directions(lines, cells, values, merged):
    """Use only a single upright or inverted vertical line fully inside one cell.
    Do not rotate ambiguous multi-line, oblique, clipped or merged content.
    """
    candidates={}; axes=[]; uncertain=False
    for chars,(dx,dy) in lines:
        if dx>.9998 and abs(dy)<=.01745:continue
        box=union([b for c,b,*_ in chars if not c.isspace()])
        hit=[(i,j,cell) for i,j,cell in cells if intersect(box,cell)]
        for i,j,cell in hit:
            text=''.join(c for c,*_ in chars).strip()
            if (merged or len(hit)!=1 or abs(dx)>1e-4 or abs(abs(dy)-1)>1e-4
                    or not cell.contains(box) or text!=values[i][j] or (i,j) in candidates):
                uncertain=True;candidates[i,j]=None;continue
            candidates[i,j]=('btLr' if dy<0 else 'tbRl',cell.height)
    for (i,j),data in candidates.items():
        if data:axes.append((i,j,*data))
    return axes,uncertain



def _radical_polygon(path):
    if (path['type']!='f' or path['fill_opacity']!=1 or not path['fill']
            or any(path['fill']) or path.get('layer')):return
    lines=path['items']
    if not 10<=len(lines)<=11 or any(k[0]!='l' for k in lines):return
    if any(abs(a[2]-b[1])>.1 for a,b in zip(lines,lines[1:])):return
    points=[k[1] for k in lines]
    if abs(lines[-1][2]-points[0])>.1:points.append(lines[-1][2])
    if len(points)!=11:return
    # Match the entire connected hook, two long sides of the overbar and
    # the return stroke. A rectangle, chart or standalone line is not a root.
    # Closed paths can have either winding and any first vertex.
    for vertices in (points,points[::-1]):
        for i in range(len(vertices)):
            a,b,c,d,e,f,g,h,j,k,z=vertices[i:]+vertices[:i]
            if (a.x<b.x<c.x<d.x<e.x and 1<b.x-a.x<5
                    and .5<a.y-b.y<5 and 3<c.y-b.y<15
                    and 9<c.y-d.y<36 and 1<d.x-c.x<10
                    and 12<e.x-d.x<170 and abs(e.y-d.y)<.2
                    and .2<f.y-e.y<1.6 and abs(f.x-e.x)<.2
                    and abs(f.y-g.y)<.2 and abs(g.x-d.x)<2
                    and abs(h.x-c.x)<2 and 0<h.y-c.y<4
                    and 0<h.x-j.x<2 and abs(j.y-h.y)<.2
                    and abs(k-b)<2 and abs(z-a)<2):
                return d,e,[a,b,c,d,e]


def _trailing_radical(page,blocks,left,right):
    if left.get('reason')!='math_line_region' or right.get('reason')!='regional_graphic':return
    if not left.get('covered_text','').rstrip().endswith('='):return
    a,b=rect(left['box']),rect(right['box']);box=a|b
    if (not 0<=b.x0-a.x1<=2 or b.y0<a.y0 or b.y1>a.y1
            or not 14<=b.height<=48 or not 22<=b.width<=185
            or (box.width*3+2)*(box.height*3+2)>1_800_000
            or any(t is not left and t is not right and box.intersects(rect(t['box'])) for t in blocks)
            or any(box.intersects(rect(im['bbox'])) for im in page.get_image_info())
            or any(box.intersects(item.rect) for item in page.annots())
            or any(box.intersects(item.rect) for item in page.widgets())
            or any(box.intersects(rect(l['from'])) for l in page.get_links())):return
    paths=[k for k in page.get_drawings() if b.intersects(k['rect']+(-.1,-.1,.1,.1))]
    roots=[(path,geometry) for path in paths if (geometry:=_radical_polygon(path))]
    if len(roots)!=1:return
    root,(d,e,segments)=roots[0]
    if not b.contains(root['rect']):return
    for path in paths:
        if path is root:continue
        # A PDF exporter may add a very fine trace over the same polygon.
        if (path['type']!='s' or path.get('layer') or path['stroke_opacity']!=1
                or not path.get('color') or any(path['color']) or not 0<path['width']<=.35
                or len(path['items'])!=1 or path['items'][0][0]!='l'):return
        _,u,v=path['items'][0]
        if not any(abs(u-x)<3 and abs(v-y)<3 for x,y in zip(segments,segments[1:])):return
    equals=inside=0
    for span in page.get_texttrace():
        if not box.intersects(rect(span['bbox'])):continue
        for cp,_,_,bounds in span['chars']:
            glyph=rect(bounds)
            if chr(cp).isspace() or not box.intersects(glyph) or glyph.x1<a.x1-4:continue
            if (span['type']!=0 or span['dir']!=(1,0) or span.get('layer')
                    or span['opacity']!=1 or any(span['color'])):return
            if a.contains(glyph):
                if cp!=ord('=') or not glyph.y0<=b.y0+b.height/2<=glyph.y1:return
                equals+=1
            elif b.contains(glyph) and glyph.x0>=d.x-1 and glyph.x1<=e.x+1 and glyph.y0>=d.y:
                inside+=1
            else:return
    if equals!=1 or inside<2:return
    # Proof is by the actual painted union. Never fill a new corner with
    # text, another equation, a separator, or part of a distant graphic.
    scale=fitz.Matrix(3,3)
    pixels=page.get_pixmap(matrix=scale,clip=box,colorspace=fitz.csRGB,alpha=False)
    m,g=(a*scale).irect,(b*scale).irect;raw=pixels.samples
    for y in range(pixels.y,pixels.y+pixels.height):
        end=g.x0 if g.y0<=y<g.y1 else pixels.x+pixels.width
        off=(y-pixels.y)*pixels.stride
        strip=raw[off+3*(m.x1-pixels.x):off+3*(end-pixels.x)]
        if strip!=b'\xff'*len(strip):return
    return dict(left,box=list(box))


def _combine_formula_crops(page, blocks):
    """Render one ambiguous formula band, not an extra copy of its inner graphic.
    Only neighbouring, source-aligned crops are candidates. Never suppress
    a caption, numbered equation, table, rotated item or detached illustration.
    """
    out=[]
    for block in blocks:
        previous=out[-1] if out else {}
        if {previous.get('reason'),block.get('reason')}!={'math_line_region','regional_graphic'}:
            out.append(block);continue
        joined=_trailing_radical(page,blocks,previous,block)
        if joined:
            out[-1]=joined
            continue
        math,graphic=(previous,block) if block['reason']=='regional_graphic' else (block,previous)
        band,piece=rect(math['box']),rect(graphic['box'])
        combined=band|piece
        if (piece.height>=65 or not (band+(0,-3,0,3)).contains(piece)
                or (band & piece).get_area()<.8*piece.get_area()
                or (combined.width*3+2)*(combined.height*3+2)>1_800_000
                or any(other is not previous and other is not block and combined.intersects(rect(other['box']))
                       for other in blocks)):
            out.append(block);continue
        if not band.contains(piece):
            # A small protrusion may carry the edge of a fraction bar.
            # Keep the whole union, but only when the new corners are blank
            # at the exact scale and colour space used by add_visual.
            scale=fitz.Matrix(3,3)
            pixels=page.get_pixmap(matrix=scale,clip=combined,colorspace=fitz.csRGB,alpha=False)
            m,g=(band*scale).irect,(piece*scale).irect
            raw=pixels.samples
            def empty(y,left,right):
                base=(y-pixels.y)*pixels.stride
                strip=raw[base+3*(left-pixels.x):base+3*(right-pixels.x)]
                return strip==b'\xff'*len(strip)
            if any(not (empty(y,pixels.x,g.x0) and empty(y,g.x1,pixels.x+pixels.width))
                   for y in range(pixels.y,pixels.y+pixels.height) if not m.y0<=y<m.y1):
                out.append(block);continue
        out[-1]=dict(math,box=list(combined))
    return out


def _grid_only(page, clip, table):
    """Prove that a candidate crop contains only the same editable ruled grid.
    Page-wide snapping can move an edge when another table is a few points
    away in x. Re-detect locally; do not broaden the global border tolerance.
    """
    if table.get('merges') or table.get('directions') or table.get('uncertain_cell_direction'):return False
    if any(clip.intersects(a.rect) for a in page.annots()):return False
    if any(clip.intersects(w.rect) for w in page.widgets()):return False
    if any(clip.intersects(rect(im['bbox'])) for im in page.get_image_info()):return False
    local=page.find_tables(clip=clip+(-.5,-.5,.5,.5)).tables
    if len(local)!=1 or local[0].extract()!=table['rows']:return False
    cells=[(rect(c),v) for row,values in zip(local[0].rows,table['rows'])
           for c,v in zip(row.cells,values) if c is not None]
    if not cells or len(cells)!=sum(map(len,table['rows'])):return False
    words=[w for w in page.get_text('words') if clip.intersects(rect(w[:4]))]
    if not words:return False
    values=[[] for _ in cells]
    for w in words:
        owners=[k for k,(cell,_) in enumerate(cells) if cell.contains(rect(w[:4]))]
        if len(owners)!=1:return False
        values[owners[0]].append(w)
    for (_,v),inside_words in zip(cells,values):
        value=' '.join(w[4] for w in sorted(inside_words,key=lambda w:(round(w[1]/3),w[0])))
        if value!=' '.join(v.split()):return False
    # A second painted copy or an overlay may have been deduplicated
    # by word extraction. Require the raw PDF paint trace per cell too.
    visible=[Counter() for _ in cells]
    for span in page.get_texttrace():
        if not clip.intersects(rect(span['bbox'])):continue
        for code,_,_,bounds in span['chars']:
            glyph=rect(bounds)
            if chr(code).isspace() or not clip.intersects(glyph):continue
            if (span['type']!=0 or span['dir']!=(1,0) or span.get('layer')
                    or span['opacity']!=1 or any(span['color'])):return False
            owners=[k for k,(cell,_) in enumerate(cells) if cell.contains(glyph)]
            if len(owners)!=1:return False
            visible[owners[0]][chr(code)]+=1
    if visible!=[count(v) for _,v in cells]:return False
    # Reject anything except text and neutral thin rectangular grid strokes.
    # In particular, keep actual illustrations, marks, shading and stamps.
    xs={x for c,_ in cells for x in (c.x0,c.x1)}
    ys={y for c,_ in cells for y in (c.y0,c.y1)}
    paths={d['seqno']:d for d in page.get_drawings() if 'seqno' in d}
    horizontal=set();vertical=set()
    for seq,(kind,bbox) in enumerate(page.get_bboxlog()):
        r=rect(bbox)
        if not clip.intersects(r):continue
        if not (clip+(-1,-1,1,1)).contains(r):return False
        if kind=='fill-text':continue
        d=paths.get(seq)
        if (kind!='fill-path' or not d or d['type']!='f' or len(d['items'])!=1
                or d['items'][0][0]!='re' or d.get('layer') or d.get('fill_opacity')!=1
                or not d.get('fill') or max(d['fill'])-min(d['fill'])>.001):return False
        r=rect(d['rect'])
        if min(r.width,r.height)>1.5:return False
        if any(min(abs(v-edge) for edge in axis)>1.5
               for v,axis in ((r.x0,xs),(r.x1,xs),(r.y0,ys),(r.y1,ys))):return False
        if r.width>3:horizontal.add(min(ys,key=lambda y:abs(y-midpoint(r).y)))
        if r.height>3:vertical.add(min(xs,key=lambda x:abs(x-midpoint(r).x)))
    return horizontal==ys and vertical==xs


def _remove_grid_echoes(page, blocks):
    tables=[b for b in blocks if b['kind']=='table']
    kept=[];removed=0;uncertain=False
    for b in blocks:
        if b.get('reason') in ('regional_graphic','unassigned_vector_region'):
            clip=rect(b['box'])
            matches=[t for t in tables if intersect(clip,rect(t['box']))]
            if matches:
                box=rect(matches[0]['box'])
                try:
                    if (len(matches)==1 and max(abs(x-y) for x,y in zip(clip,box))<=8
                            and (clip & box).get_area()>=.90*box.get_area()
                            and not any(o is not b and o is not matches[0] and intersect(clip,rect(o['box']))
                                        for o in blocks)
                            and _grid_only(page,clip,matches[0])):
                        removed+=1;continue
                except Exception:
                    # Incomplete evidence must preserve the original crop.
                    pass
                uncertain=True
        kept.append(b)
    return kept,removed,uncertain


def _touching_panels(page,box,values,cells):
    """Two *independently clipped*, complete, vertically stacked grids.
    Never split on a change of column count or unpopulated cells alone.
    """
    scopes={};scope=None
    for d in page.get_drawings(extended=True):
        if d['type']=='clip' and d['level']==0:
            scope=(tuple(d['scissor']) if len(d['items'])==1 and d['items'][0][0]=='re'
                   and not d.get('layer') else None)
            continue
        if d['type'] not in ('f','s','fs'):continue
        r=d['rect']
        if not box.intersects(r+(-.1,-.1,.1,.1)):continue
        if (d.get('level')!=1 or not scope or d['type']!='f' or len(d['items'])!=1
                or d['items'][0][0]!='re' or d.get('fill_opacity')!=1 or d.get('layer')
                or not d.get('fill') or max(d['fill'])-min(d['fill'])>.001
                or min(r.width,r.height)>1.5):return
        visible=r&rect(scope)
        if not visible.is_empty:scopes.setdefault(scope,[]).append(visible)
    if len(scopes)!=2:return
    top,bottom=sorted(map(rect,scopes),key=lambda q:q.y0)
    if (max(abs(top.x0-box.x0),abs(top.x1-box.x1),abs(top.y0-box.y0),abs(bottom.y1-box.y1))>2
            or not 0<=bottom.y0-top.y1<=1 or bottom.x0-top.x0<8 or top.x1-bottom.x1<8):return
    if any(box.intersects(rect(im['bbox'])) for im in page.get_image_info()):return
    if any(box.intersects(a.rect) for a in page.annots()) or any(box.intersects(w.rect) for w in page.widgets()):return

    def covers(parts,lo,hi):
        cursor=lo
        for a,b in sorted(parts):
            if a>cursor+1.5:return False
            cursor=max(cursor,b)
        return cursor>=hi-1.5

    result=[];boundaries=[];whole=[]
    for panel in (top,bottom):
        # The clipped table must be a complete rectangle, every rule
        # physically painted inside this scope, even through empty cells.
        local=page.find_tables(clip=panel).tables
        if len(local)!=1:return
        t=local[0];rows=t.extract()
        if (t.row_count<2 or t.col_count<2 or any(c is None for r in rows for c in r)
                or max(abs(a-b) for a,b in zip(panel,t.bbox))>1.5):return
        xs=sorted({x for row in t.rows for c in row.cells for x in (c[0],c[2])})
        ys=sorted({y for row in t.rows for c in row.cells for y in (c[1],c[3])})
        if len(xs)!=t.col_count+1 or len(ys)!=t.row_count+1:return
        edges=scopes[tuple(panel)]
        for r in edges:
            on_x=r.width<=1.5 and min(abs(midpoint(r).x-x) for x in xs)<=1.5
            on_y=r.height<=1.5 and min(abs(midpoint(r).y-y) for y in ys)<=1.5
            if not (on_x or on_y):return
        for x in xs:
            if not covers([(r.y0,r.y1) for r in edges if r.width<=1.5 and abs(midpoint(r).x-x)<=1.5],panel.y0,panel.y1):return
        for y in ys:
            if not covers([(r.x0,r.x1) for r in edges if r.height<=1.5 and abs(midpoint(r).y-y)<=1.5],panel.x0,panel.x1):return
        boundaries.append(xs)
        for i,row in enumerate(t.rows):
            for j,c in enumerate(row.cells):whole.append((rect(c),rows[i][j]))
        result.append({'kind':'table','box':list(panel),'rows':rows,'merges':[],
                       'directions':[],'uncertain_cell_direction':False,'independent_frame':True})
    # Require a genuine change of grid, not a narrow continuation aligned
    # to the upper columns. The apparent lateral spans must have no ink.
    if sum(min(abs(x-z) for z in boundaries[0])>4 for x in boundaries[1])<2:return
    unused=set(range(len(whole)))
    for i,j,c in cells:
        hits=[k for k,(local,_) in enumerate(whole) if local.contains(midpoint(c))]
        if not hits:
            outside=(midpoint(c).x<bottom.x0 and abs(c.x0-box.x0)<2 or
                     midpoint(c).x>bottom.x1 and abs(c.x1-box.x1)<2)
            if values[i][j] or c.y0<bottom.y0-2 or not outside:return
            continue
        if len(hits)!=1 or hits[0] not in unused or whole[hits[0]][1]!=values[i][j]:return
        unused.remove(hits[0])
    if unused:return
    painted=[[] for _ in whole]
    for span in page.get_texttrace():
        if not box.intersects(rect(span['bbox'])):continue
        for code,_,_,bounds in span['chars']:
            glyph=rect(bounds)
            if chr(code).isspace() or not box.intersects(glyph):continue
            if span['dir']!=(1,0) or span['type']!=0:return
            hit=[k for k,(c,_) in enumerate(whole) if c.contains(glyph)]
            if len(hit)!=1:return
            painted[hit[0]].append((glyph.x0,chr(code)))
    for ink,(_,v) in zip(painted,whole):
        if '\n' in v or ''.join(ch for _,ch in sorted(ink))!=''.join(v.split()):return
    return result


def _raster_prose(page, image, units, graphics, originals):
    """Do not capture a continuation of adjacent body prose into a raster.

    This is only an exception to the 8pt *proximity* heuristic. Never take
    text out of an overlapping graphic, a table, a plot label or a formula.
    """
    sources=[m for m in originals if rect(m['bbox'])==image]
    if len(sources)!=1 or sources[0].get('has-mask'):return
    a,b,c,d,_,_=sources[0]['transform']
    if b or c or a<=0 or d<=0:return
    near=[u for u in units if 0<=image.y0-u['box'].y1<8]
    if len(near)!=1:return
    u=near[0];r=u['box']
    if (image.y0-r.y1<2.5 or r.x0<image.x0 or r.x1>image.x1
            or not re.match(r'^[а-яёa-z]',u['text'])):return
    prev=[v for v in units if 0<=r.y0-v['box'].y1<=r.height]
    if len(prev)!=1:return
    v=prev[0];q=v['box']
    if (abs(q.x0-r.x0)>2 or abs(q.height-r.height)>.5 or q.width<.7*image.width
            or not re.search(r'[а-яёa-z]$',v['text'])):return
    if any(t['bad'] or t['rotated'] or t['bold'] or not column_candidate_text(t['text'])
           for t in (u,v)):return
    band=fitz.Rect(page.rect.x0,q.y0,page.rect.x1,image.y1)
    if any(g!=image and g.intersects(band) for g in graphics):return
    if any(x is not u and x is not v and x['box'].intersects(band) for x in units):return
    # Font metrics may understate the actual ink. Require a clear gap at
    # display-list level too, with no background, markup or invisible layer.
    if page.rotation or any(page.annots()) or any(page.widgets()):return
    for kind,bounds in page.get_bboxlog():
        mark=rect(bounds)
        if mark.is_empty or not mark.intersects(band):continue
        if kind=='fill-image' and mark==image:continue
        if kind!='fill-text' or mark.y1>image.y0-1:return
    if any(span['type']!=0 or span['opacity']!=1 or span.get('layer')
           for span in page.get_texttrace() if band.intersects(rect(span['bbox']))):return
    return u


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
    # Snapshot before any local find_tables() call resets MuPDF's table state.
    snapshots=[(rect(t.bbox),t.extract(),[(i,j,rect(c)) for i,row in enumerate(t.rows)
               for j,c in enumerate(row.cells) if c is not None]) for t in found]
    for box,vals,cells in snapshots:
        if any(intersect(box,b) for b in tables):continue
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
        # An empty ruled row or column is part of the source grid. Do not
        # infer that it is merely a visual spacer.
        if all(v is not None for row in vals for v in row):
            merges=[]
        else:
            try:panels=_touching_panels(page,box,vals,cells)
            except Exception:panels=None
            if panels:
                tables.extend(rect(p['box']) for p in panels)
                blocks.extend(panels)
                continue
            # Never reconstruct bands from populated cells alone: that
            # silently deletes empty rows/columns in grids containing merges.
            # Preserve actual merged geometry using a union grid of cell boundaries.
            xs=sorted(set(round(cr.x0,2) for _,_,cr in cells)|set(round(cr.x1,2) for _,_,cr in cells))
            ys=sorted(set(round(cr.y0,2) for _,_,cr in cells)|set(round(cr.y1,2) for _,_,cr in cells))
            grid=[['']*(len(xs)-1) for _ in range(len(ys)-1)];merges=[]
            for i,j,cr in cells:
                a,b=xs.index(round(cr.x0,2)),xs.index(round(cr.x1,2));u,v=ys.index(round(cr.y0,2)),ys.index(round(cr.y1,2))
                grid[u][a]=vals[i][j] or ''
                if b-a>1 or v-u>1:merges.append([u,a,v-1,b-1])
            vals=grid
        axes,uncertain=_cell_directions(lines,cells,vals,merges)
        tables.append(box);blocks.append({'kind':'table','box':list(box),'rows':vals,'merges':merges,
            'directions':axes,'uncertain_cell_direction':uncertain})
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
    original_images=page.get_image_info()
    for im in original_images:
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
    separate={}
    if not paths and not tables and len(graphics)<=12:
        for image in graphics:
            try:lead=_raster_prose(page,image,units,graphics,original_images)
            except (RuntimeError,ValueError,TypeError,KeyError,AttributeError):continue
            if lead is not None:separate[tuple(image)]=lead
    # Expand graphic boundaries to include labels overlapping the actual graph.
    for _ in range(3):
        for i,r in enumerate(graphics):
            attached=[u for u in units if intersect(u['box'],r) or (u['box'].x0>=r.x0-6 and u['box'].x1<=r.x1+6 and 0<=r.y0-u['box'].y1<8)]
            if tuple(r) in separate:attached=[u for u in attached if u is not separate[tuple(r)]]
            if attached:graphics[i]=union([r]+[u['box'] for u in attached]);units=[u for u in units if u not in attached]
        graphics=merge_rects(graphics,2)
    for r in graphics:
        angled=any(abs(math.degrees(math.atan2(direction[1],direction[0])))>1 and any(inside(midpoint(b),r) for c,b,*_ in chars if not c.isspace()) for chars,direction in lines)
        top=-.5 if tuple(r) in separate else -2
        blocks.append({'kind':'visual','box':list((r+(-2,top,2,2))&page.rect),'reason':'rotated_text_region' if angled else 'regional_graphic'})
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
        if any(u['bad'] or u['rotated'] or not column_candidate_text(u['text']) for u in ordered):return None
        if b['box'].x0-a['box'].x1<max(55,page.rect.width*.14):return None
        return ordered
    ordered_bands=sorted(bands,key=lambda x:(x[0].y0,x[0].x0))
    replacements=[]; i=0; ambiguous_parallel_text=False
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
            # One broad-gutter band does not establish a column reading order.
            # Keep its independent text units without implying a single sentence.
            ambiguous_parallel_text=True
            for piece in first_pair:
                replacements.append((piece['box'],[dict(piece,_parallel_fragment=True)],None))
            i+=1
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
        if ls[0].get('_parallel_fragment'):block['_parallel_fragment']=True
        if reading_order is not None:block['_column_order']=reading_order
        blocks.append(block)
    blocks.sort(key=lambda b:b.get('_column_order',(round(b['box'][1]/4),b['box'][0],0,0)))
    # Rejoin only obvious broken words in ordinary text. No guessed equations.
    out=[]
    for b in blocks:
        p=out[-1] if out else None
        if p and p['kind']==b['kind']=='paragraph' and not (p.get('_parallel_fragment') or b.get('_parallel_fragment')) and (not (p.get('_column_order') or b.get('_column_order')) or (p.get('_column_order',(None,))[:-1]==b.get('_column_order',(None,))[:-1])) and not p['heading'] and not b['heading'] and re.search(r'[а-яё]-$',p['text']) and re.match(r'^[а-яё]',b['text']) and b['box'][1]-p['box'][3]<20:
            p['text']=p['text'][:-1]+b['text'];p['box']=list(rect(p['box'])|rect(b['box']))
        else:out.append(b)
    # Coverage is audited against every non-space glyph centre. Any uncovered
    # glyph is an explicit error, never a successful silent conversion.
    uncovered=[(c,b) for c,b,*_ in allchars if not any(inside(midpoint(b),rect(o['box']),1) for o in out)]
    if uncovered:
        for c,b in uncovered:out.append({'kind':'visual','box':list(b+(-1,-1,1,1)),'reason':'uncovered_glyph_region'})
        out.sort(key=lambda b:b.get('_column_order',(round(b['box'][1]/4),b['box'][0],0,0)))
    out=_combine_formula_crops(page,out)
    out,echoes,overlay=_remove_grid_echoes(page,out)
    result={'kind':'mixed' if any(b['kind']=='visual' for b in out) else 'editable','reason':'regional_recovery:'+reason,'blocks':out,'source_chars':len(allchars),'removed_footer':bool(removed),'uncovered_glyphs':len(uncovered),'regional_recovery':True,'ambiguous_parallel_text':ambiguous_parallel_text,
            'redundant_grid_crops':echoes,'uncertain_table_overlay':overlay}
    if separate:result['separated_raster_prose_lines']=len(separate)
    return result
