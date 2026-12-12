"""Bounded measured image placement trials; no report-specific names or pages."""
import re
from engine_py.fkgost.opc import W,WP,A,children,first
from engine_py.fkgost.objects import PIC,extent_size,set_size
from engine_py.fkgost.analyze import text
from engine_py.fkgost.word import ensure,element,value

def optimize_figures(package,body,measure,max_trials=2):
    from .word_pages import empty_layout_paragraph
    blocks=children(body); markers=[]; candidates=[]
    uid=max([int(value(m,'id')) for m in package.document.getElementsByTagNameNS(W,'bookmarkStart') if value(m,'id').isdigit()],default=-1)+1
    def mark(p,end=False):
        nonlocal uid
        name=f'fk_layout_{uid}'; a=element(p,'bookmarkStart',{'id':uid,'name':name}); b=element(p,'bookmarkEnd',{'id':uid});uid+=1
        anchor=None if end else next((n for n in children(p) if n.localName!='pPr'),None)
        p.insertBefore(a,anchor);p.insertBefore(b,anchor);markers.extend((a,b));return name
    def forced(p):
        q=first(first(p,W,'pPr'),W,'pageBreakBefore')
        return (q is not None and value(q) not in {'0','false','off'}) or any(value(x,'type') in {'page','column'} for x in p.getElementsByTagNameNS(W,'br')) or first(first(p,W,'pPr'),W,'sectPr') is not None
    for i,p in enumerate(blocks):
        if p.localName!='p' or text(p).strip() or forced(p):continue
        inline=p.getElementsByTagNameNS(WP,'inline')
        if len(inline)!=1:continue
        pics=inline[0].getElementsByTagNameNS(PIC,'pic')
        if len(pics)!=1:continue
        e=first(inline[0],WP,'extent'); transform=first(first(pics[0],PIC,'spPr'),A,'xfrm'); f=first(transform,A,'ext')
        if not extent_size(e) or not extent_size(f) or transform.hasAttribute('rot'):continue
        prev=next((x for x in reversed(blocks[:i]) if not empty_layout_paragraph(x)),None)
        cap=next((x for x in blocks[i+1:] if not empty_layout_paragraph(x)),None)
        if prev is None or prev.localName!='p' or not text(prev).strip() or forced(prev) or prev.getElementsByTagNameNS(W,'drawing'):continue
        if value(first(first(prev,W,'pPr'),W,'outlineLvl')) in set(map(str,range(9))):continue
        if re.match(r'^\s*(Рисунок|Таблица|Продолжение таблицы)\s+',text(prev),re.I):continue
        if cap is None or cap.localName!='p' or not re.match(r'^\s*Рисунок\s+',text(cap),re.I) or forced(cap):continue
        if any(forced(q) for q in blocks[blocks.index(prev)+1:i]):continue
        if extent_size(e)[1]<3000000:continue
        candidates.append((mark(prev,True),mark(p),mark(cap,True),e,f,extent_size(e),extent_size(f),cap))
    if not candidates:return []
    accepted=[]
    try:
        baseline=measure(package)
        pending=[c for c in candidates if all(n in baseline for n in c[:3]) and int(baseline[c[1]])==int(baseline[c[0]])+1]
        for scale in (.85,.72)[:max_trials]:
            if not pending:break
            trial=[]
            for c in pending:
                _,_,_,e,f,es,fs,cap=c
                if es[0]*scale<3240000:continue
                for node,size in ((e,es),(f,fs)):set_size(node,max(1,int(size[0]*scale)),max(1,int(size[1]*scale)))
                prop=ensure(cap,'pPr'); k=first(prop,W,'keepNext'); old=value(k) if k is not None else None
                ensure(prop,'keepNext',{'val':0});trial.append((c,old))
            if not trial:break
            result=measure(package); remaining=[]
            for c,old in trial:
                a,b,d,e,f,es,fs,cap=c
                if all(n in result for n in (a,b,d)) and result[a]==result[b]==result[d]:
                    accepted.append((c,old,scale));continue
                set_size(e,*es);set_size(f,*fs)
                ensure(ensure(cap,'pPr'),'keepNext',{'val':old or 0});remaining.append(c)
            pending=remaining
        if accepted:
            final=measure(package); good=[]
            for c,old,scale in accepted:
                a,b,d,e,f,es,fs,cap=c
                if all(n in final for n in (a,b,d)) and final[a]==final[b]==final[d]:good.append((b,scale))
                else:
                    set_size(e,*es);set_size(f,*fs);ensure(ensure(cap,'pPr'),'keepNext',{'val':old or 0})
            return good
        return []
    finally:
        for m in markers:
            if m.parentNode is not None:m.parentNode.removeChild(m)
