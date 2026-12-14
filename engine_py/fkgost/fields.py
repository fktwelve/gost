"""Construction and inspection of native Word fields."""
import re

from .opc import W
from .word import XML, attr, element, ensure


def instruction_groups(node):
    """Read complex field codes as a whole, preserving original XML nodes.

    Word may split a single command across multiple instrText runs. Only
    join fragments inside the same explicit begin/separate/end field; legacy
    bare instrText is kept separate. Never join nested or adjacent commands.
    """
    groups, stack = [], []
    for item in node.getElementsByTagNameNS(W, '*'):
        if item.localName == 'fldChar':
            kind = item.getAttributeNS(W, 'fldCharType')
            if kind == 'begin':
                stack.append([[], False])
            elif kind in ('separate', 'end') and stack:
                parts, emitted = stack[-1]
                if not emitted and parts:
                    groups.append(tuple(parts))
                stack[-1][1] = True
                if kind == 'end':
                    stack.pop()
        elif item.localName == 'instrText':
            if stack and not stack[-1][1]:
                stack[-1][0].append(item)
            else:
                groups.append((item,))
    # Unclosed fields are not evidence for joining an instruction.
    for parts, emitted in stack:
        if not emitted:
            groups.extend((item,) for item in parts)
    return [("".join(c.data for item in group for c in item.childNodes
                     if c.nodeType == c.TEXT_NODE), group) for group in groups]


def field_instructions(node):
    parts = [code for code, _ in instruction_groups(node)]
    parts.extend(item.getAttributeNS(W, "instr") for item in node.getElementsByTagNameNS(W, "fldSimple"))
    return parts


def has_field(node, command):
    pattern = re.compile(r"(?:^|\s)" + re.escape(command) + r"(?:\s|$)", re.I)
    return any(pattern.search(instruction.strip()) for instruction in field_instructions(node))


def text_run(parent, text, style=None):
    run = element(parent, "r")
    if style:
        ensure(ensure(run, "rPr"), "rStyle", {"val": style})
    item = element(run, "t")
    if text != text.strip():
        attr(item, "space", "preserve", XML)
    item.appendChild(parent.ownerDocument.createTextNode(text))
    run.appendChild(item)
    return run


def field_runs(parent, instruction, result=None, *, style=None, dirty=False):
    runs = []
    for kind in ("begin", "code", "separate", "result", "end"):
        if kind == "result":
            if result is not None:
                runs.append(text_run(parent, str(result), style))
            continue
        run = element(parent, "r")
        if style:
            ensure(ensure(run, "rPr"), "rStyle", {"val": style})
        if kind == "code":
            tag = element(run, "instrText")
            attr(tag, "space", "preserve", XML)
            tag.appendChild(parent.ownerDocument.createTextNode(" " + instruction + " "))
        else:
            tag = element(run, "fldChar", {"fldCharType": kind})
            if kind == "begin" and dirty:
                attr(tag, "dirty", 1)
        run.appendChild(tag)
        runs.append(run)
    return runs


def append_field(parent, instruction, result=None, **options):
    for run in field_runs(parent, instruction, result, **options):
        parent.appendChild(run)
