"""Preserve physically flat native math symbols inside ordinary prose.

Only unambiguous Unicode letters survive; this is not equation recognition.
Printed operators, lowered spans, stacked symbols and unsupported glyphs
remain under the existing visual-preservation and audit rules.
"""
import re
import fitz


def flat_inline_letters(lines, page, conflicting):
    if len(lines)!=1 or page.rotation:return False
    box,text,_,_,raw=lines[0]
    spans=[s for s in raw if s['text'].strip()]
    if not 3<=len(spans)<=20 or len(text)>300:return False
    if not all(c.isprintable() for c in text):return False
    if re.search(r'[=≠≤≥<>≈∑∫√∏\ufffd\ue000-\uf8ff]',text):return False
    base_y=spans[0]['origin'][1]
    base_size=spans[0]['size']
    plain=[];has_math=False;right=None
    for s in spans:
        left,y=s['origin'];value=s['text'].strip()
        if (s['flags']&1 or abs(y-base_y)>.25 or abs(s['size']-base_size)>.25
                or right is not None and left<right-.5):return False
        right=s['bbox'][2]
        if 'math' in s['font'].lower() or any(ord(c)>=0x1d400 for c in value):
            if not all(0x1d400<=ord(c)<=0x1d6a5 and c.isalpha() for c in value):return False
            has_math=True
        else:plain.append(value)
    if not has_math or len(re.findall(r'[A-Za-zА-Яа-яЁё]{2,}',' '.join(plain)))<5:return False
    if any(box.intersects(r) for r in conflicting):return False
    if any(box.intersects(a.rect) for a in page.annots()) or any(box.intersects(w.rect) for w in page.widgets()):return False
    # Match the visible glyph stream, rather than trusting extracted Unicode
    # alone: reject hidden duplicate layers, other ink or overlapping lines.
    visible=[]
    for kind,bounds in page.get_bboxlog():
        if kind!='fill-text' and box.intersects(fitz.Rect(bounds)):return False
    for span in page.get_texttrace():
        if not box.intersects(fitz.Rect(span['bbox'])):continue
        for code,_,_,bounds in span['chars']:
            glyph=fitz.Rect(bounds)
            ch=chr(code)
            if ch.isspace() or not box.intersects(glyph):continue
            if (span['type']!=0 or span['opacity']!=1 or span.get('layer')
                    or span['dir']!=(1,0) or not box.contains(glyph)):return False
            visible.append((glyph.x0,ch))
    return ''.join(ch for _,ch in sorted(visible))==''.join(text.split())
