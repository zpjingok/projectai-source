# Default research prompt maintenance and release rules

These rules apply to all maintenance and release workflows for the project's default research prompts. Paths beginning with `research-ui/` are relative to the project or repository root that contains the `research-ui/` directory.

## Single source and generated copies

- The only maintained body for the workbench's default research prompt is `research-ui/prompts/research_review.md`. Integrate new or changed general research requirements into this file. Do not create a parallel addendum or restore a concatenated main-prompt-plus-supplement design. State applicability for different research purposes in the same body.
- Each study's `系统记录/持续研究提示词.md` is a generated use copy, not an independent source. Do not add general requirements by editing that copy. Study samples, user feedback, research notes, and candidate rules are research material, not another default prompt.
- AGENTS.md files, requirements, and handoff documents record constraints, source paths, status, and evidence. They do not copy the default prompt body. Historical archives are for traceability and do not feed current prompt generation. Compatibility placeholders must not contain research requirements.
- After changing a prompt or its generation path, compare the applicable current study copy with the single source. When changing generation, preserve and run `research-ui/tests/test_evolution_review_prompt.py`. It must cover generation when the old supplement is absent, ignoring conflicting content in the old supplement, propagation of source edits, and preservation of samples, feedback, candidates, and researcher notes.
- Do not add another default-prompt maintenance entry point unless the user explicitly approves that change. Read old descriptions of multiple prompts or concatenated content in their historical context; do not restore the retired structure.

## Release publication

- The release-root `AGENTS.md` is generated from this file by `research-ui/scripts/sync_release.ps1`. Do not maintain a separate release copy. The sync manifest lists the source as `research-ui/AGENTS.md` and the destination as `AGENTS.md`; do not also publish it as `research-ui/AGENTS.md`, which would create a second entry point.
- Include `research-ui/scripts/sync_release.ps1` in the release file list so a complete source workspace can reproduce the release. The source `research-ui/AGENTS.md` must exist and pass preflight before any destination is changed. A portable checkout may contain only the generated root `AGENTS.md`; it cannot run reverse sync or regenerate that file without the full source workspace.
- A scoped sync accepts only exact destination paths from the allowlist. Keep the manifest complete even when only selected paths are copied. A prompt-only selection is valid only when both `research-ui/prompts/research_review.md` and `research-ui/store.py` are selected, so an old supplement is retired only alongside its consuming implementation.
- Retire only the exact release destination `research-ui/prompts/continuous_research.md`, and only when both the main prompt and `research-ui/store.py` are included in the current sync. Validate the destination and each ancestor against reparse points, and verify the resolved target remains inside the validated release root before deleting that one file. Never remove the source compatibility file or use recursive deletion.
- Keep study material and private data out of the portable release. After pulling a release update, save work and restart the research workbench to load the new code.
