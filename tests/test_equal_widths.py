'''Equal peak widths: the fitter, the config setting, and the data browser's
refit choices. Needs numpy, scipy and pyyaml; no hardware, Qt or display.

    python -m pytest tests
'''

import json
import logging
import os
import sys

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from app import scanfit  # noqa: E402
from app.fitsettings import DEFAULT_EQUAL_WIDTHS, equal_widths_setting  # noqa: E402
from webapp import dataset, store  # noqa: E402


def synthetic_scan(profile='gauss', ratio=1.6, sig=(1.5, 1.5), gam=(1.0, 1.0),
                   noise=0.004, seed=0, n=200):
    '''A two peak scan over 72 to 104 mA on a gently curved baseline'''

    rng = np.random.default_rng(seed)
    x = np.linspace(72, 104, n)
    h2 = 0.10
    if profile == 'voigt':
        p = [85.0, sig[0], ratio * h2, 93.0, sig[1], h2, gam[0], gam[1]]
    else:
        p = [85.0, sig[0], ratio * h2, 93.0, sig[1], h2]
    p += [-2e-5, 1e-3, 0.02]  # quadratic baseline about mid scan
    y = scanfit.model(x, p, 88.0, profile) + rng.normal(0, noise, n)
    return x, y


# ---------------- the fitter ----------------

@pytest.mark.parametrize('profile,tied', [('gauss', 1), ('voigt', 2)])
@pytest.mark.parametrize('deg', [1, 2])
def test_width_map(profile, tied, deg):
    free = scanfit.ScanFitter(deg, profile, equal_widths=False)
    assert np.array_equal(free.expand, np.eye(free.n_pars))
    eq = scanfit.ScanFitter(deg, profile, equal_widths=True)
    assert eq.expand.shape == (eq.n_pars, eq.n_pars - tied)
    q = np.arange(1.0, eq.n_pars - tied + 1)
    pf = eq.expand @ q
    assert pf[4] == pf[1]
    if profile == 'voigt':
        assert pf[7] == pf[6]


def test_default_is_equal():
    assert DEFAULT_EQUAL_WIDTHS is True
    assert scanfit.ScanFitter().equal_widths is True


@pytest.mark.parametrize('profile', ['gauss', 'voigt'])
@pytest.mark.parametrize('deg', [1, 2])
def test_equal_fit_ties_widths_and_keeps_layout(profile, deg):
    x, y = synthetic_scan(profile)
    fitter = scanfit.ScanFitter(deg, profile, equal_widths=True)
    res = fitter.fit(x, y)
    assert res['ok'], res['message']
    pf = res['pf']
    assert len(pf) == fitter.n_pars
    assert np.shape(res['pcov']) == (fitter.n_pars, fitter.n_pars)
    assert len(res['pstd']) == fitter.n_pars
    assert np.all(np.isfinite(res['pstd']))
    assert pf[1] == pf[4]
    if profile == 'voigt':
        assert pf[6] == pf[7]
        # the tied widths carry one uncertainty, as they are one parameter
        assert res['pstd'][6] == res['pstd'][7]
    assert res['pstd'][1] == res['pstd'][4]


@pytest.mark.parametrize('profile', ['gauss', 'voigt'])
def test_free_fit_keeps_widths_apart(profile):
    x, y = synthetic_scan(profile, sig=(1.2, 2.0), gam=(0.6, 1.4), noise=0.001)
    res = scanfit.ScanFitter(2, profile, equal_widths=False).fit(x, y)
    assert res['ok'], res['message']
    w1, w2 = scanfit.ScanFitter(2, profile).widths(res['pf'])
    assert w2 > 1.3 * w1


def test_voigt_height_ratio_unbiased():
    '''40 synthetic Voigt scans with a true height ratio of 1.600 and equal widths'''

    ratios = []
    for seed in range(40):
        x, y = synthetic_scan('voigt', seed=seed)
        res = scanfit.ScanFitter(2, 'voigt', equal_widths=True).fit(x, y)
        assert res['ok'], res['message']
        ratios.append(res['pf'][2] / res['pf'][5])
    assert abs(np.mean(ratios) - 1.6) < 0.01
    assert np.std(ratios) < 0.03


def test_seed_from_free_fit():
    '''A free width seed, as left by a scan fit before the switch, is averaged'''

    x, y = synthetic_scan('voigt')
    free = scanfit.ScanFitter(2, 'voigt', equal_widths=False).fit(x, y)
    seed = list(free['pf'])
    seed[4] *= 1.3
    seed[7] *= 0.7
    res = scanfit.ScanFitter(2, 'voigt', equal_widths=True).fit(x, y, seed)
    assert res['ok'], res['message']
    assert res['pf'][1] == res['pf'][4] and res['pf'][6] == res['pf'][7]


# ---------------- the config setting ----------------

@pytest.mark.parametrize('settings,want', [
    ({'equal_peak_widths': True}, True),
    ({'equal_peak_widths': False}, False),
    ({}, True),
    (None, True),
])
def test_setting(settings, want):
    assert equal_widths_setting(settings) is want


@pytest.mark.parametrize('raw', ['false', 'no', 0, 1, None, 'equal'])
def test_bad_setting_warns_and_uses_default(raw, caplog):
    with caplog.at_level(logging.WARNING):
        assert equal_widths_setting({'equal_peak_widths': raw}) is True
    assert 'equal_peak_widths' in caplog.text


# ---------------- the data browser ----------------

@pytest.mark.parametrize('value,want', [
    ('equal', True), ('free', False), (None, None), ('', None), ('recorded', None)])
def test_widths_choice(value, want):
    assert dataset.widths_choice(value) is want


@pytest.mark.parametrize('value', ['Equal', 'true', '1', 'both'])
def test_widths_choice_rejects(value):
    with pytest.raises(ValueError):
        dataset.widths_choice(value)


def scan_raw(i, profile='gauss', equal=None, base_deg=2, sig=(1.5, 1.5)):
    '''An event file line as the DAQ writes it, its stored fit made here; equal
    None leaves the width mode out, as in files from before it was recorded'''

    x, y = synthetic_scan(profile, sig=sig, seed=i)
    res = scanfit.ScanFitter(base_deg, profile, equal_widths=bool(equal)).fit(x, y)
    raw = {'start_stamp': 1000.0 + 60 * i, 'stop_stamp': 1050.0 + 60 * i,
           'currs': x.tolist(), 'waves': [0.0] * len(x), 'rs': y.tolist(), 'times': [],
           'pf': res['pf'].tolist(), 'pstd': res['pstd'].tolist(), 'pcov': res['pcov'].tolist(),
           'x_ref': res['x_ref'], 'base_deg': base_deg, 'profile': profile,
           'fit_good': bool(res['ok']), 'fit_message': res['message'],
           'p1_zero': 0.16, 'p2_zero': 0.10}
    if equal is not None:
        raw['equal_widths'] = equal
    return raw


def test_event_reads_width_mode():
    assert dataset.Event(0, scan_raw(0, equal=True)).equal_widths is True
    assert dataset.Event(0, scan_raw(0, equal=False)).equal_widths is False
    assert dataset.Event(0, scan_raw(0)).equal_widths is False  # old files were free
    raw = scan_raw(0)
    raw['equal_widths'] = 'true'
    assert dataset.Event(0, raw).equal_widths is False
    assert dataset.Event(0, scan_raw(0, equal=True)).summary()['equal_widths'] is True


@pytest.fixture
def cache(tmp_path):
    return store.Store(str(tmp_path / 'cache.sqlite'), fit_workers=0)


def test_view_key_separates_widths(cache):
    keys = {cache.view_key('voigt', 2, None, w) for w in (None, True, False)}
    assert len(keys) == 3
    assert cache.view_key('voigt', 2, None) == cache.view_key('voigt', 2, None, None)


def test_tasks():
    free = dataset.Event(0, scan_raw(0, equal=False))
    old = dataset.Event(1, scan_raw(1))
    eq = dataset.Event(2, scan_raw(2, equal=True))
    events = [free, old, eq]

    def kinds(tasks):
        return [t[0] for t in tasks]

    # as recorded: everything kept
    assert kinds(store.Store._tasks(events, None, None, None, None)) == ['keep'] * 3
    # free: False is a real choice, the free and old scans keep their fits
    tasks = store.Store._tasks(events, None, None, None, False)
    assert kinds(tasks) == ['keep', 'keep', 'fit']
    assert tasks[2][5] is False
    # equal: the free and old scans are refit with equal widths
    tasks = store.Store._tasks(events, None, None, None, True)
    assert kinds(tasks) == ['fit', 'fit', 'keep']
    assert tasks[0][5] is True and tasks[1][5] is True
    # refit for another reason, widths as recorded: each keeps its own mode
    tasks = store.Store._tasks(events, 'voigt', None, None, None)
    assert kinds(tasks) == ['fit'] * 3
    assert [t[5] for t in tasks] == [False, False, True]
    assert all(t[3] == 'voigt' for t in tasks)


def write_run(folder, raws):
    path = os.path.join(folder, '2026-12-15_22-54-31__2026-12-15_23-42-56.txt')
    with open(path, 'w') as f:
        for raw in raws:
            f.write(json.dumps(raw) + '\n')
    return os.path.basename(path)


def test_run_views(tmp_path):
    '''Old free width scans: recorded and free keep the stored fits, equal
    refits them, and the cache keeps each apart across a restart'''

    data = tmp_path / 'data'
    data.mkdir()
    raws = [scan_raw(i, sig=(1.3, 1.8)) for i in range(4)]
    name = write_run(str(data), raws)
    db = str(tmp_path / 'cache.sqlite')

    def views():
        lib = store.Library(store.Store(db, fit_workers=0))
        run = lib.run(name, str(data))
        return {w: run.detail(widths=w) for w in ('recorded', 'free', 'equal', None)}

    for _ in range(2):  # the second pass is a server restart on the same cache
        v = views()
        stored = [r['pf'] for r in raws]
        assert np.allclose([e['pf'] for e in v['recorded']['events']], stored, rtol=0, atol=0)
        assert np.allclose([e['pf'] for e in v[None]['events']], stored, rtol=0, atol=0)
        assert not any(e['refit'] for e in v['recorded']['events'])
        assert not any(e['refit'] for e in v['free']['events'])
        assert v['equal']['widths'] == 'equal'
        for e in v['equal']['events']:
            assert e['refit'] and e['equal_widths']
            assert e['pf'][1] == e['pf'][4]

    lib = store.Library(store.Store(db, fit_workers=0))
    detail = lib.run(name, str(data)).event(0, widths='equal')
    assert detail['stored']['equal_widths'] is False
    assert detail['equal_widths'] is True
    assert len(detail['pcov']) == len(detail['pf'])


def test_default_widths_from_config(monkeypatch, tmp_path):
    monkeypatch.setattr(dataset, 'ROOT', str(tmp_path))
    assert dataset.default_equal_widths() is True  # no config at all
    (tmp_path / 'config.yaml').write_text('settings:\n    equal_peak_widths: false\n')
    assert dataset.default_equal_widths() is False
    (tmp_path / 'config.yaml').write_text('settings:\n    event_dir: data\n')
    assert dataset.default_equal_widths() is True
