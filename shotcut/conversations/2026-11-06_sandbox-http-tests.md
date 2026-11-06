# Sandbox HTTP test adaptation

User request: inspect ten blocked test modules, use a dedicated loopback port range and project-local temporary directories, run tests, preserve proxy and guard restrictions, do not alter FlClash or VPS.

Findings: ten modules contained eleven port-zero server constructors. A worker fixture created a temporary container above the project. Existing tests had real HTTP behavior and must retain assertions.

Actions: shared server factory on 18780–18789, project-local temporary directory helper, existing assertions retained, generated-worker synthetic project retained, four allocator boundary tests and a reusable runner. Only the ten enumerated loopback outbound permissions were added to the Claude outer profile.

Result: 104 tests run, 103 passed and one Windows junction test skipped; 29 additional aesthetic tests passed. Outside-range, alternate-proxy and public direct connections remain denied; guarded exit matched. See ../../handoff/SANDBOX_HTTP_TESTS.md for evidence and exact scope. Browser chart observation remained at queue preparation, with no claim that Chrome sandbox issues were resolved. Existing Claude sessions need restart. No data, trading-rule or production-server change and no GitHub sync.

This is the scoped task record, not a verbatim archive of unrelated prior conversation. No user images supplied for this task.
