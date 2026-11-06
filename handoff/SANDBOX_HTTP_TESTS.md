# Sandbox HTTP test handoff

Date: 2026-11-06 (America/Los_Angeles).

## Result

Ten existing HTTP test modules now use tests/sandbox_http.py. Eleven random-port constructors were replaced. Factory binds and retains a real server on 127.0.0.1:18780 through 18789. Only EADDRINUSE retries. Exhaustion fails clearly; there is no port-zero fallback. Project temporary directories remain under runtime/tests. The copied-server worker fixture preserves its synthetic project and now asserts server.PROJECT explicitly.

Original assertions were preserved: independent AST comparison found 518 existing assert/skip/fail calls unchanged. Backup of all ten original files, including an already-untracked test_post_entry_evolution.py, is runtime/tests/sandbox-http-backup/. Existing unrelated worktree changes were preserved.

## Run

Restart an existing Claude Code session through its dedicated launcher before expecting the new port permissions. From S_Research:

```sh
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -B research-ui/scripts/run_sandbox_http_tests.py
```

The runner selects ten target modules plus four helper tests. It sets loopback NO_PROXY and project-local temp directories only for its process. It does not disable or install a sandbox. Parent acceptance used the actual CodexClaude/runtime/claude-code/network.sb via /usr/bin/sandbox-exec around this command.

## Verified

- Target group: 104 tests in 10.887 seconds, 103 passed, one Windows junction test skipped as expected on macOS. Log: ../runtime/logs/sandbox-http-tests-20261106.log.
- Required aesthetic feature/loop regression: 29 tests passed in 2.130 seconds. Log: ../runtime/logs/sandbox-aesthetic-regression-20261106.log.
- Real range-edge connections to 18780 and 18789 succeeded. Adjacent 18779/18790, proxies 7890/17894, controller19094 and public direct sockets returned EPERM.
- Guarded public exit query matched the approved address. Guard source, guard profile and dedicated proxy configuration matched pre-change content. No FlClash/VPS configuration or production server change was performed.
- Read-only IAB opened aesthetic.html. It displayed the preparing-queue state during observation; chart rendering was not confirmed. This was not a test of the separately blocked Chrome launcher and does not resolve its nested-sandbox limitation.

## Scope and limits

These tests use real loopback HTTP and temporary data. This does not prove arbitrary future tests can run: tests needing more than ten concurrent listeners must serialize or deliberately revise the range. The permission permits access to any process listening on these exact ports; it is not process identity enforcement. Keep this range dedicated to tests. The full project test suite, Windows-specific behavior, and existing Claude session activation were not tested.

No GitHub publication in this task. Planning/review used Astra xhigh, implementation Terra high; parent performed fresh-process sandbox execution and network acceptance.
