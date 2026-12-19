"""Editable prose around independently clipped, non-decodable PDF math.

Some subset fonts expose strings like !"# for *visible* variables. Neither
those strings nor guessed equations belong in Word. Keep the 216-dpi source
ink inline, in its original text slot, only with a clean rectangular witness.
All such pages still require review.
"""
from collections import Counter
from io import BytesIO
import json
import re

import fitz
from docx.shared import Pt
from docx.oxml import OxmlElement
from docx.oxml.ns import qn


def _centre(bounds):
    r=fitz.Rect(bounds)
    return (r.tl+r.br)*.5


def _source_ink(page,rect):
    pix=page.get_pixmap(matrix=fitz.Matrix(3,3),clip=rect,alpha=False,colorspace=fitz.csRGB)
    # No neighbouring glyph, grid line or clipped-off stroke on any edge.
    data=pix.samples;step=pix.stride
    if (min(data)==255 or min(data[:step])<255 or min(data[-step:])<255
            or any(min(data[i::step])<255 for i in (0,1,2,step-3,step-2,step-1))):
        return
    return pix.tobytes('png')


def _mixed_line(page,block,blocks,clips,lines,traces,strokes):
    band=fitz.Rect(block['box'])
    boxes=sorted([c for c in clips if band.contains(_centre(c))],key=lambda c:c.x0)
    if not 1<=len(boxes)<=3 or any(b.x0<a.x1 for a,b in zip(boxes,boxes[1:])):return
    zone=fitz.Rect(band)
    for c in boxes:zone|=c
    if any(c.intersects(fitz.Rect(b['box'])) for b in blocks if b is not block for c in boxes):return
    if any(c.intersects(zone) and c not in boxes for c in clips):return
    if any(zone.intersects(r) for r in strokes):return
    external=[];internal=[[] for c in boxes]
    def owner(r):
        return next((k for k,c in enumerate(boxes) if c.contains(_centre(r))),-1)
    for line in lines:
        for s in line['spans']:
            ink=[g for g in s['chars'] if g['c'].strip()]
            if not ink or not any(zone.contains(_centre(g['bbox'])) for g in ink):continue
            if line['dir']!=(1,0) or not all(zone.contains(_centre(g['bbox'])) for g in ink):return
            slots={owner(g['bbox']) for g in ink}
            if len(slots)!=1:return
            k=slots.pop()
            text=''.join(g['c'] for g in s['chars'])
            if k>=0:
                internal[k].append((s,ink))
            else:
                # A following punctuation mark may have a fractional blank
                # left side bearing inside the clip. Verify the pixel edge too.
                for g in ink:
                    r=fitz.Rect(g['bbox'])
                    if any(c.intersects(r) and not (g['c'] in '.,;' and c.x1-r.x0<=.35)
                           for c in boxes):return
                if (re.search(r'symbol|math',s['font'],re.I) or s['flags']&17
                        or re.search(r'[\ufffd\ue000-\uf8ff]|[!"#$%&]{2,}',text)):return
                external.append((s,text))
    # Exactly one ordinary baseline, with genuine prose, outside the clips.
    if not external or not re.search(r'[^\W\d_]{3,}',' '.join(t for s,t in external)):return
    base=external[0][0]['origin'][1]
    if any(abs(s['origin'][1]-base)>.25 or not 9<=s['size']<=17 for s,t in external):return
    if any(not c.y0+3<base<c.y1 or c.y1-base>8 for c in boxes):return
    shifts={round((c.y1-base)*2) for c in boxes}
    if len(shifts)!=1 or not 1<=next(iter(shifts))<=16:return
    if sum(c.width for c in boxes)>.85*zone.width:return
    # A short symbol and its independently lowered, smaller index both
    # decode as punctuation. A quote, ordinary text, a baseline run, a
    # formula with an uncertain bar or a legitimate decimal is not enough.
    for spans in internal:
        if len(spans)!=2:return
        (a,upper),(b,lower)=sorted(spans,key=lambda pair:pair[1][0]['origin'][0])
        x,y=upper[0]['origin'];u,v=lower[0]['origin']
        if (len(upper)!=1 or not 1<=len(lower)<=4 or abs(y-base)>1.2
                or a['font']!=b['font'] or not 9<=a['size']<=17
                or not .45<=b['size']/a['size']<=.80
                or not 1.5<=v-y<=6 or not -.4<=u-upper[-1]['bbox'][2]<=4
                or any(g['c'] not in '!\"#$%&' for g in upper+lower)):return
    # The paint trace must independently account for each extracted glyph,
    # including repetitions. Reject hidden text, overlays and mixed slots.
    counts=[Counter() for _ in boxes+[None]]
    for s in traces:
        for code,_,_,bounds in s['chars']:
            if not zone.contains(_centre(bounds)) or chr(code).isspace():continue
            if s['type']!=0 or s['opacity']!=1 or s['dir']!=(1,0) or s.get('layer'):return
            k=owner(bounds)
            counts[k][chr(code)]+=1
    if counts[:-1]!=[Counter(g['c'] for s,ink in group for g in ink) for group in internal]:return
    if counts[-1]!=Counter(c for s,t in external for c in t if not c.isspace()):return
    parts=[]
    for s,t in external:
        parts.append((s['bbox'][0],s['bbox'][2],re.sub(r'\s+',' ',t)))
    for c in boxes:
        png=_source_ink(page,c)
        if not png:return
        parts.append((c.x0,c.x1,(list(c),png,base)))
    parts.sort(key=lambda t:t[0])
    runs=[];last=None
    for start,end,chunk in parts:
        if last is not None:
            gap=start-last
            if gap<-1 or gap>36:return
            if gap>2 and not (isinstance(chunk,str) and re.match(r'[\s.,;:!?)]',chunk)
                            or isinstance(runs[-1],str) and runs[-1].endswith(' ')):
                runs.append(' ')
        last=end
        if runs and isinstance(chunk,str) and isinstance(runs[-1],str):
            runs[-1]=re.sub(' +',' ',runs[-1]+chunk)
        else:runs.append(chunk)
    if isinstance(runs[0],str):runs[0]=runs[0].lstrip()
    if isinstance(runs[-1],str):runs[-1]=runs[-1].rstrip()
    # Do not discard any glyph or introduce a second copy of any token.
    original=block['text']
    if Counter(c for c in original if not c.isspace())!=sum(counts,Counter()):return
    return runs


def recover_inline(page,blocks):
    """Regional recovery only. Ambiguous regions stay exactly as imported."""
    if page.rotation or not any(b['kind']=='paragraph' and re.search(r'[!"#$%&]\s+[!"#$%&]',b['text'])
                                for b in blocks):return
    if any(page.annots()) or any(page.widgets()) or page.get_image_info():return
    clips=[d['scissor'] for d in page.get_drawings(extended=True)
           if d['type']=='clip' and d['level']==0 and len(d['items'])==1 and d['items'][0][0]=='re'
           and not d.get('layer') and 6<=d['scissor'].width<=40 and 10<=d['scissor'].height<=26
           and page.rect.contains(d['scissor'])]
    if not clips or len(clips)>200:return
    raw=page.get_text('rawdict',flags=fitz.TEXTFLAGS_RAWDICT & ~fitz.TEXT_PRESERVE_IMAGES)
    lines=[line for b in raw['blocks'] for line in b.get('lines',[])]
    traces=page.get_texttrace()
    strokes=[fitz.Rect(d['rect'])+(-.01,-.01,.01,.01) for d in page.get_drawings()]
    updates=[]
    for b in blocks:
        if b['kind']!='paragraph' or b.get('heading'):continue
        if b.get('angle_deg') or b.get('_parallel_fragment') or b.get('_column_order'):continue
        runs=_mixed_line(page,b,blocks,clips,lines,traces,strokes)
        if runs:updates.append((b,runs))
    for b,runs in updates:
        b.update(kind='inline_prose',inline_runs=runs)


def add_inline(doc,page,block):
    # In Writer w:position on a drawing is ignored. Baseline the adjacent
    # text instead. All crops must require the same bounded shift.
    coords,_,base=next(chunk for chunk in block['inline_runs'] if not isinstance(chunk,str))
    shift=round((coords[3]-base)*2)
    p=doc.add_paragraph()
    for chunk in block['inline_runs']:
        if isinstance(chunk,str):
            if chunk:
                run=p.add_run(chunk)
                pos=OxmlElement('w:position');pos.set(qn('w:val'),str(shift))
                run._r.get_or_add_rPr().append(pos)
            continue
        coords,png,base=chunk
        r=fitz.Rect(coords);run=p.add_run()
        shape=run.add_picture(BytesIO(png),width=Pt(r.width),height=Pt(r.height))
        for edge in ('distL','distR','distT','distB'):shape._inline.set(edge,'0')
        shape._inline.docPr.set('name','PDF inline formula')
        shape._inline.docPr.set('descr',json.dumps({'fkgost_pdf_page':page.number+1,'bbox':coords,
                                                     'gray':False,'baseline':base},separators=(',',':')))
    return p
