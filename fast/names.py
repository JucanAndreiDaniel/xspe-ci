#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""names.py: which names does a change leave undefined in a machine that loads them?

Reads Lisp as text (git blobs, nothing is loaded or expanded). For each machine case it asks: is a name used in
one of its files defined in one of its files? Only what the base does not say already is reported.
It only points: what it says may be wrong (a macro can define a name), so fast.py asks ctil before anybody is told.
  names.py --repo DIR --work DIR BASE HEAD      (repo: a tree it may check commits out in)
"""
import argparse, collections, hashlib, importlib.util, json, os, pathlib, pickle, re, subprocess, sys, time
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
sys.dont_write_bytecode = True
VERSION = '10'
CALLABLE = {'DEFUN', 'DEFMACRO', 'DEFHOST', 'DEFINE-ENTRY', 'DEFGENERIC', 'DEFSEMANTICS'}
CL = set((pathlib.Path(__file__).resolve().parent / 'cl.txt').read_text().split())
BINDS = {'LET', 'LET*', 'SYMBOL-MACROLET', 'DO', 'DO*', 'PROG', 'DOLIST', 'DOTIMES', 'LAMBDA', 'DESTRUCTURING-BIND', 'MULTIPLE-VALUE-BIND', 'WITH-SLOTS'}
LISTS2 = {'DEFUN', 'DEFMACRO', 'DEFHOST', 'DEFINE-ENTRY', 'DEFTYPE', 'DEFGENERIC', 'DEFMETHOD', 'DEFINE-MODIFY-MACRO'}
KINDS = {'DEFUN': 1, 'DEFMACRO': 2, 'DEFVAR': 3, 'DEFPARAMETER': 3, 'DEFCONSTANT': 3}
TOPS = {'PROGN', 'EVAL-WHEN'}
TOK = re.compile(r'''(?P<ws>[\s]+|;[^\n]*)|(?P<block>\#\|)|(?P<str>"(?:[^"\\]|\\.)*")|(?P<chr>\#\\(?:[^\s()"';]+|.))
 |(?P<feat>\#[+-])|(?P<fn>\#')|(?P<open>\#?\()|(?P<close>\))|(?P<q>')|(?P<bq>`)|(?P<un>,@|,)|(?P<atom>(?:\|[^|]*\||\\.|[^\s()"';`,|])+)|(?P<bad>.)''', re.X | re.S)
SPECIAL = re.compile(r'^(\*.+\*|\+.+\+)$')
DEF = re.compile(r'^DEF(?!AULT|ER|LATE|ICIT|LT)')
class Frame:
    __slots__ = ('head', 'n', 'quoted', 'deffer', 'items', 'keep', 'data', 'binders')
    def __init__(s, quoted, keep): s.head = None; s.n = 0; s.data = False; s.binders = False; s.quoted = quoted; s.deffer = False; s.keep = keep; s.items = [] if keep else None

def norm(a): return a.replace('|', '').replace('\\', '').upper()
def summary(text):
    """what a file defines, uses and says of packages"""
    pkg = 'CL-USER'; defs = {}; uses = {}; packs = []; exports = []; err = None; structs = []; plain = set(); notin = set(); kinds = {}
    st = []; pos = 0; quote = False; unq = False; fn = False; skip = None; feat = None; line = 1; L = len(text); lastpos = 0
    def use(a, at):
        if a not in uses: uses[a] = (pkg, text.count('\n', 0, at) + 1)
    while pos < L:
        m = TOK.match(text, pos); k = m.lastgroup; at = pos; pos = m.end()
        if k == 'ws': continue
        if k == 'block':
            d = 1
            for b in re.compile(r'\|\#|\#\|').finditer(text, pos):
                d += 1 if b[0] == '#|' else -1
                if d == 0: pos = b.end(); break
            else: err = 'unterminated comment'; break
            continue
        if k == 'bad': err = f'line {text.count(chr(10),0,at)+1}: {m[0]!r}'; break
        if feat is not None and k == 'atom':
            keep = {'+': norm(m[0]) in (':CTIL', 'CTIL'), '-': norm(m[0]) not in (':CTIL', 'CTIL')}[feat]; feat = None
            if not keep: skip = len(st)
            continue
        if feat is not None and k == 'open':            # (or ..), (and ..): keep what follows
            d = 1
            while d and pos < L:
                x = TOK.match(text, pos); pos = x.end(); d += {'open': 1, 'close': -1}.get(x.lastgroup, 0)
            feat = None; continue
        if k == 'feat': feat = m[0][1]; continue
        if skip is not None:
            if k in ('q', 'bq', 'un', 'fn'): continue
            if k == 'open':
                d = 1
                while d and pos < L:
                    x = TOK.match(text, pos); pos = x.end(); d += {'open': 1, 'close': -1}.get(x.lastgroup, 0)
            skip = None; continue
        if k == 'q': quote = True; continue
        if k == 'bq': unq = True; continue
        if k == 'un': unq = True; continue
        if k == 'fn': fn = True; continue
        top = st[-1] if st else None
        if k == 'open':
            qd = (quote or (top.quoted if top else False)) and not unq or m[0] == '#('
            f = Frame(qd, bool(top and top.keep)); 
            if top:
                if top.keep: top.items.append(f)
                if top.deffer and top.n == 1: f.deffer = 'name'
                h, n = top.head, top.n
                if h in BINDS and n == 1 or h in LISTS2 and n == 2 or h == 'DEFINE-ENTRY' and n == 3: f.binders = True; f.data = True
                elif h in ('FLET', 'LABELS', 'MACROLET') and n == 1: f.data = True; f.binders = 'fn'
                elif top.binders == 'fn': f.data = True; f.head = 'LAMBDA-'         # (name (args) body...)
                elif top.binders is True: f.data = True                              # (var init)
                elif h == 'LAMBDA-' and n == 1: f.data = f.binders = True
                elif h in ('CASE', 'ECASE', 'CCASE', 'TYPECASE', 'ETYPECASE') and n >= 2: f.data = True
                elif h in ('DECLARE', 'DECLAIM', 'QUOTE') or h == 'DEFSTRUCT' and n >= 1 or h == 'DEFPACKAGE': f.quoted = True
                top.n += 1
            st.append(f)
        elif k == 'close':
            if not st: err = f'line {text.count(chr(10),0,at)+1}: unmatched )'; break
            f = st.pop()
            if f.keep and not (st and st[-1].keep):
                (packs if f.head == 'DEFPACKAGE' else exports if f.head in ('EXPORT', 'USE-PACKAGE', 'IMPORT', 'SHADOW') else structs).append((pkg, tree(f)))
        else:
            a = norm(m[0]) if k == 'atom' else m[0]
            if top is None: pass
            else:
                if top.keep: top.items.append(a)
                if k == 'atom' and not re.match(r'^[-+.\d#]', a) or (k == 'atom' and SPECIAL.match(a)):
                    if top.n == 0:
                        if top.deffer == 'name': defs.setdefault(a, pkg)
                        elif SPECIAL.match(a) and not unq and any(x.deffer and x.head not in ('DEFUN', 'DEFMACRO', 'DEFHOST', 'DEFINE-ENTRY') for x in st): defs.setdefault(a, pkg)
                        elif top.data or unq: pass
                        elif top.quoted and a == 'NOTINLINE': top.head = a
                        elif not top.quoted and not quote and not a.startswith(':'):
                            top.head = a
                            if a in ('DEFPACKAGE', 'EXPORT', 'USE-PACKAGE', 'IMPORT', 'SHADOW', 'DEFSTRUCT', 'DEFINE-STATE'): top.keep = True; top.items = [a]
                            if DEF.match(a.rpartition(':')[2]): top.deffer = True
                            use(a, at)
                    elif top.head == 'NOTINLINE': notin.add((a, pkg))
                    elif top.n == 1 and top.deffer is True and not a.startswith(':') and not quote:
                        defs.setdefault(a, pkg)
                        if top.head in CALLABLE: plain.add(a)
                        if top.head in KINDS and not top.quoted and all(x.head in TOPS for x in st[:-1]): kinds[a] = KINDS[top.head]
                    elif top.n == 1 and top.head == 'IN-PACKAGE': pkg = a.lstrip(':#')
                    elif fn and not a.startswith(':'): use(a, at)
                    elif SPECIAL.match(a.rpartition(':')[2]) and a[0] != ':': use(a, at)
                elif top.n == 1 and top.head == 'IN-PACKAGE': pkg = a.strip('"').lstrip(':#').upper()
                if top.head == 'IN-PACKAGE' and top.n == 1 and k == 'atom': pkg = a.lstrip(':#')
                top.n += 1
        quote = unq = fn = False
    if not err and st: err = 'unterminated list'
    return dict(defs=defs, uses=uses, packs=packs, exports=exports, structs=structs, err=err, notin=notin, kinds=kinds, plain=plain)
def tree(f): return [tree(x) if isinstance(x, Frame) else x for x in f.items]
def w(x): return x.strip('"').lstrip(':#').upper() if isinstance(x, str) else ''

def git(repo, *a, **k): return subprocess.run(['git', '-C', repo, *a], capture_output=True, text=True, check=True, **k).stdout
def job(a):
    repo, shas, cache = a; out = {}
    p = subprocess.Popen(['git', '-C', repo, 'cat-file', '--batch'], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    for s in shas:
        p.stdin.write(s.encode() + b'\n'); p.stdin.flush(); n = int(p.stdout.readline().split()[2]); t = p.stdout.read(n); p.stdout.read(1)
        out[s] = summary(t.decode('utf-8', 'replace'))
    p.stdin.close(); return out
def blobs(repo, rev):
    r = {}; cm = hashlib.sha1()
    for l in git(repo, 'ls-tree', '-r', rev, 'src', 'cmake', 'tools', 'tests/tools').splitlines():
        meta, path = l.split('\t', 1); sha = meta.split()[2]
        if path.endswith('.lisp') and path.startswith(('src/', 'tools/ctil/')): r[path] = sha
        if path.endswith(('.cmake', 'CMakeLists.txt')) or path == 'tools/ci/check-machines.py': cm.update(l.encode())
    return r, cm.hexdigest()[:16]
_inc = {}
def includes(repo, sha):
    if sha not in _inc: _inc[sha] = re.findall(r'^\s*(?:include|foreach|xspe_\w*include\w*)\s*\([^)]*\)', git(repo, 'cat-file', 'blob', sha), re.M | re.I)
    return _inc[sha]
WRAP = '#!/bin/sh\nfor a in "$@"; do case $a in -DBIN=*) b=${a#-DBIN=};; esac; done\nexec cmake --trace --trace-format=json-v1 --trace-redirect="$b/trace" "$@"\n'
def resolve_all(repo, rev, key, work, jobs=10):
    f = work / f'cases-{key}.json'
    if f.exists(): return json.loads(f.read_text())
    git(repo, 'checkout', '-q', '-f', '--detach', rev); W = pathlib.Path(repo).resolve()
    tree = {}
    for l in git(repo, 'ls-tree', '-r', rev, 'src', 'cmake', 'tools').splitlines():
        meta, path = l.split('\t', 1); tree[path] = meta.split()[2]
    kf = work / 'kept.pickle'; kept = getattr(resolve_all, 'kept', None)
    if kept is None: kept = resolve_all.kept = pickle.loads(kf.read_bytes()) if kf.exists() else {}
    s = importlib.util.spec_from_file_location('cm', W / 'tools/ci/check-machines.py'); m = importlib.util.module_from_spec(s); s.loader.exec_module(m)
    b = (work / 'rw').resolve(); b.mkdir(exist_ok=True); wr = b / 'cmake.sh'; wr.write_text(WRAP); wr.chmod(0o755); sc = b / 'r.cmake'; sc.write_text(m.RESOLVE_CMAKE)
    sk = hashlib.sha1(m.RESOLVE_CMAKE.encode()).hexdigest(); real = m.resolve; made = [0]
    def res(root, cmake, wd, script, machine, gpu, timeout, modes=False):
        k = (sk, machine, gpu, modes)
        for deps, val in reversed(kept.get(k, [])):
            if all(tree.get(p) == h for p, h in deps.items()): return (None, *val)
        made[0] += 1
        d = b / re.sub(r'\W', '_', f'{machine}-{gpu}-{int(modes)}'); d.mkdir(exist_ok=True)
        old = kept.get(k, [({}, None)])[-1][0]; gone = [p for p in old if p not in tree]
        plain = bool(old) and not gone and all(includes(repo, old[p]) == includes(repo, tree[p]) for p in old if old[p] != tree[p])
        a = real(root, cmake if plain else str(wr), d, script, machine, gpu, timeout, **({'modes': True} if modes else {}))
        val = ([os.path.relpath(x, W) if str(x).startswith(str(W)) else x for x in a[1]], a[2][:300])
        t = pathlib.Path(a[0]) / 'trace'; deps = {p: tree[p] for p in old} if plain else {}
        if not plain and t.exists():
            for p in set(re.findall(r'"file":"([^"]+)"', t.read_text(errors='replace'))):
                q = os.path.relpath(os.path.realpath(p), W)
                if q in tree: deps[q] = tree[q]
            t.unlink()
        if deps: kept.setdefault(k, []).append((deps, val))
        return (None, *val)
    m.resolve = res; cs = list(m.DEFAULT_CASES)
    if hasattr(m, 'every_mode'): cs += list(m.every_mode(W, 'cmake', b, sc, 60, jobs))
    def one(c):
        r = res(W, 'cmake', b, sc, c[0], c[1], 60)
        return [f'{c[0]}:{c[1]}', [x for x in r[1] if not x.startswith('/') and os.path.basename(x) not in c[2]], r[2]]
    with ThreadPoolExecutor(jobs) as p: out = list(p.map(one, cs))
    f.write_text(json.dumps(out)); resolve_all.made = made[0]
    # what each case loaded and read at this commit: with it, fast_lists asks cmake only for the cases that a change can reach
    seen = [dict(case=o[0], card=c[1], machine=c[0], out=sorted(c[2]), files=o[1], deps=(kept.get((sk, c[0], c[1], False)) or [({}, None)])[-1][0]) for c, o in zip(cs, out)]
    (work / 'seen.json').write_text(json.dumps(seen))
    if made[0]: kf.write_bytes(pickle.dumps(kept, 5))
    return out

def reached(repo, base, head, work):
    """the cases, as main knew them (seen.json), that a file of the change reaches; and whether the change touches what lists are made from. What
    main did not know yet, a new machine say, is not looked at: the run before landing has it"""
    ch = set(git(repo, 'diff', '--name-only', '--no-renames', base, head, '--', 'src', 'cmake', 'tools').splitlines())
    lisp = {f for f in ch if f.endswith('.lisp')}; build = {f for f in ch if f.endswith(('.cmake', 'CMakeLists.txt'))}
    return [c for c in json.loads((work / 'seen.json').read_text()) if lisp & set(c['files']) or build & set(c['deps'])], bool(build or 'tools/ci/check-machines.py' in ch)
def lists_of(repo, rev, some, work, jobs):
    """the files of these cases at REV, which is checked out; cmake is asked only when a file that it read has changed since main was"""
    git(repo, 'checkout', '-q', '-f', '--detach', rev); W = pathlib.Path(repo).resolve(); tree = {}
    for l in git(repo, 'ls-tree', '-r', rev, 'src', 'cmake', 'tools').splitlines():
        meta, path = l.split('\t', 1); tree[path] = meta.split()[2]
    s = importlib.util.spec_from_file_location('cm', W / 'tools/ci/check-machines.py'); m = importlib.util.module_from_spec(s); s.loader.exec_module(m)
    b = (work / 'rw').resolve(); b.mkdir(exist_ok=True); sc = b / 'r.cmake'; sc.write_text(m.RESOLVE_CMAKE)
    def one(c):
        if c['deps'] and all(tree.get(p) == h for p, h in c['deps'].items()): return [c['case'], c['files'], '']
        d = b / re.sub(r'\W', '_', c['case']); d.mkdir(exist_ok=True)
        try: a = m.resolve(W, 'cmake', d, sc, c['machine'], c['card'], 60)
        except subprocess.TimeoutExpired: return None
        fs = [os.path.relpath(x, W) if str(x).startswith(str(W)) else x for x in a[1]]
        return [c['case'], [x for x in fs if not x.startswith('/') and os.path.basename(x) not in c['out']], a[2][:300]]
    with ThreadPoolExecutor(jobs) as p: return [x for x in p.map(one, some) if x]
def newer(fb, cb, fh, ch):
    """{finding: cases} of the change that the base does not have, in cases that the base has"""
    new = {}; have = {c[0] for c in cb if not c[2]}
    for k, m in fh.items():
        old = {c[0] for i, c in enumerate(cb) if fb.get(k, 0) >> i & 1}
        cs = [c[0] for i, c in enumerate(ch) if m >> i & 1 and c[0] not in old and c[0] in have]
        if cs: new[k] = cs
    return new
def fast(repo, work, base, head, jobs):
    """what the change leaves undefined where it reaches; (findings, times)"""
    work = pathlib.Path(work).resolve(); T = {}; t = time.time(); B, H = blobs(repo, base), blobs(repo, head)
    sums = pickle.loads((work / f'sums-{VERSION}.pickle').read_bytes()); need = sorted((set(B[0].values()) | set(H[0].values())) - set(sums))
    if need: sums.update(job((repo, need, None)))
    T['read'] = time.time() - t; t = time.time(); some, build = reached(repo, base, head, work); ch = lists_of(repo, head, some, work, jobs)
    # first against the base's files in main's lists, or its own when no list can differ: asks cmake nothing
    cb = [[c['case'], c['files'], ''] for c in some] if build else ch
    fh = findings(H[0], sums, ch); new = newer(findings(B[0], sums, known(cb, B[0])), cb, fh, ch)
    if new and build:                                       # then surely, for the cases that say something
        say = {c for cs in new.values() for c in cs}; cb = lists_of(repo, base, [c for c in some if c['case'] in say], work, jobs)
        new = newer(findings(B[0], sums, cb), cb, fh, ch)
    git(repo, 'checkout', '-q', '-f', '--detach', head); T['compare'] = time.time() - t
    return new, T, len(need), len(some)
def known(cases, files): return [[n, [f for f in fs if f in files or not f.endswith('.lisp')], why] for n, fs, why in cases]

def findings(files, sums, cases):
    """{(kind, name, file): mask of cases}"""
    mask = collections.Counter()
    out = {}
    for i, (_, fs, why) in enumerate(cases):
        if why: out['resolve', why.splitlines()[0] if why else '', ''] = out.get(('resolve', why.splitlines()[0], ''), 0) | 1 << i
        for f in fs: mask[f] |= 1 << i
    S = {f: sums[s] for f, s in files.items()}
    P = collections.defaultdict(lambda: dict(use=[], imp={}, exp=set(), files=set())); nick = {}
    def P_(n): return P[nick.get(n, n)]
    for f, s in S.items():
        for _, t in s['packs']:
            n = w(t[1]) if len(t) > 1 else ''; p = P[n]; p['files'].add(f)
            for o in t[2:]:
                if not isinstance(o, list) or not o: continue
                if o[0] == ':USE': p['use'] += [w(x) for x in o[1:]]
                elif o[0] == ':EXPORT': p['exp'] |= {w(x) for x in o[1:]}
                elif o[0] == ':NICKNAMES': nick.update({w(x): n for x in o[1:]})
                elif o[0] in (':IMPORT-FROM', ':SHADOWING-IMPORT-FROM') and len(o) > 1:
                    for x in o[2:]: p['imp'][w(x)] = w(o[1])
                elif o[0] == ':SHADOW':
                    for x in o[1:]: p['imp'][w(x)] = n
        for pk, t in s['exports']:
            flat = []
            def fl(x):
                for y in x: fl(y) if isinstance(y, list) else flat.append(w(y))
            fl(t[1:]); 
            if t[0] == 'EXPORT': P[pk]['exp'] |= set(flat)
            elif t[0] == 'USE-PACKAGE': P[pk]['use'] += flat
    memo = {}
    def home(pk, n, d=0):
        pk = nick.get(pk, pk); k = (pk, n)
        if k in memo: return memo[k]
        memo[k] = k; p = P.get(pk); r = k
        if p and d < 12:
            q = p['imp'].get(n)
            if q is not None: r = k if nick.get(q, q) == pk else home(q, n, d + 1)
            else:
                for u in p['use']:
                    v = P.get(nick.get(u, u))
                    if v and n in v['exp']: r = home(u, n, d + 1); break
        memo[k] = r; return r
    def sym(a, pk):
        a = a.replace('::', ':'); q, _, n = a.rpartition(':'); return home(q or pk, n)
    D = collections.Counter(); seen = collections.defaultdict(list); hooks = {sym(a, pk) for s in S.values() for a, pk in s['notin']}
    for f, s in S.items():
        for a, pk in s['defs'].items(): 
            if '-' not in a and a not in s['plain'] and not SPECIAL.match(a): continue    # a field or a kind, not a function
            D[sym(a, pk)] |= mask[f]
            if a in s['kinds']: seen[sym(a, pk), s['kinds'][a]].append(f)
        for pk, t in s['structs']:
            if len(t) < 2: continue
            h = t[1]; n = h[0] if isinstance(h, list) and h else h
            if not isinstance(n, str): continue
            pre = n + '-'
            if isinstance(h, list):
                for o in h[1:]:
                    if isinstance(o, list) and o and o[0] == ':CONC-NAME': pre = o[1] if len(o) > 1 and isinstance(o[1], str) and o[1] != 'NIL' else ''
            for x in [f'MAKE-{n}', f'{n}-P', f'COPY-{n}'] + [pre + (y[0] if isinstance(y, list) and y and isinstance(y[0], str) else y) for y in t[2:] if isinstance(y, str) or (y and isinstance(y[0], str))]:
                D[sym(x, pk)] |= mask[f]
    names_anywhere = {n for _, n in D}
    for f, s in S.items():
        mf = mask[f]
        if s['err'] and mf: out['read', s['err'], f] = mf
        if not mf: continue
        pks = {}
        for a, (pk, ln) in s['uses'].items():
            k = sym(a, pk); d = D.get(k)
            if k[1] in CL: continue
            q = a.replace('::', ':').rpartition(':')[0]
            for x in {q, pk} - {''}: pks[nick.get(x, x)] = ln
            if d is None:
                if SPECIAL.match(k[1]) and k[1] in names_anywhere: out['nowhere', '::'.join(k), f] = mf
                continue
            miss = mf & ~d
            if miss: out['undefined', '::'.join(k), f] = miss
        for x in pks:
            p = P.get(x)
            if p and p['files']:
                d = 0
                for g in p['files']: d |= mask[g]
                if mf & ~d: out['package', x, f] = mf & ~d
    for (k, kind), fs in seen.items():
        if len(fs) > 1 and k not in hooks:
            fs = sorted(fs)
            for i, f in enumerate(fs):
                for g in fs[i + 1:]:
                    if mask[f] & mask[g]: out['twice', '::'.join(k), f'{f} {g}'] = mask[f] & mask[g]
    return out

def run(repo, work, base, head):
    work = pathlib.Path(work).resolve(); work.mkdir(exist_ok=True, parents=True); T = {}; t = time.time()
    B, H = blobs(repo, base), blobs(repo, head)
    cf = work / f'sums-{VERSION}.pickle'; sums = pickle.loads(cf.read_bytes()) if cf.exists() else {}
    need = sorted((set(B[0].values()) | set(H[0].values())) - set(sums)); T['load'] = time.time() - t; t = time.time()
    if need:
        with ProcessPoolExecutor(os.cpu_count()) as p:
            for r in p.map(job, [(repo, need[i::24], None) for i in range(24)]): sums.update(r)
        cf.write_bytes(pickle.dumps(sums, 5))
    T['read'] = time.time() - t; t = time.time()
    cb, ch = resolve_all(repo, base, B[1], work), resolve_all(repo, head, H[1], work); T['lists'] = time.time() - t; t = time.time()
    fb, fh = findings(B[0], sums, cb), findings(H[0], sums, ch); T['compare'] = time.time() - t
    new = {}
    for k, m in fh.items():
        old = {cb[i][0] for i in range(len(cb)) if fb.get(k, 0) >> i & 1}
        cs = [c[0] for i, c in enumerate(ch) if m >> i & 1 and c[0] not in old]
        if cs: new[k] = cs
    return new, T, len(need), len(fb)
if __name__ == '__main__':
    a = argparse.ArgumentParser(); a.add_argument('--repo', required=True); a.add_argument('--work', required=True); a.add_argument('base'); a.add_argument('head'); a = a.parse_args()
    new, T, n, old = run(a.repo, a.work, a.base, a.head)
    print({k: round(v, 1) for k, v in T.items()}, 'files read', n, 'known already', old, 'new', len(new))
    for (k, x, f), cs in sorted(new.items())[:40]: print(f'{k:9} {x:50.50} {f[-80:]}  [{len(cs)}] {" ".join(cs[:4])}')
