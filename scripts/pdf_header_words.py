"""Rejoin independently attested intra-word wraps in headings or prose.

A narrow column alone cannot distinguish "some thing" from "something".
For tables require a wider occurrence of the same heading including case, commas
and units, corroboration from neighbouring columns and a tight physical fit.
For prose require measured full lines plus a complete original word elsewhere.
Never learn from a repair or change a data row, number, unit or authored space.
"""
from collections import defaultdict
import re
import fitz


def _words(text, box, words):
    # Check actual word boundaries on each physical line, independent of
    # table.extract(). Skip merged, multi-baseline, mixed or crossing glyphs.
    inside=[]
    for word in words:
        r=fitz.Rect(word[:4])
        if not box.intersects(r):continue
        if not box.contains(r):return
        inside.append(word)
    lines=[]
    for w in sorted(inside,key=lambda w:(w[1],w[0])):
        if not lines or w[1]-lines[-1][0][1]>1:lines.append([])
        lines[-1].append(w)
    for line in lines:line.sort(key=lambda w:w[0])
    if [' '.join(w[4] for w in line) for line in lines]!=text.split('\n'):return
    if any(max(w[3] for w in a)>min(w[1] for w in b)+.2 for a,b in zip(lines,lines[1:])):return
    return lines


def _witnessed(text,box,lines,witness):
    # Forbid replacing an actual space. Remove a line break only if the
    # same two glyphs lie inside a single whole token in the witness cell.
    boundaries=set();offset=0
    for word in witness.split():
        offset+=len(word)
        boundaries.add(offset)
    result=[];removed=0;offset=0
    for i,chunk in enumerate(text.split('\n')):
        if i:
            if offset in boundaries:
                result.append('\n')
            else:
                first=lines[i-1][-1];second=lines[i][0]
                if not re.fullmatch('[А-Яа-яЁё]{4,}',first[4]):return
                if not re.fullmatch('[а-яё]{1,6},?|,',second[4]):return
                # Both lines must be centred, with the first fragment close
                # to filling the entire header cell, not a ragged list.
                for row in lines[i-1:i+1]:
                    if abs(row[0][0]+row[-1][2]-box.x0-box.x1)>4:return
                if first[2]-first[0]<box.width*.65:return
                if first[2]-first[0]+second[2]-second[0]<box.width*.83:return
                if abs((first[3]-first[1])-(second[3]-second[1]))>1:return
                removed+=1
        result.append(chunk)
        offset+=len(chunk.replace(' ',''))
    value=''.join(result)
    if removed and value.split()==witness.split():return value,removed


def restore_header_words(pdf,pages):
    candidates=defaultdict(list)
    for i,page in enumerate(pages):
        for table in page['blocks']:
            boxes=table.pop('_header_boxes',None)
            if not boxes or page.get('normalized_page_rotation'):continue
            for j,(box,text) in enumerate(zip(boxes,table['rows'][0])):
                if not re.fullmatch('[А-ЯЁ][а-яёА-ЯЁ ,\n]{7,99}',text):continue
                if any(r==0 and c==j for r,c,_ in table.get('cell_runs',[])):continue
                candidates[''.join(text.split())].append((i,table,j,fitz.Rect(box),text))
    words={};plans=defaultdict(list)
    for items in candidates.values():
        if len(items)<2 or len(items)>32:continue
        for i,table,j,box,text in items:
            if '\n' not in text:continue
            peers=[p for p in items if p[1] is not table and p[3].width>=box.width*1.35]
            if not peers or len({tuple(p[4].split()) for p in peers})!=1:continue
            def measured(index,cell,value):
                if index not in words:words[index]=pdf[index].get_text('words')
                return _words(value,cell,words[index])
            lines=measured(i,box,text)
            if not lines or not all(measured(k,b,v) for k,_,_,b,v in peers):continue
            result=_witnessed(text,box,lines,peers[0][4])
            if result:plans[i,id(table)].append((table,j,*result))
    for (i,_),entries in plans.items():
        # A lone ambiguous label or repeated copy of one label is not enough.
        if len({v for _,_,v,_ in entries})<2:continue
        page=pages[i]
        for table,j,value,removed in entries:
            table['rows'][0][j]=value
            page['rejoined_header_cells']=page.get('rejoined_header_cells',0)+1
            page['rejoined_header_breaks']=page.get('rejoined_header_breaks',0)+removed


# This is intentionally narrower than a dictionary or a hyphenation rule.
# Only already grouped ordinary paragraphs are considered. No changes inside
# table cells, math, parallel/rotated blocks, across pages or across objects.
_WRAP=re.compile(r'(?<!\S)([а-яё]{2,24})-\s+([а-яё]{2,24})(?=$|[\s,.:;!?])')
_OTHER_FORM=re.compile(r'(?=(?<!\w)([а-яё]{2,24})(?:\s*[-‐‑–—−\x00\ufffd]\s*|\s+)([а-яё]{2,24})(?!\w))',re.I)


def _physical_wrap(block, pair, width, lines, words):
    box=fitz.Rect(block['box'])
    selected=sorted((l for l in lines if box.intersects(fitz.Rect(l['bbox']))),
                    key=lambda l:l['bbox'][1])
    if not 2<=len(selected)<=5:return False
    if any(l['dir']!=(1,0) or not box.contains(fitz.Rect(l['bbox']))
           or len(l['spans'])!=1 or l['spans'][0]['flags']&1 for l in selected):return False
    content=[' '.join(l['spans'][0]['text'].split()) for l in selected]
    # Share the header audit: every physical word must be wholly owned,
    # ordered identically by both extractors and in a distinct line band.
    if ' '.join(content)!=' '.join(block['text'].split()):return False
    measured=_words('\n'.join(content),box,words)
    if not measured:return False
    for i,(a,b) in enumerate(zip(measured,measured[1:])):
        if a[-1][4]!=pair[0]+'-' or b[0][4].rstrip(',.:;!?')!=pair[1]:continue
        one,two=selected[i:i+2]
        x,y=fitz.Rect(one['bbox']),fitz.Rect(two['bbox'])
        u,v=one['spans'][0],two['spans'][0]
        if u['flags']&16 or v['flags']&16 or u['font']!=v['font'] or abs(u['size']-v['size'])>.2:return False
        if not .95*u['size']<=v['origin'][1]-u['origin'][1]<=1.8*u['size']:return False
        if x.width<width*.70 or x.x1<width*.85:return False
        if abs(x.x0-y.x0)>2 and abs(x.x0+x.x1-y.x0-y.x1)>4:return False
        # A leading numbered list / section label is not part of the word.
        prose=re.sub(r'^\d+(?:\.\d+)*[.)]?\s+','',content[i])+' '+content[i+1]
        return not re.search(r'[\d=+×÷±∑∫√*/^<>−]',prose)
    return False


def plan_prose_words(pdf,pages):
    pending=defaultdict(list);wanted=set()
    for i,page in enumerate(pages):
        if page.get('regional_recovery') or page.get('normalized_page_rotation'):continue
        for b in page['blocks']:
            if (b['kind']!='paragraph' or b.get('flat_inline_math_letters')
                    or b.get('_parallel_fragment') or b.get('_column_order') or b.get('angle_deg')):continue
            matches=list(_WRAP.finditer(b['text']))
            if len(matches)!=1:continue
            hit=matches[0]
            if len(hit[1]+hit[2])<7:continue
            pending[i].append((b,hit));wanted.add(hit[1]+hit[2])
    if not pending or len(wanted)>128:return
    witnessed=set();veto=set();plans=[]
    for i,page in enumerate(pdf):
        if page.rotation:continue
        raw=page.get_text('dict',flags=fitz.TEXTFLAGS_DICT & ~fitz.TEXT_PRESERVE_IMAGES)
        lines=[l for obj in raw['blocks'] for l in obj.get('lines',[]) if
               any(s['text'].strip() for s in l['spans'])]
        for line in lines:
            text=''.join(s['text'] for s in line['spans'])
            for a,b in _OTHER_FORM.findall(text):
                if (a+b).lower() in wanted:veto.add((a.lower(),b.lower()))
        words=page.get_text('words')
        paragraphs=[fitz.Rect(b['box']) for b in pages[i]['blocks'] if b['kind']=='paragraph']
        for w in words:
            token=w[4].rstrip(',.:;!?')
            if token in wanted and any(r.contains(fitz.Rect(w[:4])) for r in paragraphs):
                witnessed.add(token)
        for block,hit in pending.get(i,[]):
            if _physical_wrap(block,hit.groups(),page.rect.width,lines,words):
                plans.append((i,block,hit))
    # Do not let a repair become evidence for a second repair.
    for i,block,hit in plans:
        if hit.groups() in veto or hit[1]+hit[2] not in witnessed:continue
        # Headings and TOC slots are identified later. Never rewrite a
        # heading or even a paragraph split/combined during that pass.
        before=block['text']
        block['_prose_plan']=(before,before[:hit.end(1)]+before[hit.start(2):])
