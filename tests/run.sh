#!/usr/bin/env bash
# Offline test suite: static checks, stub workflow harness, scratch-repo script tests, examples vs schema.
# Each section runs once; its output and exit code are captured together and its tail is printed.
set -u
cd "$(dirname "$0")/.."
rc=0

# section N CMD...: run CMD once, print the last N lines, and on failure the failing test names.
section() {
  local n=$1 out code
  shift
  out=$("$@" 2>&1)
  code=$?
  printf '%s\n' "$out" | tail -"$n"
  if [ $code != 0 ]; then
    rc=1
    printf '%s\n' "$out" | grep -E '^(FAIL|ERROR):? ' | sort -u
    [ $code != 1 ] && echo "(exit $code)"
  fi
}

echo "== static";            section 3 python3 -m unittest tests/static_test.py
echo "== workflow harness";  for f in tests/workflow/*.test.mjs; do section 1 node "$f"; done
echo "== embedded scripts";  section 3 python3 tests/run_scripts.py   # one process per test class, in parallel
echo "== examples";          section 1000 python3 tests/check_examples.py
[ $rc = 0 ] && echo "ALL PASS" || echo "FAILURES"
exit $rc
