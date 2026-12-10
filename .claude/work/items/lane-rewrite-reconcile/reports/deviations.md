
## 2026-12-09 · lane B

| Spec | What | Why | Paths |
|------|------|-----|-------|
| SPEC-002 | The scratch-repo Repo class in tests/scripts/test_scripts.py now sets `git config rebase.updateRefs false` in each test repo. | The user's global ~/.gitconfig sets rebase.updateRefs=true. With that setting, the rebase in SPEC-001's test_rewritten_copy_recorded_earlier_still_matches also moved the `backup` branch, so the old sha became unreachable in the first reconcile and the test failed whatever the fix did. SPEC-001's test file could not be edited, so the scratch repos were isolated from global config instead. The file is in ## Files, but the change is outside the spec's stated scope. | tests/scripts/test_scripts.py |
