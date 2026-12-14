"""Offline PDF-to-DOCX check, independent of the importer's own coverage report.

This does not certify reading order for complicated PDF geometry. Horizontal
source lines absent from the editable result and angled lines are reported by
page. No OCR, no Word-math claims. Includes reproducible 11-page fixture.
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


def compact(s):return ' '.join(s.split())
def independent_pdf_audit(source, output):
    p=Package(output);b=first(p.document.documentElement,W,'body');chunks=[]
    for node in children(b):
        if node.localName=='p':chunks.append(visible_text(node))
        elif node.localName=='tbl':
            for row in children(node,W,'tr'):
                chunks.append(' '.join(visible_text(c) for c in children(row,W,'tc')))
    editable=compact(' '.join(chunks));cursor=0;report=[]
    with fitz.open(stream=source,filetype='pdf') as pdf:
        for i,page in enumerate(pdf):
            missing=[];out_of_order=[];rotated=[];horizontal=0
            for block in page.get_text('dict',sort=True)['blocks']:
                if block['type']!=0:continue
                for line in block['lines']:
                    t=compact(''.join(s['text'] for s in line['spans']))
                    if not t:continue
                    if re.fullmatch(r'\d{1,4}',t) and line['bbox'][1]>page.rect.height*.9:continue
                    if abs(math.degrees(math.atan2(line['dir'][1],line['dir'][0])))>1:
                        rotated.append(t);continue
                    horizontal+=1
                    pos=editable.find(t,cursor)
                    if pos>=0:cursor=pos+len(t)
                    elif t in editable:out_of_order.append(t)
                    else:missing.append(t)
            report.append({'page':i+1,'horizontal_lines':horizontal,'missing_or_visual_lines':missing,'out_of_order_or_repeated':out_of_order,'rotated_lines':rotated,'source_images':len(page.get_image_info()),'review_required':bool(missing or out_of_order or rotated)})
    return {'pages':report,'editable_table_count':len(p.document.getElementsByTagNameNS(W,'tbl')),'word_math_count':len(p.document.getElementsByTagNameNS(M,'oMath')),'drawing_count':len(p.document.getElementsByTagNameNS(W,'drawing')),'status':'REVIEW' if any(r['review_required'] for r in report) else 'HORIZONTAL_TEXT_MATCH_ONLY','layout_verified':False}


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
    independent=independent_pdf_audit(source,data)
    (a.out/'import-report.json').write_text(json.dumps(report,indent=2,ensure_ascii=False));(a.out/'independent-report.json').write_text(json.dumps(independent,indent=2,ensure_ascii=False))
    print(json.dumps({'pages':len(report),'raster_pages':[r['page'] for r in report if r['kind']=='raster'],'review_pages':[r['page'] for r in independent['pages'] if r['review_required']],'editable_tables':independent['editable_table_count'],'drawings':independent['drawing_count'],'word_math':independent['word_math_count']},ensure_ascii=False))
if __name__=='__main__':main()
