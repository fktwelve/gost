"""Recover plain report paragraphs separated by manual line breaks."""
import re
from .analyze import protected_front
from .analyze import visible_text, paragraph_style
from .opc import Package, PackageError, W, M, first, children
from .word import element, save, value
from .title import find_cover

def equation(s):
    return (len(s)<=512 and re.fullmatch(r'(?:Тогда\s+)?(?:[A-Za-z]{1,3}[₀-₉]*|ln\([A-Za-z₀-₉/]+\))\s*=\s*[A-Za-z₀-₉0-9.()=·+*/^ −-]+',s)
            and re.search(r'[·/^]|\bln\(',s) and s.count('(')==s.count(')'))

def math_line(p,s):
    doc=p.ownerDocument
    def add(parent,name,text=None):
        n=doc.createElementNS(M,'m:'+name)
        parent.appendChild(n)
        if text is not None:n.appendChild(doc.createTextNode(text))
        return n
    def run(parent,t):
        add(add(parent,'r'),'t',t)
    math=add(p,'oMath')
    if s.startswith('Тогда '):
        r=add(math,'r')
        add(add(r,'rPr'),'nor')
        add(r,'t','Тогда ')
        s=s[6:]
    # Stack only explicit parenthesized quotients with a complete denominator.
    for term in re.split(r'(\((?:[^()]|\([^()]*\))+\)\s*/\s*(?:ln\([^()]+\)|-?\d+(?:\.\d+)?)(?=\s*(?:=|$)))',s):
        if re.fullmatch(r'\((?:[^()]|\([^()]*\))+\)\s*/\s*(?:ln\([^()]+\)|-?\d+(?:\.\d+)?)',term):
            numerator,denominator=re.split(r'(?<=\))\s*/\s*',term,maxsplit=1)
            frac=add(math,'f')
            run(add(frac,'num'),numerator)
            run(add(frac,'den'),denominator)
            continue
        for part in re.split(r'([A-Za-z]+\^[+-]?\d+(?:\.\d+)?)',term):
            if '^' in part and re.fullmatch(r'[A-Za-z]+\^[+-]?\d+(?:\.\d+)?',part):
                base,power=part.split('^')
                sup=add(math,'sSup')
                run(add(sup,'e'),base)
                run(add(sup,'sup'),power)
            elif part:run(math,part)

def linear(node):
    if node.localName=='t':
        return ''.join(c.data for c in node.childNodes)
    separator={'f':'/','sSup':'^'}.get(node.localName,'')
    return separator.join(linear(c) for c in children(node))

def recover(source):
    pkg=Package(source)
    body=first(pkg.document.documentElement,W,'body')
    if protected_front(body):return source
    cover=find_cover(body)
    changed=False
    for p in children(body)[cover[0]+1 if cover else 0:]:
        if p.localName!='p' or paragraph_style(p) not in ('','Normal','a1'):continue
        if not (p.getElementsByTagNameNS(W,'br') or p.getElementsByTagNameNS(W,'cr') or '=' in visible_text(p)):continue
        if any(c.namespaceURI!=W or c.localName not in ('pPr','r','proofErr') for c in children(p)):continue
        if any(p.getElementsByTagNameNS(W,k) for k in ('sectPr','numPr','outlineLvl','pageBreakBefore','vertAlign','vanish')):continue
        if any(c.namespaceURI!=W or c.localName not in ('rPr','t','tab','br','cr') or
               c.localName=='br' and value(c,'type') not in ('','textWrapping',None)
               for r in children(p,W,'r') for c in children(r)):continue
        lines=[s.strip() for s in visible_text(p).splitlines() if s.strip()]
        if not lines or any('\t' in s for s in lines):continue
        if not any(equation(s) for s in lines) and not (len(lines)>1 and
                (sum(bool(re.match(r'^(?:\d+[.)]|•)\s',s)) for s in lines)>=2 or
                 all(s.endswith(('.',':',';','!','?')) for s in lines[:-1]))):continue
        for s in lines:
            q=element(body,'p')
            if equation(s):math_line(q,s)
            else:
                t=element(q,'t')
                t.appendChild(pkg.document.createTextNode(s))
                q.appendChild(element(q,'r')).appendChild(t)
            if re.sub(r'\s+','',linear(q))!=re.sub(r'\s+','',s):
                raise PackageError('Изменилось содержание строки при преобразовании формулы.')
            body.insertBefore(q,p)
        body.removeChild(p)
        changed=True
    if not changed:return source
    save(pkg,pkg.main,pkg.document)
    return pkg.write()
