"""The local checkpoint must agree with Git, the migrations and its own history.

The rules are checked with a fake commit lookup, so they run anywhere. The last test reads the real local checkpoint
when it exists; it is skipped (with the reason shown) on a machine that has no checkpoint files.
"""
import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'scripts' / 'check_checkpoint.py'
KNOWN = {'aaa1111', 'bbb2222', 'ccc3333'}


def load_checker():
    spec = importlib.util.spec_from_file_location('check_checkpoint', SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


checker = load_checker()


def good_state():
    return {
        'last_completed_commit': 'ccc3333',
        'schema_version': 23,
        'tests': {'date_utc': '2026-11-11T02:06:38Z', 'commit': 'ccc3333', 'command': 'python -m pytest -q',
                  'passed': 1135, 'skipped': 4, 'failed': 0},
        'rounds': {
            '1': {'status': 'complete', 'commits': ['aaa1111']},
            '4': {'status': 'implemented_with_open_validation', 'commits': ['bbb2222'], 'done': ['F-a'], 'open': ['P1']},
        },
        'tasks': [{'id': 'P1', 'title': 'album covers', 'status': 'pending'}],
        'next_action': {'task': 'P1', 'text': 'run the cover path'},
        'history': [{'title': 'older milestone', 'commit': 'aaa1111', 'status': 'done'}],
        'known_limits': ['server error text English'],
        'resolved_limits': [{'item': 'untagged embedded-art requests', 'evidence': 'browser 2026-11-11'}],
    }


def check(state, **overrides):
    options = {'commit_exists': lambda rev: rev in KNOWN, 'schema_version': 23, 'head': 'ccc3333'}
    options.update(overrides)
    return checker.validate(state, **options)


def test_a_consistent_checkpoint_has_no_errors():
    errors, warnings = check(good_state())
    assert errors == [] and warnings == []


def test_an_unknown_last_completed_commit_is_an_error():
    state = good_state()
    state['last_completed_commit'] = 'fff9999'
    errors, _ = check(state)
    assert any('last_completed_commit' in e and 'does not exist' in e for e in errors)


def test_a_recorded_schema_that_disagrees_with_the_migrations_is_an_error():
    state = good_state()
    state['schema_version'] = 21
    errors, _ = check(state)
    assert any('schema_version' in e for e in errors)


def test_a_round_marked_not_started_cannot_list_commits():
    state = good_state()
    state['rounds']['5'] = {'status': 'not_started', 'commits': ['bbb2222']}
    errors, _ = check(state)
    assert any('round 5 is marked not_started' in e for e in errors)


def test_a_round_cannot_list_an_item_as_both_done_and_open():
    state = good_state()
    state['rounds']['4']['open'] = ['F-a']
    errors, _ = check(state)
    assert any('both done and open' in e for e in errors)


def test_a_complete_round_cannot_still_list_open_work():
    state = good_state()
    state['rounds']['1']['open'] = ['accuracy']
    errors, _ = check(state)
    assert any('round 1 is complete but still lists open items' in e for e in errors)


def test_next_action_cannot_point_at_a_task_that_is_not_active():
    state = good_state()
    state['next_action']['task'] = 'P0-old'
    errors, _ = check(state)
    assert any("next_action refers to 'P0-old'" in e for e in errors)


def test_completed_work_cannot_sit_in_the_active_backlog():
    state = good_state()
    state['tasks'].append({'id': 'P0', 'title': 'checkpoint', 'status': 'done'})
    errors, _ = check(state)
    assert any('task P0' in e and 'belongs in history' in e for e in errors)


def test_a_task_done_in_history_and_pending_in_the_backlog_is_an_error():
    state = good_state()
    state['history'].append({'id': 'P1', 'title': 'covers', 'status': 'done'})
    errors, _ = check(state)
    assert any('task P1 is both done in history' in e for e in errors)


def test_a_test_record_must_be_dated_and_tied_to_an_existing_commit():
    state = good_state()
    state['tests']['date_utc'] = 'yesterday'
    state['tests']['commit'] = 'fff9999'
    errors, _ = check(state)
    assert any('not an ISO timestamp' in e for e in errors)
    assert any("tests.commit 'fff9999' does not exist" in e for e in errors)


def test_a_recorded_baseline_with_failures_is_an_error():
    state = good_state()
    state['tests']['failed'] = 2
    errors, _ = check(state)
    assert any('tests.failed is 2' in e for e in errors)


def test_strict_mode_requires_tests_at_the_last_completed_commit_and_a_clean_tree():
    state = good_state()
    state['tests']['commit'] = 'aaa1111'
    errors, _ = check(state, strict=True, dirty=True)
    assert any('not at the last completed commit' in e for e in errors)
    assert any('uncommitted changes' in e for e in errors)


def test_outside_strict_mode_a_stale_test_record_is_only_a_warning():
    state = good_state()
    state['tests']['commit'] = 'aaa1111'
    errors, warnings = check(state)
    assert errors == []
    assert any('tests were run at aaa1111' in w for w in warnings)


def test_a_known_limit_that_is_also_resolved_is_an_error():
    state = good_state()
    state['known_limits'].append('untagged embedded-art requests')
    errors, _ = check(state)
    assert any('also recorded as resolved' in e for e in errors)


def test_the_local_checkpoint_passes_the_structural_checks_when_present():
    state_path = ROOT / 'docs' / 'development-state.json'
    if not state_path.exists():
        pytest.skip('no local checkpoint file on this machine (docs/development-state.json is git-excluded)')
    state = json.loads(state_path.read_text(encoding='utf-8'))
    facts = checker.repository_facts()
    errors, _ = checker.validate(state, commit_exists=facts['commit_exists'],
                                 schema_version=checker.schema_version(), head=facts['head'])
    assert errors == [], errors


# ── current state versus history, and staleness ─────────────────────────────────

def test_strict_mode_requires_the_last_completed_commit_to_be_head():
    errors, _ = check(good_state(), strict=True, same_commit=lambda a, b: False)
    assert any('is not HEAD' in e for e in errors)
    errors, _ = check(good_state(), strict=True, same_commit=lambda a, b: True)
    assert not any('is not HEAD' in e for e in errors)


@pytest.mark.parametrize('key', ['tests_last_run', 'round4_next', 'next_exact_action', 'round4_commits', 'commits_this_session'])
def test_superseded_keys_may_only_live_in_the_historical_section(key):
    state = good_state()
    state[key] = 'old value'
    errors, _ = check(state)
    assert any(f'{key!r} is historical' in e for e in errors)
    state = good_state()
    state['historical'] = {key: 'old value'}
    assert check(state)[0] == []


def test_a_history_entry_is_a_completed_milestone():
    state = good_state()
    state['history'].append({'id': 'H9', 'title': 'still running', 'status': 'pending'})
    errors, _ = check(state)
    assert any("history entry 'H9' is not done" in e for e in errors)


def test_a_recorded_schema_check_must_agree_with_the_schema_version():
    state = good_state()
    state['schema_check'] = {'version': 21}
    errors, _ = check(state)
    assert any('schema_check' in e for e in errors)


def test_a_test_record_dated_in_the_future_is_rejected():
    state = good_state()
    state['tests']['date_utc'] = '2999-01-01T00:00:00Z'
    errors, _ = check(state)
    assert any('in the future' in e for e in errors)


def test_while_tasks_remain_a_next_action_is_required():
    state = good_state()
    state['next_action'] = {}
    errors, _ = check(state)
    assert any('next_action' in e for e in errors)
