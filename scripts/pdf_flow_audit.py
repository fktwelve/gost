"""One-column flow proof for PDF pages with an isolated picture.

Checks actual embedded pixels and editable text against nonoverlapping physical
bands. This is not a proof of layout equivalence or reading order inside a
picture. Partial/ambiguous proof must not change the PDF acceptance verdict.
"""
import json
import math
import fitz
from engine_py.fkgost.opc import A, M, REL, W, WP
from engine_py.fkgost.analyze import visible_text


def _compact(value):
    return ' '.join(value.split())


def _inside(item, box, padding=.1):
    return (box + (-padding,-padding,padding,padding)).contains(item)


def _picture(package, paragraph, page):
    inline=paragraph.getElementsByTagNameNS(WP,'inline')
    info=paragraph.getElementsByTagNameNS(WP,'docPr')
    links=paragraph.getElementsByTagNameNS(A,'blip')
    if len(inline)!=1 or len(info)!=1 or len(links)!=1 or paragraph.getElementsByTagNameNS(WP,'anchor'):
        return
    for crop in paragraph.getElementsByTagNameNS(A,'srcRect'):
        if any(crop.getAttribute(key) not in ('','0') for key in ('t','r','b','l')):return
    for xfrm in paragraph.getElementsByTagNameNS(A,'xfrm'):
        if any(xfrm.getAttribute(key) not in ('','0','false') for key in ('rot','flipH','flipV')):return
    if links[0].getAttributeNS(REL.rstrip('/'),'link'):return
    target=package.rels.get(package.main,{}).get(links[0].getAttributeNS(REL.rstrip('/'),'embed'))
    if target is None or target[0]!=REL+'image' or target[2]:return
    meta=json.loads(info[0].getAttribute('descr'))
    if (not isinstance(meta,dict) or meta.get('fkgost_pdf_page')!=page.number+1
            or meta.get('gray') is not False):return
    bounds=meta.get('bbox')
    if (not isinstance(bounds,list) or len(bounds)!=4 or
            any(type(n) not in (int,float) or not math.isfinite(n) for n in bounds)):return
    r=fitz.Rect(bounds)
    if r.is_empty or not page.rect.contains(r) or (r.width*3+2)*(r.height*3+2)>1_800_000:return
    data=package.parts.get(target[1],b'')
    expected=page.get_pixmap(matrix=fitz.Matrix(3,3),clip=r,alpha=False,colorspace=fitz.csRGB)
    # Lossy or unrecognized bits cannot serve as a proof. Compare bytes before
    # decoding anything; this path never allocates based on an embedded header.
    if data!=expected.tobytes('png'):return
    return r


def _stream(items):
    result=[]; text=[]
    for kind,value in items:
        if kind=='text':
            if value:text.append(value)
        else:
            if text:result.append(('text',' '.join(text)));text=[]
            result.append((kind,value))
    if text:result.append(('text',' '.join(text)))
    return result


def isolated_picture_flow(page, package, nodes, scope):
    if (page.rotation or scope not in ('explicit','source_spans') or
            not page.get_image_info()):return None
    inconclusive={'status':'UNRESOLVED','layout_verified':False}
    try:return _prove(page,package,nodes) or inconclusive
    except (ValueError,TypeError,RuntimeError,OverflowError,KeyError):return inconclusive


def _prove(page,package,nodes):
    if any(page.annots()) or any(page.widgets()) or page.get_links():return
    # A fixture qualifies only if every painted source raster/vector object is
    # accounted for by exactly one checked output crop.
    images=[fitz.Rect(item['bbox']) for item in page.get_image_info()]
    if any(r.is_empty or not page.rect.contains(r) for r in images):return
    drawn=[fitz.Rect(item['rect']) for item in page.get_drawings()]
    actual=[];pictures=[]
    for node in nodes:
        if node.localName!='p' or node.getElementsByTagNameNS(M,'oMath'):return
        t=_compact(visible_text(node))
        if not node.getElementsByTagNameNS(W,'drawing'):
            if t:actual.append(('text',t))
            continue
        if t:return
        r=_picture(package,node,page)
        if r is None or any(r.intersects(q) for q in pictures):return
        actual.append(('picture',len(pictures)))
        pictures.append(r)
    if not pictures:return
    def owners(r):
        return [i for i,q in enumerate(pictures) if _inside(r,q)]
    image_ids=[]
    for img in images:
        own=owners(img)
        if len(own)!=1 or own[0] in image_ids:return
        image_ids.extend(own)
    draws=set()
    for path in drawn:
        own=owners(path)
        if len(own)!=1:return
        draws.add(own[0])
    bands=[(r,'picture',i) for i,r in enumerate(pictures)]
    stamp_owners=set(); editable_angles=0
    raw=page.get_text('dict',flags=fitz.TEXTFLAGS_DICT & ~fitz.TEXT_PRESERVE_IMAGES)
    for block in raw['blocks']:
        for line in block.get('lines',[]):
            t=_compact(''.join(sp['text'] for sp in line['spans']))
            if not t:continue
            if '\x00' in t or '\ufffd' in t or any(0xe000<=ord(ch)<=0xf8ff for ch in t):return
            angle=abs(math.degrees(math.atan2(line['dir'][1],line['dir'][0])))
            r=fitz.Rect(line['bbox'])
            if any(r.intersects(q) for q in pictures):
                own=owners(r)
                # No ordinary lines hidden in a picture, or labels assumed to
                # be part of a graph. Allow only an isolated angled stamp.
                if (len(own)!=1 or own[0] in image_ids or own[0] in stamp_owners
                        or not 5<angle<=20):return
                stamp_owners.add(own[0])
                continue
            if angle>5:return
            if angle>1:editable_angles+=1
            bands.append((r,'text',t))
    if set(range(len(pictures)))!=set(image_ids)|stamp_owners or draws-stamp_owners:return
    bands.sort(key=lambda item:item[0].y0)
    # Even left/right disjoint regions must not share a vertical band.
    if any(a.y1>b.y0+.1 for (a,_,_),(b,_,_) in zip(bands,bands[1:])):return
    if not any(k=='text' for _,k,_ in bands):return
    expected=_stream((k,v) for _,k,v in bands)
    observed=_stream(actual)
    return {'status':'MATCH' if expected==observed else 'MISMATCH',
            'editable_lines':sum(k=='text' for _,k,_ in bands),
            'source_images':len(images),'angled_editable_lines':editable_angles,
            'pixel_checked_stamps':len(stamp_owners),'layout_verified':False}
