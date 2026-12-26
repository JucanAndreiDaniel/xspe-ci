#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""fast.py: the fast check of a change (fast.yml). The names check points at machines, ctil decides, and only what the base does not have counts.
 fast.py seed  REPO WORK COMMIT      main alone: reads all of it and keeps it for the others, a few minutes
  fast.py names REPO WORK BASE HEAD   which machines to load; writes plan.json, and flagged= for the workflow
  fast.py head  REPO CTIL             loads them; red= holds those that ctil refuses two times
  fast.py base  REPO CTIL RED         loads the red ones at the base: exit 1 only for a machine that is green there
What is not certain (a timeout, a tool that breaks) is said as undecided and is never red: a false alarm costs more than a miss."""
import collections, json, os, pathlib, pickle, re, signal, statistics, subprocess, sys, tempfile, time
from concurrent.futures import ThreadPoolExecutor
HERE = pathlib.Path(__file__).resolve().parent
MACHINES, LIMIT = 3, 90      # the most machines a change loads, and the seconds one may take (the timetable of the landings is of busier machines)

def say(s):
    print(s, flush=True); f = os.environ.get('GITHUB_STEP_SUMMARY')
    if f: open(f, 'a').write(s + '\n\n')
def put(k, v):
    print(f'{k}={v}', flush=True); f = os.environ.get('GITHUB_OUTPUT')
    if f: open(f, 'a').write(f'{k}={v}\n')

def pick(new, secs):
    """the machines, cheapest first for what they show; and how many findings no picked machine shows"""
    mid = statistics.median(secs.values()); left = [set(c) for c in new.values()]; out = []
    while left and len(out) < MACHINES:
        n = collections.Counter(c for s in left for c in s)
        c = min(sorted(n), key=lambda c: (secs.get(c, mid) > 2 * LIMIT, secs.get(c, mid) / n[c]))
        if secs.get(c, mid) > 2 * LIMIT: break                  # the run before landing has it
        out.append(c); left = [s for s in left if c not in s]
    return out, len(left)

def trim(work, keep):
    """the caches hold what the two trees need, and no more"""
    import names
    f = work / f'sums-{names.VERSION}.pickle'; s = pickle.loads(f.read_bytes()); t = {k: v for k, v in s.items() if k in keep[0]}
    if len(t) < len(s): f.write_bytes(pickle.dumps(t, 5))
    f = work / 'kept.pickle'
    if f.exists():
        k = pickle.loads(f.read_bytes()); t = {c: v[-3:] for c, v in k.items()}
        if any(len(v) > 3 for v in k.values()): f.write_bytes(pickle.dumps(t, 5))
    for c in work.glob('cases-*.json'):
        if c.stem[6:] not in keep[1]: c.unlink()

def seed_(repo, work, rev):
    sys.path.insert(0, str(HERE)); import names
    work = pathlib.Path(work).resolve(); t = time.time(); subprocess.run(['git', '-C', repo, 'checkout', '-q', '-f', '--detach', rev], check=True)
    b = names.blobs(repo, rev); k = work / f'cases-{b[1]}.json'
    if k.exists() and not (work / 'seen.json').exists(): k.unlink()
    _, T, read, _ = names.run(repo, work, rev, rev); trim(work, (set(b[0].values()), {b[1]}))
    say(f'main kept for the others in {time.time() - t:.0f} s'); print(T, read)
def names_(repo, work, base, head):
    sys.path.insert(0, str(HERE)); import names
    work = pathlib.Path(work).resolve(); t = time.time()
    if not (work / 'seen.json').exists(): say('undecided: nothing is kept of main yet, start a run without pr and head first'); put('flagged', ''); return
    for r in (base, head): subprocess.run(['git', '-C', repo, 'checkout', '-q', '-f', '--detach', r], check=True)   # brings all files at once
    T0 = time.time() - t; new, T, read, some = names.fast(repo, work, base, head, os.cpu_count())
    secs = json.loads((HERE / 'case-secs.json').read_text()); cases, left = pick(new, secs)
    print({'checkout': round(T0, 1), **{k: round(v, 1) for k, v in T.items()}}, 'files read', read)
    for (k, x, f), cs in sorted(new.items())[:60]: print(f'  {k} {x} {f} [{len(cs)}] {" ".join(cs[:3])}')
    say(f'names: {len(new)} to look at, {some} machine cases reached, in {time.time() - t:.0f} s' + (f'; ctil loads {" ".join(cases)}' if cases else '') + (f'; {left} left to the run before landing' if left else ''))
    pathlib.Path('plan.json').write_text(json.dumps(cases)); put('flagged', '1' if cases else '')

def load(repo, ctil, case):
    """('green' | 'red' | 'undecided', seconds, what ctil said)"""
    t = time.time()
    with tempfile.TemporaryDirectory() as d:
        p = subprocess.Popen([sys.executable, f'{repo}/tools/ci/check-machines.py', '--jobs', '1', '--timeout', str(LIMIT), '--ctil', ctil, '--work-dir', d, case],
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, start_new_session=True)
        try: o, _ = p.communicate(timeout=LIMIT + 15)
        except subprocess.TimeoutExpired:
            os.killpg(p.pid, signal.SIGKILL); p.communicate(); return 'undecided', time.time() - t, f'no answer in {LIMIT} s'
    t = time.time() - t; m = re.search(r'^FAIL .*gpu=.*\n((?: +.*\n?)*)', o, re.M)
    if p.returncode == 0 and re.search(r'^check-machines: 1/1 passed', o, re.M): return 'green', t, ''
    why = [l.strip() for l in (m[1] if m else '').splitlines() if l.strip()]
    if p.returncode != 1 or not why or re.search(r'timed out|not the \S+ this ctil was built from|out of memory|cannot allocate|Killed|signal', o, re.I):
        return 'undecided', t, (why or o.strip().splitlines() or ['no output'])[-1][:200]
    return 'red', t, '\n'.join(why[:12])
def each(repo, ctil, cases):
    ctil = str(pathlib.Path(ctil).resolve())
    if not os.path.exists(ctil): return {c: ('undecided', 0, 'no ctil for this tree') for c in cases}
    with ThreadPoolExecutor(3) as p: return dict(zip(cases, p.map(lambda c: load(repo, ctil, c), cases)))

def head_(repo, ctil):
    cases = json.loads(pathlib.Path('plan.json').read_text()); r = each(repo, ctil, cases); red = [c for c in cases if r[c][0] == 'red']
    again = each(repo, ctil, red)                           # by chance once is no red
    for c in red:
        if again[c][0] != 'red': r[c] = ('undecided', again[c][1], 'red once, not the second time')
    for c in cases: say(f'{c}: {r[c][0]} with the change, {r[c][1]:.0f} s' + (f'\n```\n{r[c][2]}\n```' if r[c][2] else ''))
    put('red', json.dumps([c for c in cases if r[c][0] == 'red']) if any(x[0] == 'red' for x in r.values()) else '')
def base_(repo, ctil, red):
    r = each(repo, ctil, json.loads(red)); bad = 0
    for c, (v, t, why) in r.items():
        if v == 'green': bad += 1; say(f'**{c}: broken by this change.** Green without it ({t:.0f} s), red with it; what ctil says is in the job before.')
        elif v == 'red': say(f'{c}: red without the change too, so not by it.')
        else: say(f'{c}: undecided, the base gave no answer ({why}).')
    sys.exit(1 if bad else 0)
if __name__ == '__main__': {'seed': seed_, 'names': names_, 'head': head_, 'base': base_}[sys.argv[1]](*sys.argv[2:])
