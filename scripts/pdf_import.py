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
def chars(s):return Counter(c for c in s if not c.isspace())
def contained(a,b,tol=2):return a.x0>=b.x0-tol and a.y0>=b.y0-tol and a.x1<=b.x1+tol and a.y1<=b.y1+tol
def union(rects):
    r=fitz.Rect(rects[0])
    for q in rects[1:]:r|=fitz.Rect(q)
    return r

def inspect_page(page):
    raw=page.get_text('dict',flags=fitz.TEXTFLAGS_DICT & ~fitz.TEXT_PRESERVE_IMAGES)
    words=page.get_text('words',sort=True)
    source=page.get_text('text',sort=True)
    pagebox=page.rect
    # Only remove a standalone source page number in the bottom 45 points.
    footer=[]
    for b in raw['blocks']:
        if b['type']!=0:continue
        ss=''.join(s['text'] for l in b['lines'] for s in l['spans']).strip();r=fitz.Rect(b['bbox'])
        if ss!=str(page.number+1):continue
        visible=[fitz.Rect(s['bbox']) for l in b['lines'] for s in l['spans'] if s['text'].strip()]
        if not visible:continue
        r=union(visible)
        if r.y0>pagebox.height*.90 and abs((r.x0+r.x1)/2-pagebox.width/2)<65:footer.append(r)
    source_count=chars(source)
    for f in footer:source_count.subtract(chars(str(page.number+1)))
    source_count=+source_count
    crop=fitz.Rect(pagebox)
    if footer:crop.y1=min(f.y0-2 for f in footer)
    def fallback(why):return {'kind':'raster','reason':why,'blocks':[{'kind':'visual','box':list(crop),'reason':why}],'source_chars':sum(source_count.values()),'removed_footer':bool(footer)}
    if page.rotation or pagebox.width>pagebox.height:return fallback('rotation_or_landscape')
    if not source.strip():return fallback('no_text_layer')
    tables=[];paths=page.get_drawings()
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
    for b in raw['blocks']:
        if b['type']!=0:continue
        lines=[]
        for l in b['lines']:
            rect=fitz.Rect(l['bbox']); spans=l['spans']
            if any(contained(rect,f,8) for f in footer) and ''.join(s['text'] for s in spans).strip()==str(page.number+1):continue
            if any(contained(rect,t) for t,_ in tables):continue
            if any(rect.intersects(t) for t,_ in tables):return fallback('ambiguous_table_boundary')
            if abs(l['dir'][0]-1)>0.01 or abs(l['dir'][1])>0.01:return fallback('non_horizontal_text')
            val=''.join(s['text'] for s in spans)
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
            if re.match(r'^\d+[.)]\s',t):
                b.update(heading=0,bold=False,centered=False,align='left');entry=b
            elif entry is not None:
                entry['text']+=' '+b['text'];entry['box']=list(fitz.Rect(entry['box'])|fitz.Rect(b['box']));continue
        merged.append(b)
    blocks=merged
    return {'kind':'mixed' if any(b['kind']=='visual' for b in blocks) else 'editable','blocks':blocks,'source_chars':sum(source_count.values()),'removed_footer':bool(footer)}

def add_visual(doc,page,block):
    box=fitz.Rect(block['box'])
    if block.get('reason')=='math_or_special_glyph':box=fitz.Rect(box.x0-3,box.y0-3,box.x1+3,box.y1+3)&page.rect
    pix=page.get_pixmap(matrix=fitz.Matrix(2.6,2.6),clip=box,alpha=False)
    # PNG for precise glyphs and small technical objects, JPEG for large scanned pages.
    raster=pix.tobytes('jpg',jpg_quality=96) if pix.width*pix.height>1_800_000 else pix.tobytes('png')
    p=doc.add_paragraph();p.alignment=WD_ALIGN_PARAGRAPH.CENTER;p.paragraph_format.line_spacing=1;p.paragraph_format.space_before=Pt(0);p.paragraph_format.space_after=Pt(0)
    width=min(170,240*pix.width/pix.height,box.width*25.4/72)
    p.add_run().add_picture(BytesIO(raster),width=Mm(width))
    return p

def convert(source):
    if len(source)>MAX_INPUT:raise ValueError('PDF больше 20 МБ')
    doc=Document();section=doc.sections[0];section.page_width=Mm(210);section.page_height=Mm(297)
    section.left_margin=Mm(25);section.right_margin=Mm(15);section.top_margin=Mm(20);section.bottom_margin=Mm(20)
    normal=doc.styles['Normal'];normal.font.name='Times New Roman';normal.font.size=Pt(14);normal.paragraph_format.line_spacing=1.5;normal.paragraph_format.space_after=Pt(0)
    report=[]; previous_raster=False
    with fitz.open(stream=source,filetype='pdf') as pdf:
        if pdf.needs_pass:raise ValueError('PDF защищён паролем')
        if not 0<len(pdf)<=MAX_PAGES:raise ValueError('PDF: не более 60 страниц')
        for i,page in enumerate(pdf):
            parsed=inspect_page(page);blocks=parsed.pop('blocks');parsed['page']=i+1
            firstpage_cover=i==0 and any(b['kind']=='paragraph' and ('министерство' in b['text'].casefold() or 'минобрнауки' in b['text'].casefold()) for b in blocks)
            for j,b in enumerate(blocks):
                start_break=j==0 and i>0 and (i==1 or previous_raster or parsed['kind']=='raster')
                if b['kind']=='paragraph':
                    p=doc.add_paragraph(style=f'Heading {b["heading"]}' if b['heading'] and not firstpage_cover else None)
                    # No invented words or hyphen repair. The original line-break ordering is retained.
                    val=' '.join(b['text'].splitlines())
                    p.add_run(val).bold=b['bold']
                    p.alignment={'left':WD_ALIGN_PARAGRAPH.LEFT,'right':WD_ALIGN_PARAGRAPH.RIGHT,'center':WD_ALIGN_PARAGRAPH.CENTER}[b['align']]
                    if start_break:p.paragraph_format.page_break_before=True
                elif b['kind']=='table':
                    if start_break:doc.add_paragraph().paragraph_format.page_break_before=True
                    t=doc.add_table(rows=len(b['rows']),cols=len(b['rows'][0]));t.style='Table Grid'
                    for row,vals in zip(t.rows,b['rows']):
                        for cell,val in zip(row.cells,vals):cell.text=val
                else:
                    p=add_visual(doc,page,b)
                    if start_break:p.paragraph_format.page_break_before=True
            previous_raster=parsed['kind']=='raster'
            parsed['paragraphs']=sum(b['kind']=='paragraph' for b in blocks);parsed['tables']=sum(b['kind']=='table' for b in blocks)
            parsed['visuals']=sum(b['kind']=='visual' for b in blocks);parsed['visual_reasons']=[b['reason'] for b in blocks if b['kind']=='visual'];report.append(parsed)
    buf=BytesIO();doc.save(buf);data=buf.getvalue()
    if len(data)>MAX_OUTPUT:raise ValueError('Импортированный DOCX превышает 20 МБ. Разделите PDF на части.')
    return data,report

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('pdf',type=Path);p.add_argument('docx',type=Path);p.add_argument('--report',type=Path);a=p.parse_args();out,report=convert(a.pdf.read_bytes());a.docx.write_bytes(out)
    s=json.dumps(report,ensure_ascii=False,indent=2)
    if a.report:a.report.write_text(s,encoding='utf8')
    print(s)
