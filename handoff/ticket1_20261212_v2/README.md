# Ticket 1 local A/B verification, 2026-12-12

Baseline commit is 88d86faf. Scope is the three plugin modules and one independent test module. Core module is 123 lines. Local raw command output and full per-seed funnel JSON are stored beside this report.

## Results

The revised metric produces ten exported candidates for each requested seed. Visual approval remains pending. This is a shape retrieval result, with no strategy evaluation.

The legacy metric A passed zero candidates at the first gate for all three seeds. Revised B uses six segment P90 values followed by a weighted mean and sqrt(hinge/20) amplitude scaling. The fixed numeric cap is 0.38, with 0.05 grace. These metric changes alter the meaning of the score and are authorized by the cloud rework instruction. They require visual validation. The A comparison evaluates the original first three role pairs with the original amplitude and scoring formula. B includes all five role pairs.

Date strings in funnel JSON use Shanghai wall-clock encoded epochs from the owning cache. The +00:00 serialization suffix is the encoding convention. Coverage is Shanghai 2023-01-03 09:00 through 2024-12-31 15:00. All scan entries are domestic, with include_mt4=False.

New tests cover named seeds, negative anchors, strict aggregation, candidate-pair self recall, vector/scalar equivalence, future-data invariance, five pair sampling and CLI feedback. Result is 8 passed. Existing regression result is 57 passed, 0 failed, 1 skipped (58 total).

Default block E remains in free role inference. Directed candidate-pair evaluation skips its unused chain calculation for performance. Legacy memory entries are excluded from the revised residual schema through metric_version=segments_v2.

Named sample individual research uses the same frozen times documented in the previous rework handoff. S-0834 10:00 is an explicit independent companion bar, separate from its own 22:00 annotation fallback. Positive seed S-0837 has Fb3 below the 50% candidate gate, and S-0843 unannotated selects a different family/scale. Their structure classifications follow the requested cloud acceptance, while these differences remain visible in the baseline log.

## Outputs

- S-0833: 1953 confirmed waves, top range [0.13694049769597905, 0.15851098857296383]. PNG is runs/hinged_tube_S-0833_overlay.png. Queue is strategy-research-v2/MR-模型复盘/research_queues/hinged_tube_S-0833_alignment_queue.json.
- S-0839: 122 confirmed waves, top range [0.1743405007450306, 0.25492996519731026]. PNG is runs/hinged_tube_S-0839_overlay.png. Queue is strategy-research-v2/MR-模型复盘/research_queues/hinged_tube_S-0839_alignment_queue.json.
- S-0374: 814 confirmed waves, top range [0.0747444766805178, 0.1462784935556648]. PNG is runs/hinged_tube_S-0374_overlay.png. Queue is strategy-research-v2/MR-模型复盘/research_queues/hinged_tube_S-0374_alignment_queue.json.

Three PNGs and Workbench queues contain causal candidates through t* only. The source dataset resolver may open a complete frozen dataset to build causal arrays.

PNG text uses Arial Unicode fallback because Microsoft YaHei was unavailable in the checked font locations.
