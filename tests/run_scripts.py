"""Run the scratch-repo script tests (tests/scripts) in parallel, one process per test class.

Discovers the same tests as `python3 -m unittest discover -s tests/scripts`, runs each class in its own
`python3 -m unittest` process (a pool sized to the CPU count, or SPECLANE_TEST_JOBS), buffers each shard's
output, and prints in discovery order, so the output does not depend on which shard finishes first.
Exit 1 if any shard fails or the shards ran a different number of tests than discovery found.
Run: python3 tests/run_scripts.py   (tests/run.sh runs it)
"""
import os
import re
import subprocess
import sys
import time
import unittest
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'scripts')


def leaves(suite):
    for t in suite:
        if isinstance(t, unittest.TestSuite):
            yield from leaves(t)
        else:
            yield t


def shards():
    """[(module.Class, test count)] in discovery order. Import errors surface as a shard that fails."""
    sys.path.insert(0, HERE)
    order, count = [], {}
    for t in leaves(unittest.defaultTestLoader.discover(HERE)):
        cls = type(t)
        # A module that fails to import becomes unittest.loader._FailedTest.<module>: rerun the module so its shard fails too.
        name = t.id().rsplit('.', 1)[1] if cls.__module__ == 'unittest.loader' else f'{cls.__module__}.{cls.__qualname__}'
        if name not in count:
            order.append(name)
            count[name] = 0
        count[name] += 1
    return [(n, count[n]) for n in order]


def run(name):
    t0 = time.time()
    p = subprocess.run([sys.executable, '-m', 'unittest', name], cwd=HERE, capture_output=True, text=True)
    out = p.stdout + p.stderr
    m = re.search(r'^Ran (\d+) tests?', out, re.M)
    return dict(rc=p.returncode, out=out, ran=int(m.group(1)) if m else 0, secs=time.time() - t0)


def main():
    t0 = time.time()
    plan = shards()
    jobs = max(1, int(os.environ.get('SPECLANE_TEST_JOBS') or os.cpu_count() or 4))
    # Bigger classes first so the long ones don't start last; results are still printed in discovery order.
    with ThreadPoolExecutor(max_workers=jobs) as pool:
        futs = {n: pool.submit(run, n) for n, _ in sorted(plan, key=lambda x: -x[1])}
        res = {n: f.result() for n, f in futs.items()}
    want = sum(c for _, c in plan)
    ran = sum(r['ran'] for r in res.values())
    failed = [n for n, _ in plan if res[n]['rc'] != 0]
    for n in failed:
        print(f'---- {n} (exit {res[n]["rc"]})\n{res[n]["out"].rstrip()}\n')
    if os.environ.get('SPECLANE_TEST_TIMES'):
        for n, _ in sorted(plan, key=lambda x: -res[x[0]]['secs']):
            print(f'{res[n]["secs"]:7.1f}s  {n}')
    bad = []
    for n in failed:
        bad += re.findall(r'^(?:FAIL|ERROR): (.+)$', res[n]['out'], re.M) or [f'{n} (shard exited {res[n]["rc"]})']
    print(f'{len(plan)} classes in {jobs} processes')
    print(f'Ran {ran} tests in {time.time() - t0:.3f}s (discovered {want})')
    if ran != want and not bad:
        bad.append(f'ran {ran} tests but discovered {want}')
    if bad:
        print('FAILED: ' + '; '.join(bad))
        return 1
    print('OK')
    return 0


if __name__ == '__main__':
    sys.exit(main())
