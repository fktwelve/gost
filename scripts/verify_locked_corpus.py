"""Private FKGOST QA, run from a built checkout; does not alter gates or deploy.

python scripts/verify_locked_corpus.py --fixtures PRIVATE_19 --corpus LOCKED_30 \
    --lockfile EXTERNAL_LOCK_JSON --output FRESH_PRIVATE_DIRECTORY --mode docx-only

Requires Python test dependencies, LibreOffice Writer and its UNO bridge.
FKGOST_SOFFICE, FKGOST_UNO_PYTHON and FKGOST_UNO_PORT may specify that runtime.
All logs, documents and individual hashes are private. Only aggregate.json is
redacted. A successful local check is not release permission or native Word QA.
"""
import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
from zipfile import ZipFile



def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def lock(lines):
    return hashlib.sha256(''.join(sorted(lines)).encode('ascii')).hexdigest()


def inventory(fixtures, corpus, expected):
    names = [f'{n:02d}.docx' if n < 12 else f'{n:02d}.pdf' for n in range(1, 20)]
    named = {name: digest(fixtures / name) for name in names}
    require(lock(f'{name}:{sha}\n' for name, sha in named.items()) == expected["fixture_lock"],
            'private_fixture_mismatch')
    pairs = {}
    for p in corpus.rglob('*'):
        if p.suffix.lower() not in ('.pdf', '.docx'):
            continue
        require(p.is_file() and not p.is_symlink(), 'invalid_input')
        sha, kind = digest(p), p.suffix.lower()
        require(pairs.setdefault(sha, kind) == kind, 'inconsistent_extensions')
    require(set(named.values()) <= set(pairs), 'missing_fixture_in_corpus')
    require(Counter(pairs.values()) == {'.docx': 20, '.pdf': 10}, 'corpus_count_mismatch')
    require(lock(f'{sha}{kind}\n' for sha, kind in pairs.items()) == expected["corpus_lock"],
            'corpus_identity_mismatch')
    return pairs


def write_json(path, data):
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + '\n',
                   encoding='utf-8')
    tmp.replace(path)


def suite_report(log, exit_code):
    text = log.read_text(encoding='utf-8', errors='replace')
    # PyMuPDF emits this informational line on buffered stdout after
    # unittest's final stderr verdict. Keep every other diagnostic intact.
    notice = 'Consider using the pymupdf_layout package for a greatly improved page layout analysis.'
    text = '\n'.join(line for line in text.splitlines() if line != notice)
    totals = re.findall(r'^Ran (\d+) tests? in ', text, re.MULTILINE)
    total = int(totals[-1]) if len(totals) == 1 else 0
    skipped = sum(int(s) for s in re.findall(r'\bskipped=(\d+)\b', text))
    actual_layout = bool(re.search(r'^test_real_layout_not_mocked \([^\n]*\) \.\.\. ok\s*$',
                                   text, re.MULTILINE))
    passed = (exit_code == 0 and total > 0 and not skipped and actual_layout
              and text.rstrip().endswith('\nOK'))
    return {'tests': total, 'skipped': skipped, 'real_writer_layout': actual_layout,
            'exit': exit_code, 'status': 'PASS' if passed else 'HOLD'}


def matrix_report(path, exit_code):
    from scripts.stress_matrix import pair_grade
    rows = [json.loads(row) for row in path.read_text().splitlines()]
    require(len(rows) == 500 and {r['case_id'] for r in rows} == set(range(500)),
            'matrix_incomplete')
    grades = Counter(pair_grade(r) for r in rows)
    ops = sum(r['completed_operations'] for r in rows)
    ok = exit_code == 0 and grades == {'PASS': 500} and ops == 1000
    return {'cases': len(rows), 'operations': ops, 'grades': dict(grades), 'exit': exit_code,
            'status': 'PASS' if ok else 'HOLD'}


def corpus_report(folder, pairs, core, exit_code):
    from scripts.stress_parallel_corpus import full_pass
    summary = json.loads((folder / 'summary.json').read_text())
    rows = summary['records']
    require(summary['core_sha256'] == core and summary['blank_title'] is True
            and summary['expected_unique_inputs'] == 30 and len(rows) == 30
            and {r['sha256']: r['type'] for r in rows} == pairs, 'invalid_corpus_summary')
    groups = {kind: Counter() for kind in ('docx', 'pdf')}
    for row in rows:
        kind = row['type'][1:]
        counts = groups[kind]
        counts['inputs'] += 1
        require(row['core_sha256'] == core and row['blank_title'] is True,
                'different_core_or_title_mode')
        ops = row['operations']
        counts['operations'] += len(ops)
        complete = (row.get('complete') is True
                    and [op['iteration'] for op in ops] == [1, 2])
        counts['completed_pairs'] += int(complete)
        counts['stable_pairs'] += int(complete and ops[-1].get('stable') is True)
        if complete:
            for name in ('pass1.docx', 'pass2.docx'):
                with ZipFile(folder / row['sha256'] / name) as package:
                    require(package.testzip() is None and 'word/document.xml' in package.namelist(),
                            'invalid_download_package')
        if kind == 'pdf':
            audit = row.get('pdf_import', {})
            counts['pages'] += audit.get('pages', 0)
            counts['review_pages'] += len(audit.get('review_pages', []))
            counts['raster_pages'] += len(audit.get('raster_pages', []))
            counts['layout_verified'] += int(audit.get('layout_verified') is True)
        if (not complete or ops[-1].get('stable') is not True
                or any(op.get(key) not in ('PASS', 'REVIEW') for op in ops
                       for key in ('status', 'step_status'))
                or (kind == 'pdf' and row.get('pdf_import', {}).get('status') not in ('PASS', 'REVIEW'))):
            counts['FAIL'] += 1
        elif full_pass(row):
            counts['PASS'] += 1
        else:
            counts['REVIEW'] += 1
    for counts in groups.values():
        for key in ('PASS', 'REVIEW', 'FAIL'):
            counts.setdefault(key, 0)
    ok = exit_code == 0 and sum(g['PASS'] for g in groups.values()) == 30
    return {'unique_inputs': len(rows), 'operations': sum(g['operations'] for g in groups.values()),
            'status': 'PASS' if ok else 'HOLD', 'exit': exit_code, **groups}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--fixtures', type=Path, required=True)
    parser.add_argument('--corpus', type=Path, required=True)
    parser.add_argument('--lockfile', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--mode', choices=['docx-only', 'pdf-demo'], required=True)
    parser.add_argument('--workers', type=int, choices=range(1, 5), default=2)
    a = parser.parse_args()
    root = Path.cwd().resolve()
    fixtures, corpus, out = [x.resolve() for x in (a.fixtures, a.corpus, a.output)]
    if not (root / 'scripts/stress_parallel_corpus.py').is_file():
        parser.error('run from the project root')
    if not (fixtures / '01.docx').exists() and (fixtures / 'inputs').is_dir():
        fixtures = fixtures / 'inputs'
    if any(p.is_relative_to(root) for p in (fixtures, corpus, out)):
        parser.error('keep private fixtures, corpus and outputs outside the checkout')
    if out.exists() or any(out.is_relative_to(p) for p in (fixtures, corpus)):
        parser.error('use a new folder separate from inputs')
    sys.path.insert(0, str(root))
    from scripts.release_gate import core_hash
    from scripts.pages_artifact import inventory as pages_inventory
    os.umask(0o077)
    out.mkdir(parents=True, mode=0o700)
    receipt = {'mode': a.mode, 'publishes': False, 'release_approval': False,
               'pdf_scope': 'native diagnostic, not browser acceptance',
               'word_native': 'NOT RUN', 'state': 'IN_PROGRESS', 'steps': []}

    def save():
        write_json(out / 'aggregate.json', receipt)

    def run(stage, module, *args):
        row = {'stage': stage, 'state': 'RUNNING'}
        receipt['steps'].append(row)
        save()
        start = time.monotonic()
        with (out / (stage + '.log')).open('wb') as log:
            result = subprocess.run([sys.executable, '-m', 'scripts.' + module, *args],
                                    cwd=root, stdout=log, stderr=subprocess.STDOUT, check=False)
        row.update(state='FINISHED', exit=result.returncode, seconds=round(time.monotonic() - start, 2))
        save()
        return result.returncode

    save()
    try:
        expected = json.loads(a.lockfile.read_text(encoding="utf-8"))
        require(set(expected) == {"fixture_lock", "corpus_lock"} and
                all(isinstance(v, str) and re.fullmatch(r"[a-f0-9]{64}", v)
                    for v in expected.values()), 'invalid_lockfile')
        pairs = inventory(fixtures, corpus, expected)
        write_json(out / 'private-manifest.json', pairs)
        receipt.update(private_fixtures=19, locked_inputs=len(pairs), core_sha256=core_hash(),
                       pages_sha256=pages_inventory(root / 'dist')['pages_sha256'])
        require(run('manifest', 'pages_artifact', 'record', out / 'manifest.json',
                    '--release-mode', a.mode) == 0, 'artifact_check_failed')
        code = run('suite', 'run_private_suite', fixtures)
        receipt['suite'] = suite_report(out / 'suite.log', code)
        save()
        code = run('corpus', 'stress_parallel_corpus', corpus, out / 'corpus',
                   '--workers', str(a.workers), '--blank-title')
        receipt['corpus'] = corpus_report(out / 'corpus', pairs, receipt['core_sha256'], code)
        save()
        code = run('matrix', 'stress_matrix', '--cases', '500', '--workers', str(a.workers),
                   '--output', out / 'matrix.jsonl')
        receipt['matrix'] = matrix_report(out / 'matrix.jsonl', code)
        save()
        require(run('recheck', 'pages_artifact', 'check', out / 'manifest.json',
                    '--release-mode', a.mode) == 0, 'artifact_changed')
        require(core_hash() == receipt['core_sha256'] and inventory(fixtures, corpus, expected) == pairs,
                'core_or_inputs_changed')
        receipt['state'] = ('LOCAL_CHECKS_PASSED' if all(
            receipt[name]['status'] == 'PASS' for name in ('suite', 'corpus', 'matrix')) else 'HOLD')
    except Exception as exc:
        # Never publish exception text, paths or filenames in aggregate.json.
        receipt.update(state='HOLD', diagnostic=type(exc).__name__)
        (out / 'private-error.log').write_text(str(exc), encoding='utf-8')
    save()
    print(json.dumps(receipt, ensure_ascii=False, indent=2))
    return int(receipt['state'] != 'LOCAL_CHECKS_PASSED')


if __name__ == '__main__':
    raise SystemExit(main())
