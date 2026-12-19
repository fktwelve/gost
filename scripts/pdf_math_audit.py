"""Independent, local proof for a small subset of numbered equations.

Read raw PDF text positions and actual drawn lines; reverse the emitted OMML
tree to its source spelling. Never call reconstruction, trust its label data
or use a page-wide count to establish identity. Not a visual/layout verdict.
"""
import re
import fitz
from engine_py.fkgost.opc import W, M, children


def _check(condition):
    if not condition:
        raise ValueError('unsupported or ambiguous equation')


def _parts(node, *tags):
    parts=children(node)
    _check([(n.namespaceURI,n.localName) for n in parts]==[(M,t) for t in tags])
    return parts


def _text(node):
    _check(len(node.childNodes)==1 and node.firstChild.nodeType==node.TEXT_NODE)
    return node.firstChild.data


def _clean(text):
    return re.sub(r' */ *','/',' '.join(text.split()))


def _fragment(node):
    """Only decode known XML. In particular a plain baseline '2' never
    stands for an exponent, nor can a linear slash stand for a drawn bar."""
    _check(node.namespaceURI==M)
    tag=node.localName
    if tag=='r':
        props,t=children(node)
        _check((props.namespaceURI,props.localName,t.namespaceURI,t.localName)==(W,'rPr',M,'t'))
        _check(all(c.namespaceURI==W and c.localName in ('rFonts','sz') for c in children(props)))
        value=_text(t)
        _check(not re.search(r'[√^₀-₉⁰¹²³⁴⁵⁶⁷⁸⁹ₛₚ]',value))
        return value
    if tag in ('sSup','sSub'):
        base,index=_parts(node,'e','sup' if tag=='sSup' else 'sub')
        term=_fragment(_parts(base,'r')[0])
        _check(re.fullmatch(r'[A-Za-zА-Яа-яЁё]+|[Α-Ωα-ω]+',term))
        power=_seq(index)
        if re.fullmatch('[0-9]+',power):
            return term+power.translate(str.maketrans('0123456789','⁰¹²³⁴⁵⁶⁷⁸⁹' if tag=='sSup' else '₀₁₂₃₄₅₆₇₈₉'))
        if tag=='sSub':
            _check(power in ('s','p'))
            return term+{'s':'ₛ','p':'ₚ'}[power]
        return term+'^('+power+')'
    if tag=='rad':
        props,degree,body=_parts(node,'radPr','deg','e')
        hide,=_parts(props,'degHide')
        _check(hide.getAttributeNS(M,'val')=='1' and not children(degree))
        return '√('+_seq(body)+')'
    if tag=='f':
        # Only a single fraction occupying a whole radical or exponent.
        _check(node.parentNode.localName in ('e','sup') and len(children(node.parentNode))==1)
        def operand(n):
            v=_seq(n)
            return v if re.fullmatch(r'[\w₀-₉⁰¹²³⁴⁵⁶⁷⁸⁹]+',v) else '('+v+')'
        return '/'.join(operand(n) for n in _parts(node,'num','den'))
    raise ValueError('unknown math node')


def _seq(node):
    return _sequence(children(node))


def _sequence(items):
    _check(items)
    out=''
    for item in items:
        value=_fragment(item)
        if item.localName in ('sSup','sSub') and out[-1:].isalpha():
            # Only accept a boundary between a Greek factor and a Latin
            # symbol; e.g. πD², never (πD)² or an arbitrary split of AB².
            _check(re.fullmatch('[Α-Ωα-ω]',out[-1]) and re.match('[A-Za-z]',value))
        out+=value
    return out


def _output(p):
    items=children(p)
    if items and items[0].namespaceURI==W and items[0].localName=='pPr':
        items=items[1:]
    eq,label=items
    _check((eq.namespaceURI,eq.localName,label.namespaceURI,label.localName)==(M,'oMath',W,'r'))
    t,=children(label)
    _check(t.namespaceURI==W and t.localName=='t')
    match=re.fullmatch(r'\(([0-9]+)\)',_text(t))
    _check(match)
    parts=children(eq)
    if parts and parts[-1].localName=='f':
        result=(_clean(_sequence(parts[:-1])),*(_clean(_seq(v)) for v in _parts(parts[-1],'num','den')))
    else:
        result=(_clean(_sequence(parts)),)
    return match[1],result


_LABEL=re.compile(r'(?:№ *[0-9]+|\[[0-9]+\]|\((?:форм\. *)?[0-9]+\)|[0-9]+[.)])',re.I)


def _line_text(line):
    _check(line['dir']==(1,0) and len(line['spans'])==1)
    span=line['spans'][0]
    _check(not span['flags']&1)
    return _clean(span['text'])


def _source(page):
    raw=page.get_text('dict',flags=fitz.TEXTFLAGS_DICT & ~fitz.TEXT_PRESERVE_IMAGES)
    rows=[(fitz.Rect(l['bbox']),l,' '.join(''.join(sp['text'] for sp in l['spans']).split()))
          for b in raw['blocks'] for l in b.get('lines',[]) if any(sp['text'].strip() for sp in l['spans'])]
    labels=[(r,l,t) for r,l,t in rows if _LABEL.fullmatch(t)]
    drawings=page.get_drawings()
    images=page.get_image_info()
    expressions=[]
    bottom=-1
    for box,line,text in sorted(rows,key=lambda a:a[0].y0):
        if not re.match(r'^[^=]{1,18}=',text) or text.count('=')!=1:continue
        inline=re.fullmatch(r'(.+=.+) \(([0-9]+)\)',text)
        candidates=[(r,l,t) for r,l,t in labels if box.y0<=((r.y0+r.y1)/2)<=box.y1
                    or 0<=r.y0-box.y1<=min(box.height,20)]
        if not candidates and not inline:continue
        _check(len(candidates)+bool(inline)==1 and _line_text(line)==_clean(text))
        owned=[line]
        band=fitz.Rect(box)
        if inline:
            expr,number=inline.groups()
        else:
            r,l,t=candidates[0]
            _check(_line_text(l)==t and (r.x1<box.x0 or r.x0>box.x1 or r.y0>=box.y1))
            owned.append(l)
            band|=r
            expr,number=text,re.search('[0-9]+',t)[0]
        result=(_clean(expr),)
        if expr.endswith('='):
            bars=[d for d in drawings if d['type']=='s' and len(d['items'])==1
                  and d['items'][0][0]=='l' and d['rect'].height<.15 and d['rect'].width>5
                  and 0<=d['rect'].x0-box.x1<box.height and box.y0<d['rect'].y0<box.y1]
            bar,=bars
            rule=bar['rect']
            values=[]
            for upper in (True,False):
                (r,l,t),=[(r,l,t) for r,l,t in rows if r.x0>=rule.x0 and r.x1<=rule.x1
                         and abs((r.x0+r.x1-rule.x0-rule.x1)/2)<1.5
                         and 0<(rule.y0-r.y1 if upper else r.y0-rule.y0)<box.height]
                values.append(_line_text(l))
                band|=r
                owned.append(l)
            result+=tuple(values)
        _check(band.y0>bottom and not any(band.y0<r.y1 and r.y0<band.y1 and
                    all(l is not obj for obj in owned) for r,l,_ in rows))
        _check(not any(band.intersects(fitz.Rect(im['bbox'])) for im in images))
        bottom=band.y1
        expressions.append((number,result))
    return expressions


def equation_evidence(page,group,scope):
    """All-or-nothing equation-local evidence. No source text in the result."""
    paragraphs=[p for p in group if p.getElementsByTagNameNS(M,'oMath')]
    if not paragraphs:return None
    try:
        _check(scope in ('source_spans','explicit') and not page.rotation)
        source=_source(page)
        _check(len(source)==len(paragraphs)==len({n for n,_ in source}))
        _check(all(p.namespaceURI==W and p.localName=='p' for p in paragraphs))
        _check(source==[_output(p) for p in paragraphs])
        return {'status':'NUMBERED_EXPRESSIONS_MATCH','equations':len(source),
                'drawn_fractions':sum(len(expr)==3 for _,expr in source),
                'digits_in_math':sum(c.isdigit() for _,expr in source for v in expr for c in v),
                'layout_verified':False}
    except (ValueError,TypeError,IndexError,RecursionError):
        return {'status':'UNRESOLVED','layout_verified':False}
