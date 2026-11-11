"""Checks the local checkpoint (docs/development-state.json) against the repository.

Usage:
  python scripts/check_checkpoint.py            # structural checks; staleness reported as warnings
  python scripts/check_checkpoint.py --strict   # also requires tests to be recorded at the last completed commit
                                                # and a clean working tree

The checkpoint files are local and git-excluded, so this script reads them from disk and exits 0 with a notice when
they are absent. Nothing here runs the test suite or changes any file.
"""
import argparse
import datetime
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATE_PATH = ROOT / 'docs' / 'development-state.json'
ROUND_STATUSES = {'not_started', 'in_progress', 'implemented', 'implemented_with_open_validation', 'complete',
                  'core_complete'}
TASK_STATUSES = {'pending', 'in_progress'}


HISTORICAL_KEYS = ('tests_last_run', 'round4_next', 'next_exact_action', 'round4_commits', 'round5_commits',
                   'backlog_commits', 'i18n_commits', 'commits_this_session', 'red_green_evidence',
                   'synthetic_benchmarks', 'qualification_copy_census', 'qualification_fallback')


def validate(state: dict, *, commit_exists, schema_version: int, head: str | None = None, strict: bool = False,
             dirty: bool = False, same_commit=None, now=None) -> tuple[list[str], list[str]]:
    """Returns (errors, warnings). Pure: every repository fact is passed in.

    ``same_commit(a, b)`` says whether two revisions name the same commit; ``now`` is the current UTC time.
    """
    errors: list[str] = []
    warnings: list[str] = []
    now = now or datetime.datetime.now(datetime.timezone.utc)
    last = state.get('last_completed_commit', '')
    if not last or not commit_exists(last):
        errors.append(f'last_completed_commit {last!r} does not exist in Git')
    elif strict and same_commit is not None and not same_commit(last, 'HEAD'):
        errors.append(f'last_completed_commit {last!r} is not HEAD: record the work committed since, or check out {last}')

    # Current state and history are kept apart: a superseded key at the top level reads as current.
    for key in HISTORICAL_KEYS:
        if key in state:
            errors.append(f'{key!r} is historical: move it under "historical" or remove it')

    if state.get('schema_version') != schema_version:
        errors.append(f"schema_version {state.get('schema_version')!r} does not match the migrations in code "
                      f'({schema_version})')
    schema_check = state.get('schema_check')
    if isinstance(schema_check, dict) and schema_check.get('version') != state.get('schema_version'):
        errors.append(f"schema_check version {schema_check.get('version')!r} disagrees with schema_version "
                      f"{state.get('schema_version')!r}")

    tests = state.get('tests') or {}
    for field in ('date_utc', 'commit', 'command', 'passed', 'skipped', 'failed'):
        if field not in tests:
            errors.append(f'tests.{field} is missing')
    if tests.get('date_utc'):
        try:
            when = datetime.datetime.fromisoformat(tests['date_utc'].replace('Z', '+00:00'))
        except ValueError:
            errors.append(f"tests.date_utc {tests['date_utc']!r} is not an ISO timestamp")
        else:
            if when.tzinfo is None:
                when = when.replace(tzinfo=datetime.timezone.utc)
            if when > now + datetime.timedelta(minutes=5):
                errors.append(f"tests.date_utc {tests['date_utc']!r} is in the future")
    if tests.get('commit') and not commit_exists(tests['commit']):
        errors.append(f"tests.commit {tests['commit']!r} does not exist in Git")
    for field in ('passed', 'skipped', 'failed'):
        if field in tests and not (isinstance(tests[field], int) and tests[field] >= 0):
            errors.append(f'tests.{field} must be a non-negative integer')
    if tests.get('failed'):
        errors.append(f"tests.failed is {tests['failed']}: a recorded baseline must not contain failures")
    if strict:
        if tests.get('commit') != last:
            errors.append(f"tests were run at {tests.get('commit')!r}, not at the last completed commit {last!r}: "
                          'rerun the suite and record it')
        if dirty:
            errors.append('the working tree has uncommitted changes, so no commit can be the tested state')
    elif tests.get('commit') and tests.get('commit') != last:
        warnings.append(f"tests were run at {tests.get('commit')}, last completed commit is {last}")
    if head and last and head != last and not strict:
        warnings.append(f'HEAD is {head}; last_completed_commit is {last}')

    rounds = state.get('rounds') or {}
    for name, info in rounds.items():
        status = info.get('status')
        if status not in ROUND_STATUSES:
            errors.append(f'round {name}: unknown status {status!r}')
        commits = info.get('commits', [])
        if status == 'not_started' and commits:
            errors.append(f'round {name} is marked not_started but lists commits {commits}')
        for commit in commits:
            if not commit_exists(commit):
                errors.append(f'round {name}: commit {commit} does not exist in Git')
        done = set(info.get('done', []))
        open_items = set(info.get('open', []))
        overlap = done & open_items
        if overlap:
            errors.append(f'round {name}: items listed as both done and open: {sorted(overlap)}')
        if status == 'complete' and open_items:
            errors.append(f'round {name} is complete but still lists open items')

    tasks = state.get('tasks') or []
    task_ids = set()
    for task in tasks:
        task_id = task.get('id')
        if not task_id:
            errors.append('a task has no id')
            continue
        if task_id in task_ids:
            errors.append(f'task {task_id} is listed twice')
        task_ids.add(task_id)
        if task.get('status') not in TASK_STATUSES:
            errors.append(f"task {task_id} is in the active backlog with status {task.get('status')!r}; "
                          'completed work belongs in history')

    next_action = state.get('next_action') or {}
    if tasks and next_action.get('task') not in task_ids:
        errors.append(f"next_action refers to {next_action.get('task')!r}, which is not an active task "
                      '(it may be completed)')
    if next_action.get('task') and not next_action.get('text'):
        errors.append('next_action has a task but no text')

    if tasks and not next_action.get('task'):
        errors.append('next_action is empty while tasks remain: name the task to do next')

    for milestone in state.get('history', []):
        commit = milestone.get('commit')
        if commit and not commit_exists(commit):
            errors.append(f"history milestone {milestone.get('title')!r}: commit {commit} does not exist")
        if milestone.get('status') != 'done':
            errors.append(f"history entry {milestone.get('id')!r} is not done: unfinished work belongs in tasks")
        if milestone.get('status') == 'done' and milestone.get('id') in task_ids:
            errors.append(f"task {milestone.get('id')} is both done in history and pending in the backlog")

    resolved = {item.get('item') for item in state.get('resolved_limits', [])}
    for limit in state.get('known_limits', []):
        if limit in resolved:
            errors.append(f'known limit {limit!r} is also recorded as resolved')
    return errors, warnings


def _git(*args: str) -> tuple[int, str]:
    result = subprocess.run(['git', '-C', str(ROOT), *args], capture_output=True, text=True)
    return result.returncode, result.stdout.strip()


def repository_facts() -> dict:
    def commit_exists(rev: str) -> bool:
        return _git('cat-file', '-e', f'{rev}^{{commit}}')[0] == 0
    def same_commit(a: str, b: str) -> bool:
        first = _git('rev-parse', '--verify', f'{a}^{{commit}}')
        second = _git('rev-parse', '--verify', f'{b}^{{commit}}')
        return first[0] == 0 and second[0] == 0 and first[1] == second[1]
    _, head = _git('rev-parse', '--short', 'HEAD')
    _, porcelain = _git('status', '--porcelain')
    return {'commit_exists': commit_exists, 'same_commit': same_commit, 'head': head, 'dirty': bool(porcelain)}


def schema_version() -> int:
    sys.path.insert(0, str(ROOT / 'src'))
    from meloshelf.infrastructure.database import SCHEMA_VERSION
    return SCHEMA_VERSION


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--strict', action='store_true')
    parser.add_argument('--state', type=Path, default=STATE_PATH)
    args = parser.parse_args(argv)
    if not args.state.exists():
        print(f'no local checkpoint at {args.state}; nothing to check')
        return 0
    state = json.loads(args.state.read_text(encoding='utf-8'))
    facts = repository_facts()
    errors, warnings = validate(state, commit_exists=facts['commit_exists'], schema_version=schema_version(),
                                head=facts['head'], strict=args.strict, dirty=facts['dirty'],
                                same_commit=facts['same_commit'])
    for line in warnings:
        print(f'warning: {line}')
    for line in errors:
        print(f'error: {line}')
    if errors:
        print(f'checkpoint check failed: {len(errors)} error(s)')
        return 1
    print('checkpoint check passed' + (' (strict)' if args.strict else ''))
    return 0


if __name__ == '__main__':
    sys.exit(main())
