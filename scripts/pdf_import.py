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

def _inspect_page_strict(page):
    raw=page.get_text('dict',flags=fitz.TEXTFLAGS_DICT & ~fitz.TEXT_PRESERVE_IMAGES)
    words=page.get_text('words',sort=True)
    source=page.get_text('text',sort=True)
    pagebox=page.rect
    # Remove physical footer numbers; repeated geometry covers slightly higher footers.
    try:from .pdf_regions import source_page_footer
    except ImportError:from pdf_regions import source_page_footer
    footer=[]
    for b in raw['blocks']:
        if b['type']!=0:continue
        ss=''.join(s['text'] for l in b['lines'] for s in l['spans']).strip();r=fitz.Rect(b['bbox'])
        if not FOOTER.fullmatch(ss):continue
        visible=[fitz.Rect(s['bbox']) for l in b['lines'] for s in l['spans'] if s['text'].strip()]
        if not visible:continue
        r=union(visible)
        if source_page_footer(page,ss,r):footer.append(r)
    source_count=chars(''.join(s['text'] for b in raw['blocks'] if b['type']==0 for l in b['lines'] for s in l['spans']))
    for f in footer:source_count.subtract(chars(''.join(s['text'] for b in raw['blocks'] if b['type']==0 for l in b['lines'] for s in l['spans'] if contained(fitz.Rect(s['bbox']),f))))
    source_count=+source_count
    crop=fitz.Rect(pagebox)
    if footer:crop.y1=min(f.y0-2 for f in footer)
    def fallback(why):return {'kind':'raster','reason':why,'blocks':[{'kind':'visual','box':list(crop),'reason':why}],'source_chars':sum(source_count.values()),'removed_footer':bool(footer)}
    if page.rotation:return fallback('rotation_or_landscape')
    if not source.strip():return fallback('no_text_layer')
    if any(l['dir'][0]<0.9998 or abs(l['dir'][1])>0.01745 for b in raw['blocks'] if b['type']==0 for l in b['lines'] if any(s['text'].strip() for s in l['spans'])):
        return fallback('non_horizontal_text')
    tables=[];all_paths=page.get_drawings()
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
            if not rows or len(rows)<1 or len(rows[0])<2 or any(len(r)!=len(rows[0]) or any(c is None for c in r) for r in rows):continue
            wc=chars(''.join(w[4] for w in words if contained(fitz.Rect(w[:4]),box)))
            if chars(''.join(''.join(r) for r in rows))!=wc:continue
            if any(box.intersects(b) for b,_ in tables):return fallback('overlapping_tables')
            tables.append((box,rows))
    blocks=[{'kind':'table','box':list(box),'rows':rows} for box,rows in tables]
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
    for box,why in regions:
        covered=''.join(t for r,t in lines_all if contained(r,box))
        graphic_boxes.append(box);block={'kind':'visual','box':list(box),'reason':why,'covered_text':covered}
        if why=='numbered_equation':block['equation_box'],block['number'],block['math_lines']=equation_info[tuple(box)]
        blocks.append(block)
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
        # Keep a complete block as an image when inline mathematical positioning is present.
        rect=union([l[0] for l in lines]);label='\n'.join(l[1] for l in lines);bold=all(l[2] for l in lines)
        center=abs((rect.x0+rect.x1)/2-pagebox.width/2)<22 and rect.width<pagebox.width*.92
        if any(l[3] for l in lines):
            graphic_boxes.append(rect)
            blocks.append({'kind':'visual','box':list(rect),'reason':'math_or_special_glyph','covered_text':label})
            continue
        m=re.match(r'^\s*(\d{1,2}(?:\.\d{1,2})*)\.\s+\S',label)
        heading=min(3,len(m[1].split('.'))) if m and bold else 0
        align='right' if rect.x0>pagebox.width*.48 and rect.x1>pagebox.width*.75 else 'center' if center else 'left'
        blocks.append({'kind':'paragraph','box':list(rect),'text':label,'bold':bold,'centered':center,'align':align,'heading':heading})
    # Preserve all unassigned vector paths instead of turning graph labels into paragraphs.
    # Thin fraction lines inside a math region are covered by that region. Otherwise whole page is safer.
    for d in paths:
        r=fitz.Rect(d['rect']);r.x1+=.1;r.y1+=.1
        if not any(contained(r,b,3) for b,_ in tables) and not any(contained(r,b,4) for b in graphic_boxes):return fallback('unresolved_vector_graphics')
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
    return {'kind':'mixed' if any(b['kind']=='visual' for b in blocks) else 'editable','blocks':blocks,'source_chars':sum(source_count.values()),'removed_footer':bool(footer)}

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


def inspect_page(page):
    parsed=_inspect_page_strict(page)
    if parsed['kind']=='raster' and parsed['reason'] not in ('no_text_layer','rotation_or_landscape'):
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
            if i<len(blocks) and blocks[i]['kind']=='paragraph' and heading_key(raw+' '+blocks[i]['text'])==heading_key(label):
                found=(label,len(parts),True);break
        if found:
            label,k,extra=found
            h=re.match(r'^\s*(\d+(?:\.\d+)*)(?:[.)])?\s+',label)
            b=dict(b,text=label,heading=min(3,h[1].count('.')+1) if h else 1,bold=True)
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

def add_visual(doc,page,block):
    if block.get('number') and block.get('math_lines'):
        try:from .pdf_math import reconstruct
        except ImportError:from pdf_math import reconstruct
        expression=reconstruct(block['math_lines'],[list(d['rect']) for d in page.get_drawings()])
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
    # Record source coordinates on the actual image. The independent audit can
    # re-render the crop and verify its embedded payload, without trusting a report.
    shape._inline.docPr.set('descr',json.dumps({'fkgost_pdf_page':page.number+1,'bbox':list(box),'gray':bool(block.get('number'))},separators=(',',':')))
    if block.get('reason') in ('math_line_region','uncovered_glyph_region','unassigned_vector_region'):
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


def convert(source):
    if len(source)>MAX_INPUT:raise ValueError('PDF больше 20 МБ')
    doc=Document();section=doc.sections[0];section.page_width=Mm(210);section.page_height=Mm(297)
    section.left_margin=Mm(25);section.right_margin=Mm(15);section.top_margin=Mm(20);section.bottom_margin=Mm(20)
    normal=doc.styles['Normal'];normal.font.name='Times New Roman';normal.font.size=Pt(14);normal.paragraph_format.line_spacing=1.5;normal.paragraph_format.space_after=Pt(0)
    report=[]; previous_raster=False; last_table=None; last_rows=None; last_table_page=-2; toc_labels=[]
    with fitz.open(stream=source,filetype='pdf') as pdf:
        if pdf.needs_pass:raise ValueError('PDF защищён паролем')
        if not 0<len(pdf)<=MAX_PAGES:raise ValueError('PDF: не более 60 страниц')
        pages=[_inspect_for_conversion(page) for page in pdf]
        # Reserve all explicit figure numbers, even captions on a later page.
        cap_re=re.compile(r'^\s*(?:рисунок|рис\.?)\s*№?\s*(\d+)\b',re.I)
        reserved={int(m[1]) for data in pages for b in data['blocks'] if b['kind']=='paragraph' and (m:=cap_re.match(b['text']))}
        next_figure=1
        for i,page in enumerate(pdf):
            parsed=pages[i];blocks=normalize_import_front(parsed.pop('blocks'),i);parsed['page']=i+1
            if i==1 and any(b.get('text','').strip().casefold()=='содержание' for b in blocks):
                for b in blocks:
                    if b['kind']=='paragraph':
                        m=re.fullmatch(r'(.+?)[.\u2026\s]{3,}(\d+)', ' '.join(b['text'].split()), re.S)
                        if m:toc_labels.append(m[1].strip().rstrip('.'))
            blocks=fix_pdf_structure(blocks,toc_labels,i)
            firstpage_cover=i==0 and any(b['kind']=='paragraph' and ('министерство' in b['text'].casefold() or 'минобрнауки' in b['text'].casefold()) for b in blocks)
            for j,b in enumerate(blocks):
                start_break=j==0 and i>0 and (i==1 or previous_raster or parsed['kind']=='raster')
                if b['kind']=='paragraph':
                    p=doc.add_paragraph(style=f'Heading {b["heading"]}' if b['heading'] and not firstpage_cover else None)
                    # No invented words or hyphen repair. The original line-break ordering is retained.
                    val=re.sub(r'[ \t]+',' ',' '.join(b['text'].splitlines())).strip()
                    val=val.replace('\u00ad','')
                    p.add_run(val).bold=b['bold']
                    p.alignment={'left':WD_ALIGN_PARAGRAPH.LEFT,'right':WD_ALIGN_PARAGRAPH.RIGHT,'center':WD_ALIGN_PARAGRAPH.CENTER}[b['align']]
                    if start_break:p.paragraph_format.page_break_before=True
                elif b['kind']=='table':
                    if start_break:doc.add_paragraph().paragraph_format.page_break_before=True
                    rows=b['rows']; skip=0
                    if last_table is not None and last_table_page==i-1 and j==0 and last_table._tbl.getnext() is doc._element.body.sectPr and not b.get('merges') and len(rows[0])==len(last_rows[0]):
                        skip=int(rows[0]==last_rows[0]); first_data=rows[skip] if len(rows)>skip else []
                        if first_data and re.fullmatch(r'\d+',first_data[0].strip()) and re.fullmatch(r'\d+',last_rows[-1][0].strip()) and int(first_data[0])==int(last_rows[-1][0])+1:
                            for vals in rows[skip:]:
                                for cell,val in zip(last_table.add_row().cells,vals):cell.text=val
                            last_rows.extend(rows[skip:]);last_table_page=i;continue
                    t=doc.add_table(rows=len(rows),cols=len(rows[0]));t.style='Table Grid'
                    for row,vals in zip(t.rows,rows):
                        for cell,val in zip(row.cells,vals):cell.text=val
                    for r0,c0,r1,c1 in b.get('merges',[]):t.cell(r0,c0).merge(t.cell(r1,c1))
                    last_table,last_rows,last_table_page=t,list(rows),i
                    if len(rows)>1 and not re.fullmatch(r'\d+',rows[0][0].strip()):
                        t.rows[0]._tr.get_or_add_trPr().append(OxmlElement('w:tblHeader'))
                else:
                    p=add_visual(doc,page,b)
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
            parsed['angled_text']=[{'text':b['text'],'angle_deg':b['angle_deg'],'treatment':'editable_horizontal'} for b in blocks if b['kind']=='paragraph' and b.get('angle_deg') is not None]
            parsed['review_required']=bool(parsed.get('normalized_page_rotation')) or bool(parsed['angled_text']) or parsed['kind']=='raster' or any(b['kind']=='visual' and b.get('reason') not in ('source_image','vector_graphic','regional_graphic') and not b.get('recovered_omml') for b in blocks)
            parsed['editable_text_verified']=False # geometric coverage is not semantic reading-order verification
            previous_raster=parsed['kind']=='raster'
            parsed['paragraphs']=sum(b['kind']=='paragraph' for b in blocks);parsed['tables']=sum(b['kind']=='table' for b in blocks)
            parsed['visuals']=sum(b['kind']=='visual' for b in blocks);parsed['visual_reasons']=[b['reason'] for b in blocks if b['kind']=='visual'];parsed['recovered_equations']=sum(bool(b.get('recovered_omml')) for b in blocks);report.append(parsed)
    # Allocate PDF-derived table widths by content, not equal column widths.
    # Never modify numeric values. Recompute after combining consecutive pages.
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
        for row in table.rows:
            for cell in row.cells:
                # PDF cell wraps without an actual lexical space: join only a
                # short split single Cyrillic word in the header.
                if row._tr is table.rows[0]._tr and re.fullmatch(r'[А-ЯЁ][а-яё]{3,}\n[а-яё]{1,3}',cell.text):
                    cell.text=cell.text.replace('\n','')
    buf=BytesIO();doc.save(buf);data=buf.getvalue()
    if len(data)>MAX_OUTPUT:raise ValueError('Импортированный DOCX превышает 20 МБ. Разделите PDF на части.')
    return data,report

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('pdf',type=Path);p.add_argument('docx',type=Path);p.add_argument('--report',type=Path);a=p.parse_args();out,report=convert(a.pdf.read_bytes());a.docx.write_bytes(out)
    s=json.dumps(report,ensure_ascii=False,indent=2)
    if a.report:a.report.write_text(s,encoding='utf8')
    print(s)
