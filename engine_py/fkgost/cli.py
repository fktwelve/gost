"""Offline developer CLI. Input is never overwritten."""
import argparse
import json
from pathlib import Path
import sys

from .integrity import validate
from .opc import Limits, PackageError
from .pipeline import analyze, format_docx
from .web_export import format_site_docx


def read_limited(path):
    with path.open("rb") as stream:
        return stream.read(Limits().archive + 1)


def main(argv=None):
    parser = argparse.ArgumentParser(prog="fkgost")
    parser.add_argument("--profile", type=Path, default=Path(__file__).parents[2] / "profiles" / "default.json")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("analyze", "format", "format-site", "validate"):
        command = sub.add_parser(name)
        command.add_argument("input", type=Path)
        if name != "analyze":
            command.add_argument("output", type=Path)
        if name in {"format", "format-site"}:
            command.add_argument("--options", type=Path)
    args = parser.parse_args(argv)
    try:
        source = read_limited(args.input)
        if args.command == "validate":
            result = validate(source, read_limited(args.output))
        else:
            profile = json.loads(args.profile.read_text(encoding="utf-8"))
            if args.command in {"format", "format-site"}:
                options = json.loads(args.options.read_text(encoding="utf-8")) if args.options else {}
                if args.command == "format-site":
                    # Match the worker contract; don't write rejected output.
                    result = format_site_docx(source, profile, options)
                    if result["independent_acceptance"]["status"] == "FAIL":
                        print(json.dumps(result["independent_acceptance"], ensure_ascii=False), file=sys.stderr)
                        return 2
                else:
                    # Historical offline developer path, kept for existing callers.
                    result = format_docx(source, profile, options)
                output = result.pop("bytes")
                with args.output.open("xb") as stream:
                    stream.write(output)
            else:
                result = analyze(source, profile)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 2 if result.get("status") == "FAIL" else 0
    except (OSError, ValueError, PackageError) as error:
        print(str(error), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
