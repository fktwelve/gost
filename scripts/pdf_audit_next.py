"""Offline PDF-to-DOCX check, independent of the importer's own coverage report.

This does not certify reading order for complicated PDF geometry. Horizontal
source lines absent from the editable result and angled lines are reported by
page. No OCR. Numbered OMML has a separate local check. Includes reproducible 11-page fixture.
"""
from collections import Counter
from io import BytesIO
from pathlib import Path
import argparse,json,re,math
import fitz
from docx import Document
from engine_py.fkgost.opc import Package,W,M,children,first
from engine_py.fkgost.analyze import visible_text
from scripts.pdf_import import convert
from scripts.pdf_math_audit import equation_evidence
from scripts.pdf_text_paint import unverified_text_paint


def compact(s):return ' '.join(s.split())
def physical_footers(pdf):
    """Independent word-based page-number evidence; no importer flags trusted."""
    candidates=[]
    for i,page in enumerate(pdf):
        words=page.get_text('words')
        bottom=[]
        for w in words:
            if not re.fullmatch(r'\d{1,4}',w[4]) or int(w[4])!=i+1 or w[1]<page.rect.height*.90:continue
            mid=(w[0]+w[2])/2
            if abs(mid-page.rect.width/2)>page.rect.width*.08:continue
            # Independently check the terminal band with word and object bounds.
            band=w[1]-20
            if any(q!=w and q[3]>band for q in words):continue
            if any(x['rect'].y1>band for x in page.get_drawings()) or any(x['bbox'][3]>band for x in page.get_image_info()):continue
            bottom.append((w[4],w[0],w[1],mid))
        candidates.append(bottom)
    verified=[{(v,round(x,1),round(y,1)) for v,x,y,mid in c
             if any(abs(mid-mm)<8 and abs(y-yy)<3
                    for j in (i-1,i+1) if 0<=j<len(candidates)
                    and abs(pdf[i].rect.height-pdf[j].rect.height)<=2
                    and abs(pdf[i].rect.width-pdf[j].rect.width)<=2
                    for _,_,yy,mm in candidates[j])} for i,c in enumerate(candidates)]
    possible=[{(v,round(x,1),round(y,1)) for v,x,y,_ in c}-verified[i]
              for i,c in enumerate(candidates)]
    return verified,possible


# Preserve leading zeros, signed quantities and exact punctuation. A decimal
# fragment is not an independent occurrence of either integer component.
TOKEN=re.compile(r'[+−-]?\d+(?:[.,]\d+)*(?:[eE][+-]?\d+)?|[^\W\d_]+|[^\s]',re.U)


def _rows(node):
    return [[compact(visible_text(c)) for c in children(row,W,'tc')] for row in children(node,W,'tr')]


def _block_text(node):
    if node.localName=='tbl':
        return compact(' '.join(t for row in _rows(node) for t in row))
    return compact(visible_text(node))


def _partition(nodes, count, ranges, anchors):
    """Use only the ordinal boundaries, NEVER text, matches or importer verdicts.
    Without a sidecar, use explicit Word breaks or unique paragraph anchors.
    An inferred partition remains REVIEW; it cannot certify actual pagination.
    """
    starts=[0]
    for i,node in enumerate(nodes):
        if node.localName!='p':continue
        before=first(first(node,W,'pPr'),W,'pageBreakBefore')
        if before is not None and before.getAttributeNS(W,'val') not in ('0','false','off') and i:
            starts.append(i)
        if any(br.getAttributeNS(W,'type')=='page' for br in node.getElementsByTagNameNS(W,'br')):
            starts.append(i+1)
    if ranges is not None:
        pos=0
        valid=isinstance(ranges,(list,tuple)) and len(ranges)==count
        if valid:
            for pair in ranges:
                if not (isinstance(pair,(list,tuple)) and len(pair)==2 and
                        all(type(k) is int for k in pair) and pair[0]==pos and pos<pair[1]<=len(nodes)):
                    valid=False;break
                pos=pair[1]
        if valid and pos==len(nodes) and set(starts).issubset({a for a,_ in ranges}):
            return [nodes[a:b] for a,b in ranges], 'source_spans'
        return [[] for _ in range(count)],'invalid_spans'
    if len(starts)==count and all(x<y for x,y in zip(starts,starts[1:]+[len(nodes)])):
        return [nodes[a:b] for a,b in zip(starts,starts[1:]+[len(nodes)])], 'explicit'
    values=[_block_text(node) for node in nodes]
    cuts=[0]
    for anchor in anchors[1:]:
        found=[j for j,t in enumerate(values) if anchor and t==anchor]
        if len(found)!=1 or found[0]<=cuts[-1]:return [[] for _ in range(count)],'unresolved'
        cuts.append(found[0])
    return [nodes[a:b] for a,b in zip(cuts,cuts[1:]+[len(nodes)])], 'inferred'


def _table_check(page, nodes, validated=None, source_ids=None):
    """Re-read positions from the PDF. Do not compare against importer rows.
    Geometry from MuPDF is a shared dependency; this is not a second renderer.
    No inference of an empty cell from the adjacent text. Merges stay REVIEW.
    """
    actual=[n for n in nodes if n.localName=='tbl']
    if not page.get_drawings():return bool(actual),0
    try:
        grids=[t for t in page.find_tables().tables if t.col_count>=2]
        # Count source repetitions even on pages where output is damaged.
        # This is only an ambiguity veto; it never replaces word-level checks.
        if source_ids is not None:
            try:
                for g in grids:
                    key=tuple(tuple(compact(c or '') for c in r) for r in g.extract())
                    source_ids[key]+=1
            except Exception:
                source_ids[None]+=1
        if len(grids)!=len(actual):return True,len(grids)
        if not grids:return False,0
        words=page.get_text('words')
        # Trace glyph centres independently of the importer's line-level rules.
        angled=[]
        for span in page.get_texttrace():
            dx,dy=span['dir']
            if dx>.9998 and abs(dy)<=.01745:continue
            axis=('btLr' if dy<0 else 'tbRl') if abs(dx)<1e-4 and abs(abs(dy)-1)<1e-4 else 'unknown'
            for cp,_,_,(l,t,r,b) in span['chars']:
                if not chr(cp).isspace():angled.append(((l+r)/2,(t+b)/2,axis))
        for grid,table in zip(grids,actual):
            rows=_rows(table)
            if len(rows)!=grid.row_count or any(len(row)!=grid.col_count for row in rows):
                return True,len(grids)
            if any(table.getElementsByTagNameNS(W,k) for k in ('gridSpan','vMerge','hMerge','gridBefore','gridAfter')):
                return True,len(grids)
            xml_rows=children(table,W,'tr')
            for i,row in enumerate(grid.rows):
                xml_cells=children(xml_rows[i],W,'tc')
                for j,cell in enumerate(row.cells):
                    if cell is None:return True,len(grids)
                    x0,y0,x1,y1=cell
                    axes={v for x,y,v in angled if x0<=x<x1 and y0<=y<y1}
                    directions=xml_cells[j].getElementsByTagNameNS(W,'textDirection')
                    actual_axis=directions[0].getAttributeNS(W,'val') if directions else 'lrTb'
                    if (len(directions)>1 or 'unknown' in axes or len(axes)>1
                            or actual_axis!=next(iter(axes),'lrTb')):return True,len(grids)
                    inside=[w for w in words if x0<=(w[0]+w[2])/2<x1 and y0<=(w[1]+w[3])/2<y1]
                    source=compact(' '.join(w[4] for w in sorted(inside,key=lambda w:(round(w[1]/3),w[0]))))
                    if source!=rows[i][j]:return True,len(grids)
        if validated is not None:validated.extend(grids)
        return False,len(grids)
    except Exception:
        if source_ids is not None:source_ids[None]+=1
        return True,None


def _unassigned_grid_strokes(page, grids):
    """Add a REVIEW if a stroked path is not a ruled edge of a verified grid.

    The cell map proves editable words, not graphic marks. A line crossing a
    cell or sitting outside all table rules is not automatically table ink.
    Only finite straight segments and closed rectangular edges can be
    assigned. This is additive; no verdict can improve because of it.
    """
    if not grids:
        return 0
    try:
        # Keep each table separate. An edge spanning adjacent cells is OK;
        # joining the end of one physical table to another is not.
        tables = []
        for grid in grids:
            vertical, horizontal = set(), set()
            for row in grid.rows:
                for box in row.cells:
                    if box is None:
                        return 1
                    x0,y0,x1,y1 = box
                    vertical.update(((x0,y0,y1),(x1,y0,y1)))
                    horizontal.update(((y0,x0,x1),(y1,x0,x1)))
            tables.append((vertical,horizontal))

        def edge(a,b):
            for axis, constant, lo,hi in (
                    (0,(a.x+b.x)/2,min(a.y,b.y),max(a.y,b.y)),
                    (1,(a.y+b.y)/2,min(a.x,b.x),max(a.x,b.x))):
                offset = abs(a[axis]-b[axis])
                if not (offset <= .03 and hi-lo > .03):
                    continue
                # Allow up to 0.6 pt at ends/centre for stroke expansion and
                # the subdivision of Writer's published rectangular borders.
                tol = .6
                for bands in tables:
                    reach = lo
                    spans = sorted((start,stop) for pos,start,stop in bands[axis]
                                   if abs(pos-constant) <= tol)
                    for start,stop in spans:
                        if start > reach+tol:
                            break
                        if stop+tol < reach:
                            continue
                        reach = max(reach,stop)
                        if reach >= hi-tol:
                            return True
            return False

        def is_grid_path(path):
            start = end = None
            if not path['items'] or len(path['items']) > 1024:
                return False
            for item in path['items']:
                kind = item[0]
                if kind == 'l':
                    a,b = item[1:]
                    if not edge(a,b):
                        return False
                    if end != a:
                        start = a
                    end = b
                elif kind in ('re','qu'):
                    if kind == 're':
                        r = item[1]
                        vertices = (r.tl,r.tr,r.br,r.bl)
                    else:
                        q = item[1]
                        vertices = (q.ul,q.ur,q.lr,q.ll)
                    if not all(edge(a,b) for a,b in zip(vertices,vertices[1:]+vertices[:1])):
                        return False
                    start = end = None
                else:
                    return False
            return not path.get('closePath') or start is None or start == end or edge(end,start)

        paths = page.get_drawings()
        if len(paths) > 2048:
            return 1
        pending = 0
        for path in paths:
            if path['type'] not in ('s','fs') or path.get('stroke_opacity') == 0:
                continue
            thickness = path['width']
            if thickness is None or not math.isfinite(thickness) or thickness < 0:
                pending += 1
                continue
            # A horizontal/vertical path has a zero-area geometry rectangle.
            # Expand it before testing the page intersection. A white stroke
            # may cover existing glyphs, so do not simply ignore light colors.
            pad = max(.1,thickness/2)
            painted = fitz.Rect(path['rect'])+(-pad,-pad,pad,pad)
            if page.rect.intersects(painted) and not is_grid_path(path):
                pending += 1
        return pending
    except Exception:
        return 1


def _signature(table):
    return tuple(tuple(r) for r in _rows(table))


def _projection(page, group, grids, signatures, source_lines, scope, raw_error):
    """Additional proof for horizontal rectangular grids in the raw import.
    Check cell ownership from whole PDF words, not just centres. A table
    marker separates two external text slots only after every cell matches.
    Never clear a raw audit flag. This proves neither picture order nor layout.
    """
    proof={'cell_map':'UNRESOLVED','cell_count':0,'identity':'UNRESOLVED',
           'external_flow':'UNRESOLVED','raw_order_explained':False}
    if not grids or scope not in ('explicit','source_spans') or page.rotation:return proof
    try:
        tables=[n for n in group if n.localName=='tbl']
        if len(tables)!=len(grids):return proof
        # Reject parallel/overlapping tables, merged or indirect XML, and any
        # change to a cell boundary, including the empty parts of a grid.
        if any(a.bbox[3]>b.bbox[1] for a,b in zip(grids,grids[1:])):return proof
        cells=[]; expected={}
        for k,(g,t) in enumerate(zip(grids,tables)):
            declared=children(t,W,'tblGrid')
            if len(declared)!=1 or len(children(declared[0],W,'gridCol'))!=g.col_count:return proof
            if (len(t.getElementsByTagNameNS(W,'tc'))!=g.row_count*g.col_count or
                    t.getElementsByTagNameNS(W,'tbl') or t.getElementsByTagNameNS(W,'drawing')
                    or t.getElementsByTagNameNS(M,'oMath')):return proof
            for i,(r,tr) in enumerate(zip(g.rows,children(t,W,'tr'))):
                for j,(box,tc) in enumerate(zip(r.cells,children(tr,W,'tc'))):
                    if box is None or len(children(tc,W,'p'))!=1:return proof
                    cells.append(((k,i,j),fitz.Rect(box)))
                    content=visible_text(tc)
                    expected[k,i,j]=[compact(s) for s in content.split('\n')] if content else []
        if len(cells)!=sum(g.row_count*g.col_count for g in grids):return proof
        words={}
        tp=page.get_textpage(flags=fitz.TEXTFLAGS_DICT & ~fitz.TEXT_PRESERVE_IMAGES)
        for word in tp.extractWORDS():
            words.setdefault((word[5],word[6]),[]).append(word)
        observed={key:[] for key in expected}
        source=[[] for _ in range(len(grids)+1)]
        found=set(); actual_lines=[];last=-1; prior=None; inversions=0
        for block in tp.extractDICT(sort=True)['blocks']:
            for j,line in enumerate(block.get('lines',[])):
                text=compact(''.join(sp['text'] for sp in line['spans']))
                ws=words.pop((block['number'],j),[])
                if text!=' '.join(w[4] for w in ws):return proof
                if not text:continue
                dx,dy=line['dir']
                if dx<.9998 or abs(dy)>.01745:return proof
                bounds=fitz.Rect(line['bbox'])
                actual_lines.append(text)
                bands=[k for k,g in enumerate(grids) if bounds.y1>g.bbox[1] and bounds.y0<g.bbox[3]]
                if not bands:
                    slot=sum(bounds.y0>=g.bbox[3] for g in grids)
                    if 2*slot<last:return proof
                    last=2*slot;source[slot].append(text)
                    continue
                if len(bands)!=1 or 2*bands[0]+1<last:return proof
                k=bands[0];last=2*k+1;found.add(k)
                fragments={}
                for word in ws:
                    hits=[key for key,box in cells if key[0]==k and box.contains(fitz.Rect(word[:4]))]
                    if len(hits)!=1:return proof
                    key=hits[0]
                    if prior and key<prior:
                        if key[:2]!=prior[:2]:return proof
                        inversions+=1
                    prior=key;fragments.setdefault(key,[]).append(word[4])
                for key,parts in fragments.items():observed[key].append(' '.join(parts))
        if words or actual_lines!=source_lines or len(found)!=len(grids) or observed!=expected:return proof
        proof.update(cell_map='MATCH',cell_count=len(cells),within_row_inversions=inversions)
        if any(signatures[_signature(t)]!=1 for t in tables):
            proof['identity']='NONUNIQUE'
            return proof
        proof['identity']='UNIQUE_IN_OUTPUT'
        output=[[]]
        for n in group:
            if n.namespaceURI!=W or n.localName not in ('p','tbl'):return proof
            if n.localName=='tbl':output.append([])
            else:output[-1].append(_block_text(n))
        # Keep slot boundaries out of user text: no literal sentinel can spoof
        # a table. Exact strings also preserve signs, zeros and punctuation.
        external=all(compact(' '.join(a))==compact(' '.join(b)) for a,b in zip(source,output))
        proof.update(external_flow='MATCH' if external else 'CONFLICT',
                     raw_order_explained=bool(external and inversions and raw_error))
    except Exception:
        # Unreadable geometry must never be treated as positive evidence.
        pass
    return proof


def _frame_cells(page,frame,table):
    """Measure complete ink bands at 288 dpi. Do not use the importer's grid."""
    if frame.width*frame.height>180000:return
    img=page.get_pixmap(matrix=fitz.Matrix(4,4),clip=frame,colorspace=fitz.csGRAY,alpha=False)
    mask=img.samples.translate(bytes(int(x<239) for x in range(256)))
    w,h=img.width,img.height
    def axes(vertical):
        n,length,origin=(w,h,img.x) if vertical else (h,w,img.y)
        bands=[]
        for i in range(n):
            line=mask[i::w] if vertical else mask[i*w:(i+1)*w]
            if sum(line)<length*.98:continue
            if bands and i==bands[-1][-1]+1:bands[-1].append(i)
            else:bands.append([i])
        if (len(bands)<3 or bands[0][0]>2 or bands[-1][-1]<n-3
                or any(not 2<=len(b)<=7 for b in bands)):return []
        return [(origin+(b[0]+b[-1]+1)/2)/4 for b in bands]
    xs,ys=axes(True),axes(False)
    # Partial additional rules (including merged borders) and overlays
    # are not explained by a complete rectangular lattice.
    for d in page.get_drawings():
        q=d['rect']&frame
        if q.is_empty:continue
        if d['type']!='f' or len(d['items'])!=1 or d['items'][0][0]!='re':return
        if not (q.width<=1.5 and any(abs((q.x0+q.x1)/2-v)<1.5 for v in xs)
                or q.height<=1.5 and any(abs((q.y0+q.y1)/2-v)<1.5 for v in ys)):return
    rows=_rows(table)
    if not xs or not ys or len(rows)!=len(ys)-1 or any(len(row)!=len(xs)-1 for row in rows):return
    if any(table.getElementsByTagNameNS(W,k) for k in ('gridSpan','vMerge','hMerge','gridBefore',
            'gridAfter','tbl','drawing','textDirection','vertAlign','br','del','ins','vanish','fldSimple','instrText')):return
    if table.getElementsByTagNameNS(M,'oMath'):return
    grids=children(table,W,'tblGrid')
    if len(grids)!=1 or len(children(grids[0],W,'gridCol'))!=len(xs)-1:return
    if len(table.getElementsByTagNameNS(W,'p'))!=(len(xs)-1)*(len(ys)-1):return
    cells=[(fitz.Rect(xs[j],ys[i],xs[j+1],ys[i+1]),v) for i,row in enumerate(rows) for j,v in enumerate(row)]
    words=[[] for _ in cells];seen=[[] for _ in cells]
    for word in page.get_text('words'):
        r=fitz.Rect(word[:4])
        if not frame.intersects(r):continue
        found=[n for n,(c,_) in enumerate(cells) if c.contains(r)]
        if len(found)!=1:return
        words[found[0]].append((r.x0,word[4]))
    for span in page.get_texttrace():
        if not frame.intersects(fitz.Rect(span['bbox'])):continue
        for code,_,_,bounds in span['chars']:
            r=fitz.Rect(bounds)
            if chr(code).isspace() or not frame.intersects(r):continue
            if span['type']!=0 or span['dir']!=(1,0) or span.get('layer') or span['opacity']!=1:return
            found=[n for n,(c,_) in enumerate(cells) if c.contains(r)]
            if len(found)!=1:return
            seen[found[0]].append((r.x0,chr(code)))
    for n,(cell,v) in enumerate(cells):
        if ' '.join(x for _,x in sorted(words[n]))!=v:return
        if ''.join(x for _,x in sorted(seen[n]))!=''.join(v.split()):return
        if not v:
            # Empty means a blank *physical* cell, not a missing text layer.
            x0,y0,x1,y1=(cell*fitz.Matrix(4,4)).irect
            if any(any(mask[(y-img.y)*w+x0+5-img.x:(y-img.y)*w+x1-5-img.x])
                   for y in range(y0+5,y1-5)):return
    return {'rows':len(ys)-1,'columns':len(xs)-1,'cells':len(cells),
            'empty':sum(not v for _,v in cells),'digits':sum(c.isdigit() for _,v in cells for c in v)}


def _frame_evidence(page,group,scope,signatures):
    """A local, additive diagnostic. It never certifies the rest of the page."""
    try:
        if page.rotation or scope not in ('explicit','source_spans'):return
        raw=[g for g in page.find_tables().tables if g.col_count>=2]
        ambiguous=[i for i,g in enumerate(raw) if any(c is None for r in g.rows for c in r.cells)]
        tables=[(i,t)for i,t in enumerate(group) if t.localName=='tbl']
        if len(ambiguous)!=1 or len(tables)!=len(raw)+1:return
        k=ambiguous[0];r=fitz.Rect(raw[k].bbox)
        (a,upper),(b,lower)=tables[k:k+2]
        if b!=a+2 or group[a+1].localName!='p' or _block_text(group[a+1]):return
        if any(group[a+1].getElementsByTagNameNS(W,n) for n in ('drawing','br','object','fldChar')):return
        if any(signatures[_signature(t)]!=1 for t in (upper,lower)):return
        if any(r.intersects(fitz.Rect(im['bbox'])) for im in page.get_image_info()):return
        if any(r.intersects(o.rect) for o in page.annots()) or any(r.intersects(o.rect) for o in page.widgets()):return
        clips=set()
        for d in page.get_drawings(extended=True):
            if d['type']!='clip' or d.get('level') or len(d['items'])!=1 or d['items'][0][0]!='re':continue
            q=d['scissor']
            if (r+(-2,-2,2,2)).contains(q) and q.height>=18:clips.add(tuple(q))
        choices=[(x,y) for x in map(fitz.Rect,clips) for y in map(fitz.Rect,clips)
                 if abs(x.y0-r.y0)<2 and abs(x.x0-r.x0)<2 and abs(x.x1-r.x1)<2
                 and 0<=y.y0-x.y1<1 and x.x0+8<y.x0<y.x1<x.x1-8 and abs(y.y1-r.y1)<2]
        if len(choices)!=1:return
        top,bottom=choices[0]
        # A true lateral cell, untagged side note or line vetoes the explanation.
        for strip in [fitz.Rect(x,bottom.y0+2,z,bottom.y1-2)
                      for x,z in ((top.x0,bottom.x0-1),(bottom.x1+1,top.x1))]:
            im=page.get_pixmap(matrix=fitz.Matrix(4,4),clip=strip,colorspace=fitz.csGRAY,alpha=False)
            if min(im.samples)<239:return
        pair=[_frame_cells(page,q,t) for q,t in ((top,upper),(bottom,lower))]
        if all(pair):return {'status':'TWO_RENDERED_GRIDS_MATCH','frames':pair,'external_order_verified':False}
    except Exception:
        return


def grid_stroke_delivery_veto(source, output, native):
    """Stop delivery of verified editable grids containing unclassified strokes.

    Diagnostics may still inspect the candidate privately. Caller promises
    not to write the tentative DOCX before this veto.
    """
    if not any(row.get('tables') for row in native):
        return
    pkg=Package(output)
    body=first(pkg.document.documentElement,W,'body')
    nodes=[n for n in children(body) if n.localName!='sectPr']
    with fitz.open(stream=source,filetype='pdf') as pdf:
        groups,_=_partition(nodes,len(pdf),[row['output_body_range'] for row in native],[])
        for page,group in zip(pdf,groups):
            if not any(n.localName=='tbl' for n in group):
                continue
            checked=[]
            _table_check(page,group,checked)
            if _unassigned_grid_strokes(page,checked):
                raise ValueError(f'Страница {page.number+1}: внутри или рядом с таблицей есть '
                                 'неподтверждённые штрихи. DOCX не создан.')


def independent_pdf_audit(source, output, *, ranges=None):
    """Check page-local content only. A match never certifies visual fidelity."""
    p=Package(output);b=first(p.document.documentElement,W,'body')
    nodes=[n for n in children(b) if n.localName!='sectPr']
    source_ids=Counter()
    signatures=Counter(_signature(n) for n in nodes if n.localName=='tbl')
    report=[]
    with fitz.open(stream=source,filetype='pdf') as pdf:
        attachments=pdf.embfile_count()
        optional_content=bool(pdf.get_ocgs())
        footers,possible_footers=physical_footers(pdf)
        lines=[];rotations=[];unsafe_pages=[]
        for i,page in enumerate(pdf):
            horizontal=[];rotated=[]
            # Independently inspect extraction metadata and original annotation
            # references. Token equality alone cannot certify unpainted text or
            # labels whose destinations disappeared during conversion.
            unsafe_layer=optional_content
            for block in page.get_text('dict',sort=True,flags=fitz.TEXTFLAGS_DICT & ~fitz.TEXT_PRESERVE_IMAGES)['blocks']:
                if block['type']!=0:continue
                for line in block['lines']:
                    if any(s['text'].strip() and (not (s.get('char_flags',0)&24)
                           or s.get('alpha')!=255 or s.get('color')==0xffffff) for s in line['spans']):
                        unsafe_layer=True
                    t=compact(''.join(s['text'] for s in line['spans']))
                    if not t:continue
                    # Margin numbers stay in BOTH independent content streams.
                    if abs(math.degrees(math.atan2(line['dir'][1],line['dir'][0])))>1:
                        rotated.append(t);continue
                    horizontal.append(t)
            lines.append(horizontal);rotations.append(rotated)
            unsafe_pages.append(unsafe_layer or bool(page.annot_xrefs()) or bool(page.get_links()))
        groups,scope=_partition(nodes,len(pdf),ranges,[r[0] if r else None for r in lines])
        for i,page in enumerate(pdf):
            group=groups[i]
            editable=compact(' '.join(_block_text(n) for n in group))
            cursor=0;missing=[];out_of_order=[]
            for t in lines[i]:
                pattern=re.compile((r'(?<!\w)' if t[0].isalnum() else '')+re.escape(t)+(r'(?!\w)' if t[-1].isalnum() else ''))
                if re.fullmatch(r'[+−-]?\d+(?:[.,]\d+)*(?:[eE][+-]?\d+)?',t):
                    pattern=re.compile(r'(?<![\w+−-])(?<!\d[.,])'+re.escape(t)+r'(?!\w|[.,]\d)')
                hit=pattern.search(editable,cursor)
                if hit:cursor=hit.end()
                elif pattern.search(editable):out_of_order.append(t)
                else:missing.append(t)
            a=TOKEN.findall(' '.join(lines[i]))
            z=TOKEN.findall(editable)
            ca,cz=Counter(a),Counter(z)
            validated=[]
            mismatch,grids=_table_check(page,group,validated,source_ids)
            unassigned_strokes=_unassigned_grid_strokes(page,validated)
            projection=None
            if grids or mismatch:
                projection=_projection(page,group,validated,signatures,lines[i],scope,
                                       out_of_order and not missing and ca==cz and a!=z)
            images=len(page.get_image_info())
            drawings=sum(len(n.getElementsByTagNameNS(W,'drawing')) for n in group)
            unknown=any(n.localName not in ('p','tbl') for n in group)
            paint_risk=unverified_text_paint(page)
            needs_review=bool(paint_risk or unsafe_pages[i] or scope not in ('explicit','source_spans') or missing or out_of_order
                           or a!=z or mismatch or not a or rotations[i] or page.rotation
                           or images or drawings or possible_footers[i] or footers[i] or unknown or unassigned_strokes)
            # This diagnostic can add a REVIEW but never clear a legacy one.
            if projection and projection['external_flow']!='MATCH':needs_review=True
            report.append({'page':i+1,'horizontal_lines':len(lines[i]),'missing_or_visual_lines':missing,
                'out_of_order_or_repeated':out_of_order,'rotated_lines':rotations[i],
                'source_images':images,'output_drawings':drawings,'source_grids':grids,
                'table_mismatch':mismatch,'table_projection':projection,'missing_token_count':sum((ca-cz).values()),
                'extra_token_count':sum((cz-ca).values()),'token_sequence_match':a==z,
                'source_page_scope':scope,'possible_footer_preserved':len(possible_footers[i]),
                'footer_candidates_omitted_from_text_audit':0,'repeated_footer_candidates':len(footers[i]),'review_required':needs_review})
            if paint_risk:report[-1]['unverified_text_paint']=True
            if unassigned_strokes:report[-1]['unassigned_grid_strokes']=unassigned_strokes
            math_proof=equation_evidence(page,group,scope)
            if math_proof:
                report[-1]['math_evidence']=math_proof
                if math_proof['status']=='UNRESOLVED':report[-1]['review_required']=True
            if images and drawings:
                from scripts.pdf_flow_audit import isolated_picture_flow
                flow=isolated_picture_flow(page,p,group,scope)
                if flow:report[-1]['isolated_picture_flow']=flow
            if mismatch:
                evidence=_frame_evidence(page,group,scope,signatures)
                if evidence:report[-1]['rendered_frame_evidence']=evidence
    # A missing/damaged repeat elsewhere must not turn a non-unique
    # source into a unique anchor merely because it now occurs once in XML.
    for group,row in zip(groups,report):
        proof=row['table_projection']
        if not proof or proof['identity']!='UNIQUE_IN_OUTPUT':continue
        counts=[source_ids[_signature(t)] for t in group if t.localName=='tbl']
        if source_ids[None] or any(n!=1 for n in counts):
            identity='NONUNIQUE' if any(n>1 for n in counts) else 'UNRESOLVED'
            proof.update(identity=identity,external_flow='UNRESOLVED',raw_order_explained=False)
            row['review_required']=True
        else:proof['identity']='UNIQUE'
    return {'pages':report,'editable_table_count':len(p.document.getElementsByTagNameNS(W,'tbl')),
        'word_math_count':len(p.document.getElementsByTagNameNS(M,'oMath')),
        'drawing_count':len(p.document.getElementsByTagNameNS(W,'drawing')),
        'status':'REVIEW' if attachments or any(r['review_required'] for r in report) else 'HORIZONTAL_TEXT_MATCH_ONLY',
        **({'attachments_not_transferred':attachments} if attachments else {}),
        'layout_verified':False}


def import_evidence(source, output, native):
    """Sanitized evidence. Keep independent and native flags in separate columns."""
    audit=independent_pdf_audit(source,output,ranges=[p.get('output_body_range') for p in native])
    importer=[p['page'] for p in native if p['review_required']]
    independent=[p['page'] for p in audit['pages'] if p['review_required']]
    raster=[p['page'] for p in native if p['kind']=='raster']
    review=sorted(set(importer+independent+raster))
    blocked=[p['page'] for p in native if p.get('footer_export_blocked')]
    preserved=[p['page'] for p in native if p.get('preserved_footer_candidate')]
    paint=[p['page'] for p in audit['pages'] if p.get('unverified_text_paint')]
    strokes=[p['page'] for p in audit['pages'] if p.get('unassigned_grid_strokes')]
    return {'status':'REVIEW' if review else audit['status'],'layout_verified':audit['layout_verified'],
            **({'attachments_not_transferred':audit['attachments_not_transferred']} if audit.get('attachments_not_transferred') else {}),
            **({'unverified_margin_omission_export_blocked':blocked} if blocked else {}),
            **({'unverified_margin_preserved':preserved} if preserved else {}),
            **({'unverified_text_paint_pages':paint} if paint else {}),
            **({'unassigned_grid_stroke_pages':strokes} if strokes else {}),
            'pages':len(native),'review_pages':review,'native_review_pages':importer,
            'independent_review_pages':independent,'raster_pages':raster,
            'editable_tables':audit['editable_table_count'],'drawings':audit['drawing_count'],
            'word_math':audit['word_math_count'],
            'numbered_math_evidence':[{'page':p['page'],**p['math_evidence']}
                                      for p in audit['pages'] if p.get('math_evidence')]}


def synthetic_pdf():
    d=fitz.open()
    for i in range(1,12):
        p=d.new_page(width=595,height=842)
        p.insert_text((60,65),f'Page {i:02} synthetic report',fontsize=14)
        p.insert_text((60,100),f'P{i:02} preceding editable text',fontsize=12)
        if i==3:
            for x in (60,220,380):p.draw_line((x,150),(x,240))
            for y in (150,180,210,240):p.draw_line((60,y),(380,y))
            for j,(a,b) in enumerate([('Parameter','Value'),('Pressure','12.34567'),('Flow','9876')]):
                p.insert_text((68,170+30*j),a,fontsize=10);p.insert_text((230,170+30*j),b,fontsize=10)
        if i==7:
            p.draw_rect(fitz.Rect(65,180,280,340),color=(0,0,0));p.draw_line((75,320),(270,200))
            pos=fitz.Point(315,260);p.insert_text(pos,'ANGLED LABEL 7',fontsize=12,morph=(pos,fitz.Matrix(30)))
        if i==11:
            p.draw_rect(fitz.Rect(392,150,432,315),color=None,fill=(1,1,0));p.insert_text((415,300),'STAMP 11',rotate=90,fontsize=12)
        p.insert_text((60,420),f'P{i:02} following editable text',fontsize=12)
        p.insert_text((290,810),str(i),fontsize=10)
    return d.tobytes()


def main():
    parser=argparse.ArgumentParser();parser.add_argument('out',type=Path);parser.add_argument('--pdf',type=Path);a=parser.parse_args();a.out.mkdir(parents=True,exist_ok=True)
    source=a.pdf.read_bytes() if a.pdf else synthetic_pdf();(a.out/'source.pdf').write_bytes(source)
    data,report=convert(source);(a.out/'imported.docx').write_bytes(data)
    independent=independent_pdf_audit(source,data,ranges=[p['output_body_range'] for p in report])
    (a.out/'import-report.json').write_text(json.dumps(report,indent=2,ensure_ascii=False));(a.out/'independent-report.json').write_text(json.dumps(independent,indent=2,ensure_ascii=False))
    print(json.dumps({'pages':len(report),'raster_pages':[r['page'] for r in report if r['kind']=='raster'],'review_pages':[r['page'] for r in independent['pages'] if r['review_required']],'editable_tables':independent['editable_table_count'],'drawings':independent['drawing_count'],'word_math':independent['word_math_count']},ensure_ascii=False))
if __name__=='__main__':main()
