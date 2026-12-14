"""Veto unsafe local drafts containing ambiguous terminal digits.

This is not a release gate. It can only refuse a REVIEW_COPY. All numeric
and content checks use the complete source. A second, marker-free document
is generated privately only for a pixel-delta veto against the old layout.
"""
from io import BytesIO
from pathlib import Path
import hashlib
import shutil
import subprocess
import tempfile

import fitz
from docx import Document
from PIL import Image,ImageChops
from engine_py.fkgost.opc import Package,children,first,W,REL,A
from engine_py.fkgost.title import blank_title_prefix
from .pdf_audit_next import _rows,_block_text,independent_pdf_audit


def _need(condition):
    if not condition:
        raise ValueError('Не подтверждены нижние числа, рисунки или разбиение на страницы. DOCX не создан.')


def _body(data,output=False):
    """Compare editable payloads including cell boundaries and ordered media."""
    pkg=Package(data)
    body=first(pkg.document.documentElement,W,'body')
    nodes=children(body)
    if output:
        last=blank_title_prefix(body)
        _need(last is not None)
        nodes=nodes[last+1:]
        _need(_block_text(nodes[0])=='Содержание')
        _need(len(nodes)>3 and all(n.localName=='p' for n in nodes[:3]))
        nodes=nodes[3:]
    items=[];headings=0
    for node in nodes:
        if node.localName=='sectPr':continue
        _need(node.namespaceURI==W and node.localName in ('p','tbl'))
        if node.localName=='tbl':
            items.append(('cells',_rows(node)))
        elif value:=_block_text(node):
            style=first(first(node,W,'pPr'),W,'pStyle')
            if output and style is not None and style.getAttributeNS(W,'val')=='Heading1':
                headings+=1
                _need(node.getElementsByTagNameNS(W,'numId'))
                value=f'{headings}. {value}'
            items.append(('text',value))
        for image in node.getElementsByTagNameNS(A,'blip'):
            ref=image.getAttributeNS(REL.rstrip('/'),'embed')
            link=pkg.rels.get(pkg.main,{}).get(ref)
            _need(link and link[0]==REL+'image' and not link[2] and pkg.parts.get(link[1]))
            items.append(('png',hashlib.sha256(pkg.parts[link[1]]).digest()))
    if output:_need(headings==2)
    return items


def _render(old,current):
    office=shutil.which('soffice') or shutil.which('libreoffice')
    if not office:
        mac=Path('/Applications/LibreOffice.app/Contents/MacOS/soffice')
        if mac.is_file():office=str(mac)
    if not office:
        raise ValueError('Для сверки нижних чисел нужен локальный LibreOffice. Без проверки DOCX не создан.')
    with tempfile.TemporaryDirectory() as d:
        path=Path(d)
        files=[path/'reference.docx',path/'draft.docx']
        for target,b in zip(files,[old,current]):target.write_bytes(b)
        proc=subprocess.run([office,'-env:UserInstallation='+(path/'profile').as_uri(),
                            '--headless','--norestore','--convert-to','pdf','--outdir',str(path),*map(str,files)],
                            stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=45)
        _need(proc.returncode==0)
        output=[f.with_suffix('.pdf') for f in files]
        _need(all(f.is_file() and 0<f.stat().st_size<=30*1024*1024 for f in output))
        return [f.read_bytes() for f in output]


def _raster(page):
    _need(abs(page.rect.width-595.28)<1 and abs(page.rect.height-841.89)<1 and not page.rotation)
    p=page.get_pixmap(matrix=fitz.Matrix(2,2),colorspace=fitz.csRGB,alpha=False)
    return Image.frombytes('RGB',(p.width,p.height),p.samples)


def _require_printed_ink(page):
    """The renderer must not cover an existing word or part of the new number."""
    from collections import Counter
    log=page.get_bboxlog()
    traces=page.get_texttrace()
    clips=[]
    for op in page.get_drawings(extended=True):
        if op['type']=='clip':
            _need(len(op['items'])==1 and op['items'][0][0]=='re')
            clips.append(fitz.Rect(op['scissor']))
        else:_need(op['type'] in ('s','f','fs'))
    _need(not page.parent.get_ocgs() and traces and len(log)<=512)
    _need(Counter(chr(c[0]) for s in traces for c in s['chars'] if not chr(c[0]).isspace())==
          Counter(c for w in page.get_text('words') for c in w[4] if not c.isspace()))
    for s in traces:
        _need(s['type']==0 and s['opacity']==1 and not s['layer'] and s['dir']==(1,0)
              and s['color']==(0,0,0))
        box=fitz.Rect(s['bbox'])
        _need(page.rect.contains(box) and all(not c.intersects(box) or c.contains(box) for c in clips))
        _need(not any(tag!='fill-text' and box.intersects(fitz.Rect(rect))
                      for tag,rect in log[s['seqno']+1:]))



def _layout(source,native,prior,draft,markers):
    with fitz.open(stream=source,filetype='pdf') as src, fitz.open(stream=prior,filetype='pdf') as before, \
            fitz.open(stream=draft,filetype='pdf') as after:
        _need(len(src)==2 and len(before)==len(after)==4)
        doc=Document(BytesIO(native))
        media=iter(doc.part.related_parts[shape._inline.graphic.graphicData.pic.blipFill.blip.embed].blob
                   for shape in doc.inline_shapes)
        for j in range(4):
            a=before[j];b=after[j]
            _require_printed_ink(b)
            diff=ImageChops.difference(_raster(a),_raster(b)).getbbox()
            if j<2:
                _need(diff is None)
                continue
            physical=src[j-2]
            expected=[w[4] for w in physical.get_text('words',sort=True)]
            _need(expected and expected[-1]==markers[j-2])
            actual=b.get_text('words',sort=True)
            _need(len(actual)>=3)
            num=actual[-1]
            _need(num[4]==str(j+1) and num[1]>800 and abs((num[0]+num[2])/2-311.8)<3)
            printed=[w[4] for w in actual[:-1]]
            if physical.get_drawings():
                label='Таблица 1 – [Название таблицы]'.split()
                # Match the entire measured sequence, including the complete marker
                # and the single, explicit editor prompt immediately before the grid.
                _need(any(printed==expected[:i]+label+expected[i:] for i in range(len(expected))))
            else:_need(printed==expected)
            marker=fitz.Rect(actual[-2][:4])
            _need(marker.y1<780 and marker.y0>max(w[3] for w in actual[:-2]))
            _need(all(b.rect.contains(fitz.Rect(w[:4])) for w in actual))
            _need(diff and (marker+(-2,-2,2,2)).contains(fitz.Rect([v/2 for v in diff])))
            pics=b.get_image_info(xrefs=True)
            _need(len(pics)==len(physical.get_image_info()))
            for pic in pics:
                box=fitz.Rect(pic['bbox'])
                _need(box.y1<marker.y0 and b.rect.contains(box) and pic['xref']>0)
                _need(not any(box.intersects(fitz.Rect(w[:4])) for w in actual))
                pix=fitz.Pixmap(next(media))
                out=fitz.Pixmap(after,pic['xref'])
                _need((pix.width,pix.height,pix.n,pix.samples)==(out.width,out.height,out.n,out.samples))
        _need(next(media,None) is None)


def require_stable_draft(source,native,spans,formatted):
    """Fail closed on missing renderer, any changed payload or any non-local reflow."""
    try:
        _need(len(spans)==2 and all(r.get('preserved_footer_candidate') and r['review_required'] for r in spans))
        audit=independent_pdf_audit(source,native,ranges=[p['output_body_range'] for p in spans])
        _need(len(audit['pages'])==2)
        for page in audit['pages']:
            _need(page['token_sequence_match'] and not page['missing_or_visual_lines']
                  and not page['out_of_order_or_repeated'] and not page['rotated_lines']
                  and page['source_page_scope']=='source_spans' and page['repeated_footer_candidates']==1
                  and not page['table_mismatch'] and page['review_required'])
            if page['source_images'] or page['output_drawings']:
                _need((page.get('isolated_picture_flow') or {}).get('status')=='MATCH')
            if page['source_grids']:
                table=page['table_projection']
                _need(table and table['identity']=='UNIQUE' and table['cell_map']=='MATCH'
                      and table['external_flow']=='MATCH')
        expected=[]
        for item in _body(native):
            if item[0]=='cells':expected.append(('text','Таблица 1 – [Название таблицы]'))
            expected.append(item)
        _need(expected==_body(formatted,True))
        # Never a fallback or user output. Compare the full candidate (numbers
        # included) against the reference only after full payload validation.
        ref=Document(BytesIO(native))
        markers=[]
        for page in reversed(spans):
            p=ref.element.body[page['output_body_range'][1]-1]
            _need(p.tag=='{'+W+'}p')
            markers.insert(0,''.join(t.text or '' for t in p.iter('{'+W+'}t')))
            ref.element.body.remove(p)
        buf=BytesIO();ref.save(buf)
        from .process import process
        old,_=process(buf.getvalue(),blank_title=True)
        reference,current=_render(old,formatted)
        _layout(source,native,reference,current,markers)
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError('Не удалось проверить нижние числа и вёрстку. DOCX не создан.') from exc
