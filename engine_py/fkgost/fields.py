"""Construction and inspection of native Word fields."""
import re

from .opc import W
from .word import XML, attr, element, ensure


def field_instructions(node):
    full = node.getElementsByTagNameNS(W, "instrText")
    parts = ["".join(child.data for child in item.childNodes if child.nodeType == child.TEXT_NODE)
             for item in full]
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
