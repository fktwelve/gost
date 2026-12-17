"""Run legacy + current tests with explicitly validated private fixture layout.

Usage: python -m scripts.run_private_suite /absolute/path/to/inputs
No private files are copied or published. Logs may contain private text; keep
stdout/stderr outside the release archive and anonymize any shared report.
"""
import argparse
import os
from pathlib import Path
import subprocess
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('inputs', type=Path, help='directory containing 01.docx ... 19.pdf')
    p.add_argument('--without-lo', action='store_true', help='explicitly skip real layout test; not release acceptance')
    args = p.parse_args()
    root = args.inputs.resolve()
    if (root / 'inputs').is_dir() and not (root / '01.docx').exists():
        root = root / 'inputs'
    expected = [root / f'{i:02d}.docx' for i in range(1, 12)] + [root / f'{i:02d}.pdf' for i in range(12, 20)]
    for path in expected:
        if not path.is_file() or path.stat().st_size == 0:
            p.error(f'Missing private fixture: {path.name}. Use the original private archive, not an empty folder.')
        if path.suffix == '.docx':
            with zipfile.ZipFile(path) as z:
                if 'word/document.xml' not in z.namelist() or z.testzip() is not None:
                    p.error(f'Invalid DOCX: {path.name}')
        else:
            with path.open('rb') as f:
                if f.read(5) != b'%PDF-':
                    p.error(f'Invalid PDF: {path.name}')
    env = dict(os.environ, FKGOST_PRIVATE_FIXTURES=str(root),
               FKGOST_REGRESSION_DOCX=str(root / '01.docx'),
               FKGOST_NEW_STRESS_1=str(root / '09.docx'),
               FKGOST_NEW_STRESS_2=str(root / '10.docx'),
               FKGOST_STRESS_FIXTURE=str(root / '08.docx'),
               FKGOST_REAL_LAYOUT='off' if args.without_lo else 'lo')
    print('Private fixtures preflight: 11 DOCX + 8 PDF; real layout ' + env['FKGOST_REAL_LAYOUT'], flush=True)
    # stdout and unittest's stderr share the saved log. Flush in order so
    # buffered diagnostics cannot appear after unittest's final verdict.
    return subprocess.call([sys.executable, '-u', '-m', 'unittest', 'discover', '-s', 'tests', '-v'], cwd=ROOT, env=env)


if __name__ == '__main__':
    raise SystemExit(main())
