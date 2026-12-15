"""Conservative native PDF import. Keeps uncertain regions visually, never OCRs or guesses values.
The output is an ordinary DOCX, passed to the shared formatter separately.
PyMuPDF/python-docx are optional local import dependencies, NOT core dependencies.
"""
from collections import Counter
from io import BytesIO
from pathlib import Path
import argparse,json,re
import fitz
from docx import Document
from docx.shared import Mm,Pt
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_ROW_HEIGHT_RULE
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

MAX_PAGES=60
MAX_INPUT=20*1024*1024
MAX_OUTPUT=20*1024*1024
MATH=re.compile(r'[\ufffd\ue000-\uf8ff∫∑√∏𝑎-𝝿]')
def chars(s):return Counter(c for c in s if not c.isspace() and c!='\x00')
FOOTER=re.compile(r'(?:\d{1,4}[а-яa-z]?|[ivxlcdm]{1,6}|[А-ЯA-Z]-\d{1,4})',re.I)
def contained(a,b,tol=2):return a.x0>=b.x0-tol and a.y0>=b.y0-tol and a.x1<=b.x1+tol and a.y1<=b.y1+tol
def union(rects):
    r=fitz.Rect(rects[0])
    for q in rects[1:]:r|=fitz.Rect(q)
    return r

def _script_runs(cell,value,lines,words):
    """Repair only a small lowered span directly attached to its base letter.
    A table extractor may sort the span below the whole formula. Keep all
    physical line boundaries and require a second, word-based ordering.
    """
    if '\n' not in value or '\x00' in value or '\ufffd' in value:return
    def owned(box):
        x0,y0,x1,y1=box
        return cell.contains(fitz.Point((x0+x1)/2,(y0+y1)/2))
    selected=[line for line in lines if owned(line['bbox'])]
    selected.sort(key=lambda l:l['bbox'][1])
    runs=[];text=[];previous_y=None
    for line in selected:
        spans=[s for s in line['spans'] if s['text'].strip()]
        if not spans:continue
        if line['dir']!=(1,0) or not contained(fitz.Rect(line['bbox']),cell,1):return
        size=spans[0]['size'];y=spans[0]['origin'][1]
        if size<=0 or previous_y is not None and y-previous_y<size*.75:return
        previous_y=y
        if text:runs.append(('\n',False))
        line_runs=[]
        for i,s in enumerate(spans):
            if s['flags']&1:return
            v=s['text'];dy=s['origin'][1]-y;ratio=s['size']/size
            gap=s['origin'][0]-spans[i-1]['bbox'][2] if i else 0
            if gap<-.35 or gap>.35:return
            if .60<=ratio<=.78 and .045<=dy/size<=.30:
                if (not i or line_runs[-1][1] or not re.search(r'(?<!\w)[^\W\d_]{1,2}$',line_runs[-1][0])
                        or not v.rstrip().isalnum() or len(v.rstrip())>5):return
                line_runs.append((v.rstrip(),True))
                if v!=v.rstrip():line_runs.append((v[len(v.rstrip()):],False))
            elif abs(dy)<=.25 and abs(ratio-1)<=.03:
                line_runs.append((v,False))
            else:return
        line_runs[0]=(line_runs[0][0].lstrip(),False)
        if not line_runs[-1][1]:line_runs[-1]=(line_runs[-1][0].rstrip(),False)
        runs.extend((v,sub) for v,sub in line_runs if v)
        text.append(''.join(v for v,sub in line_runs))
    if not any(sub for v,sub in runs):return
    joined='\n'.join(text)
    if chars(value)!=chars(joined) or len(text)>=len(value.splitlines()):return
    inside=[w for w in words if owned(w[:4])]
    if any(not contained(fitz.Rect(w[:4]),cell,1) for w in inside):return
    ordered=[w[4] for w in sorted(inside,key=lambda w:(round(w[1]/3),w[0]))]
    if joined.split()!=ordered:return
    return runs


def _inspect_page_strict(page):
    raw=page.get_text('dict',flags=fitz.TEXTFLAGS_DICT & ~fitz.TEXT_PRESERVE_IMAGES)
    words=page.get_text('words',sort=True)
    source=page.get_text('text',sort=True)
    pagebox=page.rect
    # Segment isolated margin numbers for body analysis; restore original digits at emission.
    try:from .pdf_regions import column_candidate_text, source_page_footer
    except ImportError:from pdf_regions import column_candidate_text, source_page_footer
    footer=[]
    for b in raw['blocks']:
        if b['type']!=0:continue
        ss=''.join(s['text'] for l in b['lines'] for s in l['spans']).strip();r=fitz.Rect(b['bbox'])
        if not FOOTER.fullmatch(ss):continue
        visible=[fitz.Rect(s['bbox']) for l in b['lines'] for s in l['spans'] if s['text'].strip()]
        if not visible:continue
        r=union(visible)
        if source_page_footer(page,ss,r):footer.append(r)
    # A missing encoding inside visible text can change e.g. an exponent.
    # Do not silently drop it or infer a replacement from the prose.
    unreadable=[fitz.Rect(l['bbox']) for b in raw['blocks'] if b['type']==0
                for l in b['lines'] if any('\x00' in s['text'] for s in l['spans'])]
    source_count=chars(''.join(s['text'] for b in raw['blocks'] if b['type']==0 for l in b['lines'] for s in l['spans']))
    for f in footer:source_count.subtract(chars(''.join(s['text'] for b in raw['blocks'] if b['type']==0 for l in b['lines'] for s in l['spans'] if contained(fitz.Rect(s['bbox']),f))))
    source_count=+source_count
    crop=fitz.Rect(pagebox)
    if footer:crop.y1=min(f.y0-2 for f in footer)
    def fallback(why):
        result={'kind':'raster','reason':why,'blocks':[{'kind':'visual','box':list(crop),'reason':why}],
                'source_chars':sum(source_count.values()),'removed_footer':bool(footer)}
        if unreadable:result['unreadable_source_lines']=len(unreadable)
        return result
    if page.rotation:return fallback('rotation_or_landscape')
    if not source.strip():return fallback('no_text_layer')
    if any(l['dir'][0]<0.9998 or abs(l['dir'][1])>0.01745 for b in raw['blocks'] if b['type']==0 for l in b['lines'] if any(s['text'].strip() for s in l['spans'])):
        return fallback('non_horizontal_text')
    tables=[];all_paths=page.get_drawings();scripts={};headers={}
    source_lines=[l for b in raw['blocks'] if b['type']==0 for l in b['lines']]
    text_rects=[fitz.Rect(l['bbox']) for b in raw['blocks'] if b['type']==0 for l in b['lines'] if any(s['text'].strip() for s in l['spans'])]
    def decoration(d):
        r=fitz.Rect(d['rect'])
        if d['type']=='f' and len(d['items'])<=4 and r.height<55:
            return any((r & t).get_area()>0.55*t.get_area() and r.width<=t.width+22 for t in text_rects)
        if d['type']=='s' and r.height<1.5:
            return any(t.x0-3<=r.x0<=t.x0+5 and abs(r.x1-t.x1)<5 and t.y0<=r.y0<=t.y1+3 for t in text_rects)
        return False
    paths=[d for d in all_paths if not decoration(d)]
    if paths:
        try:found=page.find_tables().tables
        except Exception:return fallback('table_detection_error')
        for t in found:
            rows=t.extract();box=fitz.Rect(t.bbox)
            if not rows or not rows[0] or len(rows[0])<2:continue
            if any(len(r)!=len(rows[0]) or any(c is None for c in r) for r in rows):
                # The regional path preserves physical grid spans and empty
                # cells. A ruled merged grid is not a vector illustration.
                return fallback('nonrectangular_table_grid')
            wc=chars(''.join(w[4] for w in words if contained(fitz.Rect(w[:4]),box)))
            if chars(''.join(''.join(r) for r in rows))!=wc:continue
            if any(box.intersects(b) for b,_ in tables):return fallback('overlapping_tables')
            for i,row in enumerate(t.rows):
                for j,cell in enumerate(row.cells):
                    runs=_script_runs(fitz.Rect(cell),rows[i][j],source_lines,words)
                    if runs:scripts.setdefault(tuple(box),[]).append((i,j,runs))
            if len(rows)>1:headers[tuple(box)]=list(t.rows[0].cells)
            tables.append((box,rows))
    blocks=[{'kind':'table','box':list(box),'rows':rows} for box,rows in tables]
    for b in blocks:
        if tuple(b['box']) in scripts:b['cell_runs']=scripts[tuple(b['box'])]
        if tuple(b['box']) in headers:b['_header_boxes']=headers[tuple(b['box'])]
    # Source raster objects (including scanned tables) are retained as cropped visuals.
    for info in page.get_image_info():
        box=fitz.Rect(info['bbox']) & crop
        if box.is_empty or box.width<1 or box.height<1:continue
        if any(box.intersects(b) for b,_ in tables):return fallback('image_overlaps_table')
        blocks.append({'kind':'visual','box':list(box),'reason':'source_image'})
    graphic_boxes=[]
    # Region-based extraction: preserve vector drawings and complete numbered
    # equations, while leaving adjacent text and tables editable.
    lines_all=[(fitz.Rect(l['bbox']), ''.join(s['text'] for s in l['spans'])) for b in raw['blocks'] if b['type']==0 for l in b['lines'] if ''.join(s['text'] for s in l['spans']).strip()]
    regions=[]; equation_info={}
    for cluster in page.cluster_drawings(drawings=paths) if paths else []:
        if any(contained(cluster,t,4) for t,_ in tables) or cluster.width<45 or cluster.height<18:continue
        box=fitz.Rect(cluster)
        labels=[(r,t) for r,t in lines_all if r.x0>=box.x0-15 and r.x1<=box.x1+15 and r.y0>=box.y0-23 and r.y1<=box.y1+12]
        if labels:box=union([box]+[r for r,t in labels])
        regions.append((box+(-2,-2,2,2),'vector_graphic'))
    for nr,nt in lines_all:
        if not re.fullmatch(r'\s*(?:\(\d+\)|№\s*\d+|\d+\.)\s*',nt) or any(contained(nr,t) for t,_ in tables):continue
        center=(nr.y0+nr.y1)/2
        matches=[(r,t) for r,t in lines_all if abs((r.y0+r.y1)/2-center)<=23 and not any(contained(r,b) for b,_ in tables) and not any(contained(r,b) for b,_ in regions)]
        if not any('=' in t for r,t in matches):continue
        box=union([r for r,t in matches])+(-12,-2,12,2);regions.append((box,'numbered_equation'))
        formula=union([r for r,t in matches if r!=nr])+(-12,-2,12,2)
        equation_info[tuple(box)]=(list(formula),re.search(r'\d+',nt)[0],[(*list(r),t) for r,t in matches if r!=nr])
    for r in unreadable:
        # Keep the whole affected line as visible source ink, only when it
        # can be separated without cutting any neighbouring glyph or object.
        # If not, do not allow the regional recovery path to drop the NUL.
        own=(r+(-1,-1,1,1))&pagebox
        if (not crop.contains(own) or any(t.intersects(own) for t,_ in tables)
                or any(fitz.Rect(b['box']).intersects(own) for b in blocks)
                or any(t.intersects(own) for t,_ in regions)
                or any(t!=r and own.intersects(t) for t,_ in lines_all)):
            return fallback('unreadable_source_glyph_geometry')
        regions.append((own,'unreadable_source_glyph'))
    for box,why in regions:
        covered=''.join(t for r,t in lines_all if contained(r,box))
        graphic_boxes.append(box);block={'kind':'visual','box':list(box),'reason':why,'covered_text':covered}
        if why=='numbered_equation':block['equation_box'],block['number'],block['math_lines']=equation_info[tuple(box)]
        blocks.append(block)
    try:from .pdf_inline_prose import flat_inline_letters
    except ImportError:from pdf_inline_prose import flat_inline_letters
    for b in raw['blocks']:
        if b['type']!=0:continue
        lines=[]
        for l in b['lines']:
            rect=fitz.Rect(l['bbox']); spans=l['spans']
            if any(contained(rect,f,8) for f in footer) and FOOTER.fullmatch(''.join(s['text'] for s in spans).strip()):continue
            if any(contained(rect,t) for t,_ in tables):continue
            if any(contained(rect,r) for r,_ in regions):continue
            if any(rect.intersects(t) for t,_ in tables):return fallback('ambiguous_table_boundary')
            if l['dir'][0]<0.9998 or abs(l['dir'][1])>0.01745:return fallback('non_horizontal_text')
            val=''.join(s['text'] for s in spans).replace('\x00','')
            if not val.strip():continue
            ismath=any('math' in s['font'].lower() or s['flags']&1 or MATH.search(s['text']) for s in spans)
            lines.append((rect,val,all(s['flags']&16 for s in spans),ismath,spans))
        if not lines:continue
        # A cropped unreachable line may have split a source text block.
        # Split the surviving lines into independently ordered runs.
        runs=[[]]
        for item in lines:
            if runs[-1] and any(runs[-1][-1][0].y1<=r.y0<item[0].y0 for r in unreadable):
                runs.append([])
            runs[-1].append(item)
        for lines in runs:
            if not lines:continue
            # The PDF extractor itself can group far-apart text on one baseline
            # into a common block. Inspect its actual lines before joining them.
            # A gutter must be empty. Fully justified text can be returned
            # as one line fragment per word, including several intervening words.
            ordered=sorted(lines,key=lambda item:item[0].x0)
            for i,(r,t,*_) in enumerate(ordered):
                if not column_candidate_text(t):continue
                edge=r.x1
                for q,v,*_ in ordered[i+1:]:
                    if min(r.y1,q.y1)-max(r.y0,q.y0)<=3:continue
                    if q.x0-edge>=max(55,pagebox.width*.14) and column_candidate_text(v):
                        return fallback('multi_column_or_parallel_text')
                    edge=max(edge,q.x1)
            # Keep a complete block as an image when inline mathematical positioning is present.
            rect=union([l[0] for l in lines]);label='\n'.join(l[1] for l in lines);bold=all(l[2] for l in lines)
            center=abs((rect.x0+rect.x1)/2-pagebox.width/2)<22 and rect.width<pagebox.width*.92
            flat_letters=False
            if any(l[3] for l in lines):
                try:flat_letters=flat_inline_letters(lines,page,[*graphic_boxes,*(fitz.Rect(d['rect']) for d in all_paths)])
                except (RuntimeError, ValueError, TypeError, KeyError, AttributeError):pass
                if not flat_letters:
                    graphic_boxes.append(rect)
                    blocks.append({'kind':'visual','box':list(rect),'reason':'math_or_special_glyph','covered_text':label})
                    continue
            m=re.match(r'^\s*(\d{1,2}(?:\.\d{1,2})*)\.\s+\S',label)
            heading=min(3,len(m[1].split('.'))) if m and bold else 0
            align='right' if rect.x0>pagebox.width*.48 and rect.x1>pagebox.width*.75 else 'center' if center else 'left'
            blocks.append({'kind':'paragraph','box':list(rect),'text':label,'bold':bold,'centered':center,'align':align,'heading':heading})
            if flat_letters:blocks[-1]['flat_inline_math_letters']=True
    # Preserve all unassigned vector paths instead of turning graph labels into paragraphs.
    # Thin fraction lines inside a math region are covered by that region. Otherwise whole page is safer.
    for d in paths:
        r=fitz.Rect(d['rect']);r.x1+=.1;r.y1+=.1
        if not any(contained(r,b,3) for b,_ in tables) and not any(contained(r,b,4) for b in graphic_boxes):return fallback('unresolved_vector_graphics')
    try:from .pdf_picture_clip import separate_clipped_captions
    except ImportError:from pdf_picture_clip import separate_clipped_captions
    clip_count=separate_clipped_captions(page,blocks)
    # Merge a picture and its overlapping caption or math fragments into one visual crop.
    # Never merge a real table into a crop unless the entire page is preserved.
    changed=True
    while changed:
        changed=False
        for i,a in enumerate(blocks):
            ar=fitz.Rect(a['box'])
            for j in range(i+1,len(blocks)):
                b=blocks[j];br=fitz.Rect(b['box'])
                v=min(ar.y1,br.y1)-max(ar.y0,br.y0);h=min(ar.x1,br.x1)-max(ar.x0,br.x0)
                if 'table' in (a['kind'],b['kind']) or 'visual' not in (a['kind'],b['kind']):continue
                if v<=3 or h<=2:continue
                txt=lambda x:x.get('text',x.get('covered_text',''))
                blocks[i]={'kind':'visual','box':list(ar|br),'reason':'overlap_preserved','covered_text':txt(a)+' '+txt(b)}
                blocks.pop(j);changed=True;break
            if changed:break
    # If two distinct blocks collide or form parallel columns, do not guess reading order.
    for i,a in enumerate(blocks):
        ar=fitz.Rect(a['box'])
        for b in blocks[i+1:]:
            br=fitz.Rect(b['box']);vertical=min(ar.y1,br.y1)-max(ar.y0,br.y0);horizontal=min(ar.x1,br.x1)-max(ar.x0,br.x0)
            if vertical>3 and horizontal>2:return fallback('overlapping_blocks')
            if vertical>3 and (ar.x1<br.x0-8 or br.x1<ar.x0-8):return fallback('multi_column_or_parallel_text')
    blocks.sort(key=lambda b:(b['box'][1],b['box'][0]))
    reconstructed=''.join(b['text'] if b['kind']=='paragraph' else ''.join(''.join(r) for r in b['rows']) if b['kind']=='table' else b.get('covered_text','') for b in blocks)
    if source_count!=chars(reconstructed):return fallback('text_coverage_mismatch')
    # Merge the second line of a caption when the next object is the table it names.
    i=0
    while i+2<len(blocks):
        a,b,c=blocks[i:i+3]
        if a['kind']==b['kind']=='paragraph' and c['kind']=='table' and re.match(r'^Таблица\s+\d+',a['text'],re.I) and not re.match(r'^(Таблица|Рисунок|Ответ|Решение|Исходные данные)',b['text'],re.I) and fitz.Rect(b['box']).y0-fitz.Rect(a['box']).y1<20:
            a['text']+=' '+b['text'];a['box']=list(fitz.Rect(a['box'])|fitz.Rect(b['box']));blocks.pop(i+1)
        i+=1
    # Reassemble wrapped bibliography entries and prevent their numbers from
    # becoming chapter numbers. Never merge across a non-text object.
    flat_count=sum(bool(b.get('flat_inline_math_letters')) for b in blocks)
    in_bib=False; entry=None; merged=[]
    for b in blocks:
        if b['kind']!='paragraph':
            entry=None;merged.append(b);continue
        t=b['text'].strip(); key=' '.join(t.casefold().split()).rstrip(':')
        if key in ('список использованной литературы','список литературы','список использованных источников','литература','библиография'):
            in_bib=True;entry=None;merged.append(b);continue
        if in_bib and re.match(r'^(приложение|заключение|выводы?)(?:\s|$)',key):
            in_bib=False;entry=None
        if in_bib:
            if re.match(r'^(?:\d+[.)]|\[\d+\])\s',t):
                b.update(heading=0,bold=False,centered=False,align='left');entry=b
            elif entry is not None:
                entry['text']+=' '+b['text'];entry['box']=list(fitz.Rect(entry['box'])|fitz.Rect(b['box']));continue
        merged.append(b)
    blocks=[]
    for b in merged:
        prev=blocks[-1] if blocks else None
        if (prev and prev['kind']==b['kind']=='paragraph' and len(prev['text'])>40
            and re.match(r'^[а-яё]',b['text']) and not re.search(r'[.!?:;]$',prev['text'].rstrip())
            and b['box'][1]-prev['box'][3]<12 and b['box'][1]>=prev['box'][1]
            and not re.match(r'^(рисунок|рис\.|таблица|табл\.|заключение|введение|приложение)',b['text'],re.I)):
            prev['text']+=' '+b['text'];prev['box']=list(fitz.Rect(prev['box'])|fitz.Rect(b['box']))
        else:blocks.append(b)
    result={'kind':'mixed' if any(b['kind']=='visual' for b in blocks) else 'editable','blocks':blocks,'source_chars':sum(source_count.values()),'removed_footer':bool(footer)}
    if unreadable:result['unreadable_source_lines']=len(unreadable)
    if flat_count:result['flat_inline_math_lines']=flat_count
    if clip_count:result['clipped_caption_images']=clip_count
    return result

def _promote_linear_equations(blocks):
    """Promote a fully encoded, numbered expression after either extraction path.

    Do not merge arbitrary paragraphs with a nearby number or emulate an
    unrecognized expression.  Both the equation text and its label must
    already be editable, unless the strict geometry detected the equation.
    """
    try:from .pdf_math import reconstruct
    except ImportError:from pdf_math import reconstruct
    label=re.compile(r'^(?:№\s*(\d+)|\[(\d+)\]|\((?:форм\.\s*)?(\d+)\)|(\d+)[.)])$',re.I)
    inline=re.compile(r'^(.*?=.+?)\s+\((\d+)\)$')
    lhs=re.compile(r'^[A-Za-zΑ-Ωα-ω][A-Za-zΑ-Ωα-ω0-9₀₁₂₃₄₅₆₇₈₉_]{0,9}\s*=')
    i=0
    while i<len(blocks):
        b=blocks[i];t=b.get('text','').strip()
        if (b['kind']!='paragraph' or b.get('heading') or b.get('angle_deg') is not None
            or '\n' in t or len(t)>100 or not lhs.match(t) or re.search(r'[А-Яа-яЁё]{4,}',t)):
            i+=1;continue
        number=None;formula=t;attached=None
        m=inline.fullmatch(t)
        if m:formula,number=m.groups()
        elif i+1<len(blocks):
            nxt=blocks[i+1];m=label.fullmatch(nxt.get('text','').strip())
            # The next block must be an isolated label no more than one text
            # line below the expression. Bare list-like markers need clear
            # mathematical positioning or symbols to rule out a new list.
            gap=nxt['box'][1]-b['box'][3]
            if (nxt['kind']=='paragraph' and not nxt.get('heading')
                and nxt.get('angle_deg') is None and m and -3<=gap<=min(24,max(12,b['box'][3]-b['box'][1]))
                and (m.group(4) is None or re.search(r'[−+*/·πΑ-Ωα-ω₀-₉⁰¹²³⁴⁵⁶⁷⁸⁹]',t))):
                number=next(g for g in m.groups() if g);attached=nxt
        line=[(*b['box'],formula)]
        if number and reconstruct(line,[]) is not None:
            b.update(kind='visual',reason='numbered_equation',number=number,math_lines=line,
                     equation_box=b['box'],covered_text=t)
            # If output uses a visual fallback, retain the exact source label
            # as part of the crop rather than dropping it.
            if attached is not None:
                b['box']=list(fitz.Rect(b['box'])|fitz.Rect(attached['box']))
                b['equation_box']=b['box']
                b['covered_text']+=' '+attached['text']
                blocks.pop(i+1)
        i+=1
    return blocks


def _join_fraction_parts(page,blocks):
    """Keep one physical equation when its fraction was cut into separate pictures.
    No OCR, new text, moved labels or inferred math: copy the original region.
    """
    math_reasons={'math_or_special_glyph','overlap_preserved'}
    if sum(b.get('reason') in math_reasons for b in blocks)<2:return blocks,0
    drawings=page.get_drawings()
    if not drawings:return blocks,0
    def bar(d):
        r=d['rect']
        return (d['type']=='f' and len(d['items'])==1 and d['items'][0][0]=='re'
                and d.get('fill_opacity')==1 and d.get('fill') and not any(d['fill'])
                and not d.get('layer') and 6<=r.width<=100 and .25<=r.height<=1.3)
    if not any(map(bar,drawings)):return blocks,0
    trace=page.get_texttrace()
    def fraction(parts):
        region=union([fitz.Rect(b['box']) for b in parts])
        clip=(region+(-3,-3,3,3))&page.rect
        if clip.height>55 or (clip.width*3+2)*(clip.height*3+2)>1_800_000:return
        if any(clip.intersects(fitz.Rect(b['box'])) and all(b is not x for x in parts) for b in blocks):return
        if any(clip.intersects(fitz.Rect(im['bbox'])) for im in page.get_image_info()):return
        if any(clip.intersects(a.rect) for a in page.annots()) or any(clip.intersects(w.rect) for w in page.widgets()):return
        marks=[d for d in drawings if clip.intersects(d['rect']+(-.1,-.1,.1,.1))]
        if len(marks)!=1 or not bar(marks[0]):return
        line=marks[0]['rect']
        if not region.contains(line):return
        visible=[];equal=[];top=[];bottom=[];punct=[];lhs=[]
        for span in trace:
            if not clip.intersects(fitz.Rect(span['bbox'])):continue
            for code,_,_,box in span['chars']:
                ch=chr(code);r=fitz.Rect(box)
                if ch.isspace() or not clip.intersects(r):continue
                if not clip.contains(r) or span['dir']!=(1,0) or span['type']!=0:return
                visible.append(ch)
                x,y=(r.x0+r.x1)/2,(r.y0+r.y1)/2
                if x<line.x0:
                    lhs.append(r)
                    if ch=='=' and 'math' in span['font'].lower() and 0<=line.x0-r.x1<=8 and r.y0<=line.y0<=r.y1:equal.append(r)
                    continue
                if ch in ';.' and line.x1-3<=x<=line.x1+5 and r.y0<=line.y0<=r.y1:
                    punct.append(r);continue
                if ('math' not in span['font'].lower() or r.x0<line.x0-1 or r.x1>line.x1+1):return
                if r.y1<=line.y0+1.5 and y<line.y0:top.append(r)
                elif r.y0>=line.y1-1 and y>line.y1:bottom.append(r)
                else:return
        if len(equal)!=1 or len(punct)!=1 or not top or not bottom:return
        for row in (top,bottom):
            box=union(row)
            if abs(box.x0+box.x1-line.x0-line.x1)>5 or box.height>20:return
        if line.y0-union(top).y1>8 or union(bottom).y0-line.y1>14:return
        # The line must actually be split: the left-hand '=' and the
        # denominator must belong to different drawings, not a neighbour.
        def owner(r):
            p=(r.tl+r.br)*.5
            return [i for i,b in enumerate(parts) if b['kind']=='visual' and fitz.Rect(b['box']).contains(p)]
        if (len(owner(equal[0]))!=1 or any(len(owner(r))!=1 or owner(r)==owner(equal[0]) for r in bottom)):return
        if any(owner(r)!=owner(equal[0]) for r in lhs):return
        value=' '.join(b.get('covered_text',b.get('text','')) for b in parts)
        if chars(value)!=chars(visible):return
        return dict(kind='visual',reason='joined_fraction_region',box=list(clip),covered_text=value)
    out=[];count=0;i=0
    while i<len(blocks):
        n=2
        if i+1<len(blocks) and blocks[i+1]['kind']=='paragraph' and blocks[i+1]['text'].strip() in (';','.'):n=3
        parts=blocks[i:i+n]
        if len(parts)==n and all(b.get('reason') in math_reasons for b in (parts[0],parts[-1])):
            item=fraction(parts)
            if item:
                out.append(item);i+=n;count+=1;continue
        out.append(blocks[i]);i+=1
    return out,count


def inspect_page(page):
    parsed=_inspect_page_strict(page)
    if parsed['kind']=='mixed':
        try:
            grouped,count=_join_fraction_parts(page,parsed['blocks'])
            if count:parsed.update(blocks=grouped,joined_fraction_regions=count)
        except Exception:
            # Unknown geometry: keep every original region under review.
            parsed['fraction_geometry_unresolved']=True
    if parsed['kind']=='raster' and not parsed.get('unreadable_source_lines') and parsed['reason'] not in ('no_text_layer','rotation_or_landscape'):
        try:from .pdf_regions import inspect
        except ImportError:from pdf_regions import inspect
        recovery=inspect(page,parsed['reason'])
        if recovery is not None:parsed=recovery
    if parsed['kind']!='raster':
        parsed['blocks']=_promote_linear_equations(parsed['blocks'])
        if any(b['kind']=='visual' for b in parsed['blocks']):parsed['kind']='mixed'
    return parsed


def _inspect_for_conversion(page):
    # A rotated display can be metadata on otherwise upright content. Inspect
    # only when the unrotated coordinate space contains clearly dominant
    # horizontal native text. Never deskew unknown scans or mixed layouts.
    rotation=page.rotation
    if not rotation:return inspect_page(page)
    raw=page.get_text('dict',flags=fitz.TEXTFLAGS_DICT & ~fitz.TEXT_PRESERVE_IMAGES)
    sizes=[(sum(len(sp['text'].strip()) for sp in l['spans']),
            l['dir'][0]>.9998 and abs(l['dir'][1])<=.01745)
           for b in raw['blocks'] if b['type']==0 for l in b['lines']]
    dominant=sum(n for n,ok in sizes if ok)
    if dominant<45 or dominant<.85*sum(n for n,_ in sizes) or sum(n>=5 and ok for n,ok in sizes)<4:
        return inspect_page(page)
    page.set_rotation(0)
    try:
        result=inspect_page(page)
    except Exception:
        page.set_rotation(rotation)
        raise
    if result['kind']=='raster':
        page.set_rotation(rotation)
        return inspect_page(page)
    result['normalized_page_rotation']=rotation
    return result


def normalize_import_front(blocks, page_number):
    # Repair line-wrapped ministry and university names without inventing content.
    if page_number==0:
        rows=[b for b in blocks if b['kind']=='paragraph']
        if rows and rows[0]['text'].strip().upper().startswith('МИНИСТЕРСТВО'):
            if len(rows)>1 and rows[1]['text'].strip().upper()=='ФЕДЕРАЦИИ' and rows[0]['text'].strip().upper().endswith('РОССИЙСКОЙ'):
                rows[0]['text']+=' ФЕДЕРАЦИИ';blocks.remove(rows[1])
            i=0
            while i+1<len(blocks):
                a,b=blocks[i:i+2]
                if a.get('_parallel_fragment') or b.get('_parallel_fragment'):
                    i+=1;continue
                if a['kind']==b['kind']=='paragraph' and re.search(r'[А-Яа-яЁё]-\s*$',a['text']) and re.match(r'^[А-Яа-яЁё]',b['text'].strip()):
                    a['text']=a['text'].rstrip()[:-1]+b['text'].strip();blocks.pop(i+1);continue
                if a['kind']==b['kind']=='paragraph' and a['text'].lstrip().startswith('«') and not a['text'].rstrip().endswith('»'):
                    a['text']+=' '+b['text'];blocks.pop(i+1);continue
                i+=1
    if page_number==1:
        for b in blocks:
            if b['kind']=='paragraph' and b['text'].strip().casefold() in ('содержение','оглавление'):
                b['text']='Содержание';b['heading']=0
    return blocks

def heading_key(value):
    value=re.sub(r'([а-яёА-ЯЁ])-\s+([а-яё])',r'\1\2',value)
    return ' '.join(value.casefold().replace('ё','е').rstrip('. ').split())


def fix_pdf_structure(blocks, toc_labels, page_number):
    # Separate headings accidentally fused with the next paragraph by PDF text blocks.
    if page_number<2:return blocks
    result=[];i=0
    while i<len(blocks):
        b=blocks[i];i+=1
        if b['kind']!='paragraph':result.append(b);continue
        raw=b['text'];parts=[p.strip() for p in raw.splitlines() if p.strip()]
        if not parts:continue
        # Number and full title must match source TOC; never guess from a list item.
        found=None
        for label in toc_labels:
            for k in range(1,len(parts)+1):
                combined=' '.join(parts[:k])
                if heading_key(combined)==heading_key(label):found=(label,k,False);break
            if found:break
            if (i<len(blocks) and blocks[i]['kind']=='paragraph'
                and not (b.get('_parallel_fragment') or blocks[i].get('_parallel_fragment'))
                and heading_key(raw+' '+blocks[i]['text'])==heading_key(label)):
                found=(label,len(parts),True);break
        if found:
            label,k,extra=found
            h=re.match(r'^\s*(\d+(?:\.\d+)*)(?:[.)])?\s+',label)
            # The TOC is evidence of structure, not an authoritative copy
            # of the heading. Preserve the actual body's spelling, case and
            # hyphenation. The existing final-period normalization remains.
            heading_text=' '.join(parts[:k])
            if extra:heading_text+=' '+blocks[i]['text'].strip()
            heading_text=heading_text.rstrip('. ')
            b=dict(b,text=heading_text,heading=min(3,h[1].count('.')+1) if h else 1,bold=True)
            result.append(b)
            if extra:i+=1
            elif k<len(parts):result.append(dict(b,text=' '.join(parts[k:]),heading=0,bold=False))
        else:
            b['text']=raw.replace('\u00ad','')
            result.append(b)
    # Side-by-side raster formulas occupy a single horizontal band. Combine them
    # as a single visual object, preserving reading order and original scale.
    out=[]
    for b in result:
        a=out[-1] if out else None
        if a and a['kind']==b['kind']=='visual' and a.get('reason')==b.get('reason')=='source_image':
            ar,br=fitz.Rect(a['box']),fitz.Rect(b['box'])
            overlap=min(ar.y1,br.y1)-max(ar.y0,br.y0)
            if overlap>min(ar.height,br.height)*.6 and (ar.x1<=br.x0+2 or br.x1<=ar.x0+2):
                a['box']=list(ar|br);continue
        out.append(b)
    return out

def _encoded_math(rows,source_lines):
    """Preserve physical numeric scripts before giving a string to OMML.
    If vertical displacement cannot be represented unambiguously, retain
    the original local crop rather than emitting a misleading flat formula.
    """
    result=[]
    for x0,y0,x1,y1,t in rows:
        box=fitz.Rect(x0,y0,x1,y1)
        matched=[l for l in source_lines if box.contains((fitz.Rect(l['bbox']).tl+fitz.Rect(l['bbox']).br)*.5)]
        if len(matched)!=1 or matched[0]['dir']!=(1,0):return None
        spans=[s for s in matched[0]['spans'] if s['text'].strip()]
        if not spans or spans[0]['flags']&1:return None
        moved=[s['text'].strip() for s in spans if s['flags']&1 or abs(s['origin'][1]-spans[0]['origin'][1])>.35]
        if moved:
            offsets=_prose_scripts(matched,box,t)
            if moved!=[t[a:b] for a,b,_ in offsets]:return None
            for a,b,kind in reversed(offsets):
                value=t[a:b]
                if not re.fullmatch('[0-9]+',value):return None
                alphabet='⁰¹²³⁴⁵⁶⁷⁸⁹' if kind=='superscript' else '₀₁₂₃₄₅₆₇₈₉'
                t=t[:a]+value.translate(str.maketrans('0123456789',alphabet))+t[b:]
        result.append((x0,y0,x1,y1,t))
    return result


def add_visual(doc,page,block,source_lines):
    if block.get('number') and block.get('math_lines'):
        try:from .pdf_math import reconstruct
        except ImportError:from pdf_math import reconstruct
        rows=_encoded_math(block['math_lines'],source_lines)
        expression=reconstruct(rows,[list(d['rect']) for d in page.get_drawings()]) if rows else None
        if expression is not None:
            p=doc.add_paragraph();p._p.append(expression);p.add_run('('+block['number']+')')
            block['recovered_omml']=True
            return p
    box=fitz.Rect(block.get('equation_box',block['box'])) & page.rect
    if block.get('reason')=='math_or_special_glyph':box=fitz.Rect(box.x0-3,box.y0-3,box.x1+3,box.y1+3)&page.rect
    pix=page.get_pixmap(matrix=fitz.Matrix(3,3),clip=box,alpha=False,colorspace=fitz.csGRAY if block.get('number') else fitz.csRGB)
    # PNG for precise glyphs and small technical objects, JPEG for large scanned pages.
    raster=pix.tobytes('jpg',jpg_quality=96) if pix.width*pix.height>1_800_000 else pix.tobytes('png')
    p=doc.add_paragraph();p.alignment=WD_ALIGN_PARAGRAPH.CENTER;p.paragraph_format.line_spacing=1;p.paragraph_format.space_before=Pt(0);p.paragraph_format.space_after=Pt(0)
    width=min(170,240*pix.width/pix.height,box.width*25.4/72)
    shape=p.add_run().add_picture(BytesIO(raster),width=Mm(width))
    # Writer otherwise reserves 9 pt on each side of an inline picture.
    # A full-width crop then starts 9 pt too far right, past the margin.
    for edge in ('distL','distR'):shape._inline.set(edge,'0')
    # Record source coordinates on the actual image. The independent audit can
    # re-render the crop and verify its embedded payload, without trusting a report.
    shape._inline.docPr.set('descr',json.dumps({'fkgost_pdf_page':page.number+1,'bbox':list(box),'gray':bool(block.get('number'))},separators=(',',':')))
    if block.get('reason') in ('math_line_region','uncovered_glyph_region','unassigned_vector_region','unreadable_source_glyph'):
        shape._inline.docPr.set('name','PDF source fragment')
    if block.get('number'):
        shape._inline.docPr.set('name','PDF equation '+block['number'])
        # Label is added by the common core after caption recognition.
    return p

def graph_title(page, block):
    """Read a visible plot title; do not infer titles for equations or fragments."""
    if block.get('reason') != 'regional_graphic':return None
    r=fitz.Rect(block['box'])
    if r.width<100 or r.height<65:return None
    lines=[]
    for bb in page.get_text('dict',clip=r)['blocks']:
        for ln in bb.get('lines',[]):
            if abs(ln['dir'][1])>.1:continue
            box=fitz.Rect(ln['bbox']); label=' '.join(''.join(sp['text'] for sp in ln['spans']).split())
            if label and box.y0<r.y0+r.height*.22 and abs((box.x0+box.x1-r.x0-r.x1)/2)<r.width*.18:
                lines.append((box,label))
    lines.sort(key=lambda x:x[0].y0)
    for i,(box,label) in enumerate(lines):
        if not re.match(r'^(?:Зависимость|Распределение|График|Профиль|Изменение|Динамика)\s',label,re.I):continue
        for next_box,part in lines[i+1:]:
            if next_box.y0-box.y1>8 or not re.match(r'^[а-яё]',part):break
            label+=' '+part;box=next_box
        if len(label)>20:return label
    return None


def _prose_scripts(lines,box,text):
    """Match raised/lowered PDF spans to exact offsets in one editable paragraph.
    Never change its text or infer scripts from names, spelling or suffixes.
    """
    inside=[]
    for line in lines:
        r=fitz.Rect(line['bbox'])
        if not box.contains((r.tl+r.br)*.5):continue
        if line['dir']!=(1,0):return []
        inside.append(line)
    inside.sort(key=lambda l:(round(l['bbox'][1]/4),l['bbox'][0]))
    chunks=[];shifts=[];offset=0
    for line in inside:
        spans=line['spans'];chunks.append(''.join(s['text'] for s in spans).strip())
        for i,s in enumerate(spans):
            value=s['text'].rstrip();length=sum(not ch.isspace() for ch in value)
            start=offset;offset+=length
            if not i or not length:continue
            base=spans[i-1];size=base['size']
            # A raised sign is part of the exponent, not ordinary subtraction.
            # Require a printed multiplication operator, the exact base 10
            # and one contiguous signed span. Preserve every source character.
            signed=bool(re.fullmatch(r'[+−-][0-9]{1,3}',value)
                        and re.search(r'[×·*]\s*10$',base['text']))
            if not signed and (not re.fullmatch(r'(?:[^\W_]\.?){1,6}',value)
                    or not re.search(r'(?<!\w)[^\W\d_]{1,2}$',base['text'])):continue
            if (not size or s['font']!=base['font'] or base['flags']&1
                    or not .60<=s['size']/size<=.78
                    or abs(s['origin'][0]-base['bbox'][2])>.35
                    or not contained(fitz.Rect(s['bbox']),box,1)):continue
            delta=(s['origin'][1]-base['origin'][1])/size
            if not signed and .045<=delta<=.30 and not s['flags']&1:kind='subscript'
            elif -.50<=delta<=-.19 and s['flags']&1:kind='superscript'
            else:continue
            shifts.append((start,offset,value,kind,signed))
    if not shifts or ' '.join(' '.join(chunks).split())!=' '.join(text.split()):return []
    positions=[i for i,c in enumerate(text) if not c.isspace()]
    result=[]
    for start,stop,value,kind,signed in shifts:
        a,b=positions[start],positions[stop-1]+1
        if signed:
            if (not re.search(r'[×·*]\s*10$',text[:a]) or text[a:b]!=value
                    or b<len(text) and text[b].isalnum()):continue
        elif (not a or not text[a-1].isalpha() or text[a:b]!=value
                or b<len(text) and text[b].isalnum()):return []
        result.append((a,b,kind))
    return result


def _small_margin_profile(pdf,pages,checks):
    """Only two short, independent chapters whose physical boundaries can
    be tested again after formatting. No broad relayout of long documents.
    """
    if len(pages)!=2 or checks or pdf.embfile_count():return False
    tables=0
    for i,parsed in enumerate(pages):
        page=pdf[i];blocks=parsed['blocks']
        if (not parsed.get('removed_footer') or parsed['kind']=='raster'
                or parsed.get('regional_recovery') or parsed.get('normalized_page_rotation')
                or page.rotation or not 2<=len(blocks)<=7):return False
        # A marker of structured content is a veto, not proof that a
        # particular visible string is an authenticated page number.
        if re.search(rb'/Artifact\b|/Pagination\b|/Footer\b',page.read_contents()):return False
        if (blocks[0].get('heading')!=1 or not blocks[0].get('text','').startswith(f'{i+1}. ')
                or blocks[-1]['kind']!='paragraph'):return False
        objects=0
        for n,b in enumerate(blocks):
            if n and b.get('heading'):return False
            if b['kind']=='paragraph':
                if not 1<=len(b['text'])<=70 or '\n' in b['text']:return False
            elif b['kind']=='visual':
                objects+=1
                if b.get('reason')!='source_image' or fitz.Rect(b['box']).height>180:return False
            elif b['kind']=='table':
                tables+=1;objects+=1
                if (not 2<=len(b['rows'])<=5 or not 2<=len(b['rows'][0])<=3 or b.get('merges')
                        or any(len(c)>30 for row in b['rows'] for c in row)):return False
            else:return False
        if objects>1:return False
    return tables<=1


def _terminal_number(page, parsed, blocks):
    """Protect one isolated bottom number. Geometry locates it; it never
    proves the role. Return source glyphs only, never the computed page index.
    """
    def stop():
        raise ValueError(f'Страница {page.number+1}: не удалось надёжно перенести нижнее число. Выдача DOCX остановлена.')
    held=parsed.get('removed_footer',False)
    words=page.get_text('words')
    candidates=[]
    for word in words:
        x0,y0,x1,y1,value=word[:5]
        if (y0<page.rect.height*.90 or abs((x0+x1)/2-page.rect.width/2)>page.rect.width*.08
                or not re.fullmatch(r'[0-9]{1,4}',value) or int(value)!=page.number+1):continue
        box=fitz.Rect(word[:4])
        # Ordinary cells, labels and units are not isolated margin numbers.
        if any(w is not word and w[3]>y0-20 and not box.intersects(fitz.Rect(w[:4])) for w in words):continue
        candidates.append((value,box))
    if not candidates and not held:return
    if len(candidates)!=1 or page.rotation or parsed.get('normalized_page_rotation'):stop()
    value,box=candidates[0]
    if box.is_empty or not page.rect.contains(box) or box.width>200 or box.height>100:stop()
    # Resolve duplicate, invisible and occluded ink before reintroducing a
    # value as editable content, including non-repeated lone margin data.
    ink=[(s,ch) for s in page.get_texttrace() for ch in s['chars']
         if fitz.Rect(ch[3]).intersects(box) and not chr(ch[0]).isspace()]
    if ''.join(chr(c[0]) for _,c in ink)!=value:stop()
    if any(s['type']!=0 or s['opacity']!=1 or s.get('layer') or s['dir']!=(1,0)
           or not s['color'] or min(s['color'])>=1 or not (box+(-1,-1,1,1)).contains(fitz.Rect(c[3]))
           for s,c in ink):stop()
    seq={s['seqno'] for s,_ in ink}
    if any(j not in seq and fitz.Rect(rect).intersects(box)
           for j,(_,rect) in enumerate(page.get_bboxlog())):stop()
    for _,c in ink:
        pix=page.get_pixmap(matrix=fitz.Matrix(2,2),clip=fitz.Rect(c[3]),alpha=False,colorspace=fitz.csGRAY)
        if min(pix.samples,default=255)>=248:stop()
    if not held:return
    # The strict and regional paths set this flag when isolating a bottom
    # number from layout analysis. Reconfirm its exact boundary and ensure
    # that it is outside all body blocks (particularly picture crops).
    try:from .pdf_regions import source_page_footer
    except ImportError:from pdf_regions import source_page_footer
    if not source_page_footer(page,value,box) or any(fitz.Rect(b['box']).y1>=box.y0 for b in blocks):stop()
    return value


def _require_margin_ink(page):
    """Narrow local delivery only. Recover no missing values from extraction.
    Repaint every simple text run on white, without source graphics, then
    compare its full ink rectangle to the real page, including every cell.
    """
    def require(ok):
        if not ok:raise ValueError
    try:
        from PIL import Image,ImageChops
        require(not page.rotation and page.rect==page.cropbox==page.mediabox
                and abs(page.rect.width-595)<2 and abs(page.rect.height-842)<2)
        # No nested forms, optional groups, clipping, masks or blend state.
        pdf=page.parent
        kind,ref=pdf.xref_get_key(page.xref,'Resources')
        require(kind=='xref' and set(pdf.xref_get_keys(int(ref.split()[0]))) <= {'Font','XObject'})
        require(not page.get_xobjects() and not pdf.get_ocgs()
                and all(not row[1] for row in page.get_images(full=True))
                and all(p['type'] in ('s','f','fs') for p in page.get_drawings(extended=True)))
        fonts={'Helvetica':'helv','Helvetica-Bold':'hebo'}
        require(all(f[1]=='n/a' and f[2]=='Type1' and f[3] in fonts and f[5]=='WinAnsiEncoding'
                    and not f[6] for f in page.get_fonts(full=True)))
        log=page.get_bboxlog()
        spans=page.get_texttrace()
        require(0<len(spans)<=64 and len(log)<=256 and sum(len(s['chars']) for s in spans)<=1100)
        require([i for i,(tag,_) in enumerate(log) if tag=='fill-text']==[s['seqno'] for s in spans]
                and all(tag in ('fill-text','stroke-path','fill-path','fill-image') for tag,_ in log))

        def pixels(p):
            x=p.get_pixmap(matrix=fitz.Matrix(2,2),colorspace=fitz.csRGB,alpha=False)
            return Image.frombytes('RGB',(x.width,x.height),x.samples)
        with fitz.open() as clean:
            plain=clean.new_page(width=page.rect.width,height=page.rect.height)
            for s in spans:
                text=''.join(chr(c[0]) for c in s['chars'])
                require(s['type']==0 and s['opacity']==1 and not s['layer'] and s['dir']==(1,0)
                        and s['color']==(0,0,0) and s['font'] in fonts and 8<=s['size']<=20
                        and text.strip() and text.isascii() and text.isprintable())
                plain.insert_text(s['chars'][0][2],text,fontname=fonts[s['font']],fontsize=s['size'])
            require(plain.get_text('words',sort=True)==page.get_text('words',sort=True))
            control=plain.get_bboxlog()
            require(len(control)==len(spans))
            delta=ImageChops.difference(pixels(page),pixels(plain))
            for s,(_,box) in zip(spans,control):
                idx=s['seqno']
                area=fitz.Rect(box)|fitz.Rect(s['bbox'])|fitz.Rect(log[idx][1])
                require(not area.is_empty and page.rect.contains(area))
                require(not any(area.intersects(fitz.Rect(b)) for _,b in log[idx+1:]))
                require(delta.crop(tuple((area*fitz.Matrix(2,2)).irect)).getbbox() is None)
        for i,(tag,b) in enumerate(log):
            if tag=='fill-image':
                require(not any(fitz.Rect(b).intersects(fitz.Rect(q)) for _,q in log[i+1:]))
    except Exception as exc:
        raise ValueError(f'Страница {page.number+1}: не подтверждена полная видимость текста, ячеек или рисунков. Выдача DOCX остановлена.') from exc



def check_delivery(pdf, *, diagnostic=False):
    """Audit the original paint and actions before writing or formatting.

    PDF text extraction includes invisible OCR, and annotation text is not
    ordinary body text. Never follow actions or include their values in errors.
    Raw diagnostic imports may inspect painted annotations and isolated image
    crops. No user-facing writer is permitted to export those diagnostics.
    """
    if pdf.get_ocgs():
        raise ValueError('PDF содержит переключаемые слои. Безопасный перенос в Word не подтверждён.')
    result={}
    for i,page in enumerate(pdf):
        issues={}
        links=page.get_links()
        entries=page.annot_xrefs()
        if (any(link['kind']!=fitz.LINK_GOTO or not 0<=link.get('page',-1)<len(pdf) for link in links)
                or Counter(link.get('xref') for link in links)!=Counter(x for x,t,*_ in entries if t==fitz.PDF_ANNOT_LINK)):
            raise ValueError(f'Страница {i+1}: внешние или нераспознанные ссылки PDF не переносятся в Word.')
        if links:issues['internal_links_unverified']=len(links)
        if any(t!=fitz.PDF_ANNOT_LINK for _,t,*_ in entries):
            if not diagnostic:
                raise ValueError(f'Страница {i+1}: есть аннотации или поля формы. Выдача DOCX без них остановлена.')
            issues['unsupported_markup']=True
        hidden=[]
        traces=page.get_texttrace()
        for span in traces:
            if (span['type'] in (0,1) and span['opacity']==1 and not span.get('layer')
                    and span['color'] and min(span['color'])<1):continue
            hidden.extend(fitz.Rect(box) for code,_,_,box in span['chars'] if not chr(code).isspace())
        if hidden:
            if not diagnostic:
                raise ValueError(f'Страница {i+1}: есть скрытый или неоднозначный текстовый слой. Импорт остановлен.')
            issues['_hidden']=hidden
        try:from .pdf_text_paint import unverified_text_paint
        except ImportError:from pdf_text_paint import unverified_text_paint
        if unverified_text_paint(page,traces):
            if not diagnostic:
                raise ValueError(f'Страница {i+1}: не подтверждена видимость текста под заливкой '
                                 'или изображением. DOCX не создан.')
            issues['unverified_text_paint']=True
        if issues:result[i]=issues
    return result


def convert(source, *, delivery=False):
    """Return a diagnostic intermediate and evidence; writers must set delivery=True."""
    if len(source)>MAX_INPUT:raise ValueError('PDF больше 20 МБ')
    doc=Document();section=doc.sections[0];section.page_width=Mm(210);section.page_height=Mm(297)
    section.left_margin=Mm(25);section.right_margin=Mm(15);section.top_margin=Mm(20);section.bottom_margin=Mm(20)
    normal=doc.styles['Normal'];normal.font.name='Times New Roman';normal.font.size=Pt(14);normal.paragraph_format.line_spacing=1.5;normal.paragraph_format.space_after=Pt(0)
    report=[]; previous_raster=False; toc_labels=[]
    with fitz.open(stream=source,filetype='pdf') as pdf:
        if pdf.needs_pass:raise ValueError('PDF защищён паролем')
        if not 0<len(pdf)<=MAX_PAGES:raise ValueError('PDF: не более 60 страниц')
        checks=check_delivery(pdf,diagnostic=not delivery)
        pages=[_inspect_for_conversion(page) for page in pdf]
        # Keep previous private forensic output on complex inputs, but record
        # the missing number independently. No user-facing writer may use it.
        has_margin=any(p.get('removed_footer') for p in pages)
        blocked=has_margin and not _small_margin_profile(pdf,pages,checks)
        if delivery and blocked:
            raise ValueError('Назначение нижних чисел не подтверждено. Их вставка может изменить страницы и рисунки. Выдача DOCX остановлена.')
        if delivery and has_margin:
            for page in pdf:_require_margin_ink(page)
        # A document-level limitation; do not invent a physical page for it.
        if pdf.embfile_count():pages[0]['attachments_not_transferred']=pdf.embfile_count()
        for i,issues in checks.items():
            hidden=issues.pop('_hidden',[])
            if hidden:
                # Private diagnostics only. A nonprinting glyph must already
                # be isolated in a visual-only crop, never editable text,
                # reconstructed math, a caption, or a cell.
                for glyph in hidden:
                    hits=[b for b in pages[i]['blocks'] if glyph.intersects(fitz.Rect(b['box']))]
                    if (len(hits)!=1 or hits[0].get('reason') not in ('math_line_region','math_or_special_glyph')
                            or not fitz.Rect(hits[0]['box']).contains(glyph)):
                        raise ValueError(f'Страница {i+1}: скрытый текст нельзя безопасно перенести в Word.')
                issues['unsupported_text_layer']=True
            pages[i].update(issues)
        try:from .pdf_header_words import restore_header_words,plan_prose_words
        except ImportError:from pdf_header_words import restore_header_words,plan_prose_words
        restore_header_words(pdf,pages)
        plan_prose_words(pdf,pages)
        # Reserve all explicit figure numbers, even captions on a later page.
        cap_re=re.compile(r'^\s*(?:рисунок|рис\.?)\s*№?\s*(\d+)\b',re.I)
        reserved={int(m[1]) for data in pages for b in data['blocks'] if b['kind']=='paragraph' and (m:=cap_re.match(b['text']))}
        next_figure=1
        for i,page in enumerate(pdf):
            # Ordinal half-open range of emitted body nodes, excluding the final
            # sectPr. For the private audit only; no invisible Word markers or
            # forced page breaks are inserted for the sake of diagnostics.
            start_index=len(doc._element.body)-1
            parsed=pages[i];blocks=normalize_import_front(parsed.pop('blocks'),i);parsed['page']=i+1
            if i==1 and any(b.get('text','').strip().casefold()=='содержание' for b in blocks):
                for b in blocks:
                    if b['kind']=='paragraph':
                        m=re.fullmatch(r'(.+?)[.\u2026\s]{3,}(\d+)', ' '.join(b['text'].split()), re.S)
                        if m:toc_labels.append(m[1].strip().rstrip('.'))
            blocks=fix_pdf_structure(blocks,toc_labels,i)
            if parsed.get('regional_recovery'):
                try:from .pdf_inline_clip import recover_inline,add_inline
                except ImportError:from pdf_inline_clip import recover_inline,add_inline
                try:recover_inline(page,blocks)
                except (ValueError,TypeError,RuntimeError,OverflowError,KeyError,AttributeError):
                    # An unsupported PDF graphics state cannot establish a text slot.
                    pass
            firstpage_cover=i==0 and any(b['kind']=='paragraph' and ('министерство' in b['text'].casefold() or 'минобрнауки' in b['text'].casefold()) for b in blocks)
            prose_lines=[]
            if not page.rotation and any(b['kind']=='paragraph' or b.get('math_lines') for b in blocks):
                raw=page.get_text('dict',flags=fitz.TEXTFLAGS_DICT & ~fitz.TEXT_PRESERVE_IMAGES)
                prose_lines=[l for obj in raw['blocks'] for l in obj.get('lines',[]) if
                             any(s['text'].strip() for s in l['spans'])]
            for j,b in enumerate(blocks):
                start_break=j==0 and i>0 and (i==1 or previous_raster or parsed['kind']=='raster')
                if b['kind']=='paragraph':
                    p=doc.add_paragraph(style=f'Heading {b["heading"]}' if b['heading'] and not firstpage_cover else None)
                    # Never create a TOC match by changing a heading. Apply
                    # only to an intact ordinary paragraph, after structure.
                    plan=b.get('_prose_plan')
                    if (plan and not b['heading'] and not b['bold'] and b['text']==plan[0]
                            and not (i==1 and toc_labels)):
                        b['text']=plan[1]
                        parsed['rejoined_prose_words']=parsed.get('rejoined_prose_words',0)+1
                    val=re.sub(r'[ \t]+',' ',' '.join(b['text'].splitlines())).strip()
                    val=val.replace('\u00ad','')
                    offsets=_prose_scripts(prose_lines,fitz.Rect(b['box']),val)
                    pos=0
                    for a,end,kind in offsets:
                        if a>pos:p.add_run(val[pos:a]).bold=b['bold']
                        run=p.add_run(val[a:end]);run.bold=b['bold']
                        setattr(run.font,kind,True)
                        parsed['prose_scripts']=parsed.get('prose_scripts',0)+1
                        pos=end
                    if pos<len(val) or not offsets:p.add_run(val[pos:]).bold=b['bold']
                    p.alignment={'left':WD_ALIGN_PARAGRAPH.LEFT,'right':WD_ALIGN_PARAGRAPH.RIGHT,'center':WD_ALIGN_PARAGRAPH.CENTER}[b['align']]
                    if start_break:p.paragraph_format.page_break_before=True
                elif b['kind']=='table':
                    if start_break:doc.add_paragraph().paragraph_format.page_break_before=True
                    # Sequential numeric IDs and matching column counts are not
                    # evidence of continuation. Never drop a physical header.
                    # Word may fuse consecutive w:tbl elements without a separator.
                    rows=b['rows']
                    if len(doc._element.body)>1 and doc._element.body[-2].tag==qn('w:tbl'):
                        doc.add_paragraph()
                    t=doc.add_table(rows=len(rows),cols=len(rows[0]));t.style='Table Grid'
                    for row,vals in zip(t.rows,rows):
                        for cell,val in zip(row.cells,vals):cell.text=val
                    for r,c,runs in b.get('cell_runs',[]):
                        p=t.cell(r,c).paragraphs[0]
                        p.clear()
                        for text,subscript in runs:
                            run=p.add_run(text)
                            if subscript:
                                run.font.subscript=True
                                parsed['table_subscripts']=parsed.get('table_subscripts',0)+1
                    for r,c,axis,height in b.get('directions',[]):
                        tag=OxmlElement('w:textDirection');tag.set(qn('w:val'),axis)
                        t.cell(r,c)._tc.get_or_add_tcPr().append(tag)
                        # Without a minimum, an all-vertical row can collapse to zero
                        # in Writer. Use the measured PDF cell height, never exact.
                        row=t.rows[r]
                        row.height=Pt(min(300,max(20,height)))
                        row.height_rule=WD_ROW_HEIGHT_RULE.AT_LEAST
                    for r0,c0,r1,c1 in b.get('merges',[]):t.cell(r0,c0).merge(t.cell(r1,c1))
                    if len(rows)>1 and not re.fullmatch(r'\d+',rows[0][0].strip()):
                        t.rows[0]._tr.get_or_add_trPr().append(OxmlElement('w:tblHeader'))
                elif b['kind']=='inline_prose':
                    p=add_inline(doc,page,b)
                    if start_break:p.paragraph_format.page_break_before=True
                else:
                    p=add_visual(doc,page,b,prose_lines)
                    if start_break:p.paragraph_format.page_break_before=True
                    title=graph_title(page,b)
                    # Respect existing detached captions on either side or next page.
                    neighbours=blocks[max(0,j-2):j]+blocks[j+1:j+3]
                    if j>=len(blocks)-2 and i+1<len(pages):neighbours+=pages[i+1]['blocks'][:2]
                    if title and not any(x['kind']=='paragraph' and cap_re.match(x['text']) for x in neighbours):
                        while next_figure in reserved:next_figure+=1
                        cap=doc.add_paragraph('Рисунок '+str(next_figure)+' – '+title)
                        cap.alignment=WD_ALIGN_PARAGRAPH.CENTER
                        p.paragraph_format.keep_with_next=True
                        reserved.add(next_figure);next_figure+=1
                        parsed['generated_figure_captions']=parsed.get('generated_figure_captions',0)+1
            margin=None if blocked else _terminal_number(page,parsed,blocks)
            if margin is not None:
                # After the complete page, never among captions or inside a
                # picture. Emit a distinct editable paragraph, not a PAGE field.
                marker=doc.add_paragraph(margin)
                marker.alignment=WD_ALIGN_PARAGRAPH.CENTER
                parsed.update(removed_footer=False,preserved_footer_candidate=True,
                              footer_semantics='UNVERIFIED',source_chars=parsed['source_chars']+len(margin))
            parsed['output_body_range']=[start_index, len(doc._element.body)-1]
            parsed['angled_text']=[{'text':b['text'],'angle_deg':b['angle_deg'],'treatment':'editable_horizontal'} for b in blocks if b['kind']=='paragraph' and b.get('angle_deg') is not None]
            parsed['review_required']=bool(parsed.get('ambiguous_parallel_text')) or bool(parsed.get('normalized_page_rotation')) or bool(parsed['angled_text']) or parsed['kind']=='raster' or any(b['kind']=='visual' and b.get('reason') not in ('source_image','vector_graphic','regional_graphic') and not b.get('recovered_omml') for b in blocks)
            if i in checks:parsed['review_required']=True
            if parsed.get('redundant_grid_crops') or parsed.get('uncertain_table_overlay') or parsed.get('table_subscripts'):
                parsed['review_required']=True
            frames=sum(bool(b.get('independent_frame')) for b in blocks)
            if frames:parsed.update(independent_grid_frames=frames,review_required=True)
            if parsed.get('separated_raster_prose_lines') or parsed.get('flat_inline_math_lines'):parsed['review_required']=True
            if parsed.get('clipped_caption_images') or parsed.get('unreadable_source_lines'):parsed['review_required']=True
            if parsed.get('prose_scripts') or parsed.get('rejoined_header_cells') or parsed.get('rejoined_prose_words'):parsed['review_required']=True
            vertical=sum(len(b.get('directions',[])) for b in blocks)
            uncertain=any(b.get('uncertain_cell_direction') for b in blocks)
            if vertical or uncertain:
                parsed.update(vertical_cells=vertical,uncertain_cell_direction=uncertain,review_required=True)
            # Geometry suggests a page number; untagged digits can still be data.
            if parsed.get('preserved_footer_candidate'):
                parsed['footer_review_reason']='repeated_margin_number_preserved'
                parsed['review_required']=True
            elif parsed.get('removed_footer'):
                parsed.update(footer_review_reason='diagnostic_omission_export_blocked',
                              footer_semantics='UNVERIFIED',footer_export_blocked=True,review_required=True)
            parsed['editable_text_verified']=False # geometric coverage is not semantic reading-order verification
            previous_raster=parsed['kind']=='raster'
            parsed['paragraphs']=sum(b['kind']=='paragraph' for b in blocks)+int(margin is not None);parsed['tables']=sum(b['kind']=='table' for b in blocks)
            parsed['visuals']=sum(b['kind']=='visual' for b in blocks);parsed['visual_reasons']=[b['reason'] for b in blocks if b['kind']=='visual'];parsed['recovered_equations']=sum(bool(b.get('recovered_omml')) for b in blocks);report.append(parsed)
            mixed=[b for b in blocks if b['kind']=='inline_prose']
            if mixed:
                fragments=sum(not isinstance(v,str) for b in mixed for v in b['inline_runs'])
                parsed.update(inline_formula_crops=fragments,inline_prose_lines=len(mixed),review_required=True,
                              kind='mixed',paragraphs=parsed['paragraphs']+len(mixed),
                              visuals=parsed['visuals']+fragments)
                parsed['visual_reasons'].extend(['inline_formula_region']*fragments)
    # Allocate PDF-derived table widths by content, not equal column widths.
    # Never modify numeric values. Treat adjacent physical tables independently.
    for table in doc.tables:
        count=len(table.columns)
        weights=[]
        for k in range(count):
            texts=[c.text.strip() for row in table.rows for j,c in enumerate(row.cells) if j==k]
            weights.append(max(3,min(30,max([len(t.replace('\n','')) for t in texts]+[3]))))
        if count>1:
            total=sum(weights)
            for k,col in enumerate(table.columns):
                width=Mm(170*weights[k]/total);col.width=width
                for cell in col.cells:cell.width=width
        # Keep all remaining breaks: geometry alone cannot prove word boundaries.
    buf=BytesIO();doc.save(buf);data=buf.getvalue()
    if len(data)>MAX_OUTPUT:raise ValueError('Импортированный DOCX превышает 20 МБ. Разделите PDF на части.')
    if delivery and any(p['tables'] for p in report):
        # The offline CLI, native upload and direct importer share this veto.
        # Private diagnostics may still inspect the tentative edited cells.
        from scripts.pdf_audit_next import grid_stroke_delivery_veto
        grid_stroke_delivery_veto(source,data,report)
    return data,report

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('pdf',type=Path);p.add_argument('docx',type=Path);p.add_argument('--report',type=Path);a=p.parse_args()
    try:out,report=convert(a.pdf.read_bytes(),delivery=True)
    except ValueError as exc:p.error(str(exc))
    if any(v.get('internal_links_unverified') or v.get('attachments_not_transferred') for v in report):
        p.error('Ссылки или вложения PDF не переносятся надёжно. Для черновика используйте scripts.pdf_local с --review-copy.')
    if any(v.get('preserved_footer_candidate') for v in report):
        p.error('Назначение нижних чисел не подтверждено. Для черновика используйте scripts.pdf_local с --review-copy.')
    try:from .pdf_local import deliver_new
    except ImportError:from pdf_local import deliver_new
    deliver_new(a.docx,out)
    s=json.dumps(report,ensure_ascii=False,indent=2)
    if a.report:a.report.write_text(s,encoding='utf8')
    print(s)
