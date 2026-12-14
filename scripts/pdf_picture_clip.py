"""Recognize native figure captions below an actually clipped PDF image.

get_image_info() reports the transformed source rectangle, not the PDF
graphics state's clipping path. A rectangle near the image is *not* enough:
it may belong to another object. Prove the proposed discarded strip at the
actual export resolution without editing the input PDF.
"""
import re

import fitz


_CAPTION=re.compile(r'^\s*(?:рисунок|рис\.)\s*№?\s*\d+\b',re.I)


def _clipped_strip(page, box, bottom):
    """Two contrasting image substitutions must leave the entire strip intact."""
    def pixels(p,area):
        return p.get_pixmap(matrix=fitz.Matrix(3,3),clip=area,alpha=True,annots=False).samples
    strip=fitz.Rect(box.x0,bottom,box.x1,box.y1)
    inside=fitz.Rect(box.x0,box.y0,box.x1,bottom)
    expected=pixels(page,strip)
    with fitz.open() as probe:
        # Never change an XObject in the source; it may serve many pages.
        probe.insert_pdf(page.parent,from_page=page.number,to_page=page.number,
                         links=False,annots=False,widgets=False)
        copy=probe[0]
        if copy.rect!=page.rect or pixels(copy,strip)!=expected:return False
        images=copy.get_image_info(xrefs=True)
        hits=[im for im in images if fitz.Rect(im['bbox'])==box]
        if len(hits)!=1 or hits[0].get('has-mask'):return False
        xref=hits[0]['xref']
        if not xref or sum(im['xref']==xref for im in images)!=1:return False
        # A no-op replacement or unrelated object cannot be evidence.
        seen=[]
        for color in ((255,0,255),(0,255,0)):
            marker=fitz.Pixmap(fitz.csRGB,(0,0,1,1))
            marker.set_pixel(0,0,color)
            copy.replace_image(xref,pixmap=marker)
            if pixels(copy,strip)!=expected:return False
            seen.append(pixels(copy,inside))
        return seen[0]!=seen[1]


def _bottom(page, image, blocks):
    box=fitz.Rect(image['box'])
    if not (80<=box.width<=1200 and 60<=box.height<=1200 and page.rect.contains(box)):return
    neighbours=[b for b in blocks if b is not image and fitz.Rect(b['box']).intersects(box)]
    if not neighbours or any(b['kind']!='paragraph' for b in neighbours):return
    neighbours.sort(key=lambda b:b['box'][1])
    if not _CAPTION.match(neighbours[0]['text']):return
    if sum(bool(_CAPTION.match(line)) for b in neighbours for line in b['text'].splitlines())!=1:return
    top=neighbours[0]['box'][1]
    if not box.y0+box.height*.6<=top<box.y1-3:return
    if any(a['box'][3]>b['box'][1] for a,b in zip(neighbours,neighbours[1:])):return
    if any(page.annots()) or any(page.widgets()) or page.rotation:return
    images=page.get_image_info()
    if len(images)>10 or sum(m['width']*m['height'] for m in images)>24_000_000:return
    original=[m for m in images if fitz.Rect(m['bbox'])==box]
    if len(original)!=1:return
    a,b,c,d,_,_=original[0]['transform']
    if b or c or a<=0 or d<=0:return
    # Ignore the other edges: preserve the entire original lateral extent.
    ends=set()
    for path in page.get_drawings(extended=True):
        if (path['type']!='clip' or len(path['items'])!=1 or
                path['items'][0][0]!='re' or path.get('layer')):continue
        clip=fitz.Rect(path['scissor'])
        if (abs(clip.y0-box.y0)<1 and (clip & box).width>=box.width*.75
                and 3<=top-clip.y1<=40):ends.add(clip.y1)
    if len(ends)!=1:return
    end=ends.pop()+1  # retain the antialiased edge; stay clear of all text
    if any(span['type']!=0 or span['opacity']!=1 or span.get('layer')
           for span in page.get_texttrace() if box.intersects(fitz.Rect(span['bbox']))):return
    if _clipped_strip(page,box,end):return end


def separate_clipped_captions(page, blocks):
    """Tighten only a proven non-painting lower edge, before overlap merging."""
    found=0
    for image in blocks:
        if image.get('reason')!='source_image':continue
        try:bottom=_bottom(page,image,blocks)
        except (RuntimeError,ValueError,TypeError,KeyError,OverflowError,AttributeError):
            # Unsupported or inconsistent clipping remains a visual under review.
            continue
        if bottom is not None:
            image['box'][3]=bottom
            found+=1
    return found
