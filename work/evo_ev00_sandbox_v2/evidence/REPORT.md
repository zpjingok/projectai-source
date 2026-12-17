# EV00 / 01a_rev2 Pure Synthetic Interface Verification Report (`LC5-EVO-D1.2-EV00-01A-REV2`)

## 1. Summary Verdict & Self-Report Ceiling

- **Domain**: `S` (pure in-memory synthetic OHLC; filesystem calls = `0`)
- **Engineering Self-Report**: `INTERFACE_PASS_PENDING_REVIEW` (`all_pass = True`)
- **Scientific Status**: `CALIBRATION_NOT_RUN / MARKET_NOT_TESTED`
- **Next Execution Authority**: `NEXT_NONE`
- **Source & Boundary IDs**: `51 / 51` (`44/44` source + `7/7` boundary)
- **Total Sub-Assertions**: `265 / 265`
- **Three-View / Seven-Table Checks**: `16 / 16` (`7` tables)
- **Smoke Wiring Traces**: `40 / 40` unique IDs (`40` unique seeds; `26 / 40` traces flipped selected column across penalty grid `0.0 -> 0.05`)
- **Wiring Mutations**: `10 / 10`
- **Manual Wilson Boundary Checks**: `12 / 12` (manual boundary counts only; not statistical calibration runs)
- **AST Static Audit**: `8` Python files, non-stdlib imports = `0`, `truth<->iface` cross-import = `False`, inline `raise` in `cases.py` = `0`, cases calling `iface.*` = `51 / 51`

## 2. Per-ID Verification Matrix (`51` IDs)

| ID | Kind | Sub-Checks (`ok/total`) | Rejections Verified | Status |
| :--- | :--- | :---: | :--- | :---: |
| `T01` | `source` | `17/17` | `B0_MISMATCH, WARMUP_INSUFFICIENT` | `PASS` |
| `T02` | `source` | `7/7` | `ORDER_NOT_RECOVERABLE_FROM_PARENT, FAKE_ORDER_BY_REVERSAL` | `PASS` |
| `T03` | `source` | `4/4` | `DURATION_NOT_KNOWN_AT_T` | `PASS` |
| `T04` | `source` | `10/10` | `ATR_NONPOSITIVE` | `PASS` |
| `T05` | `source` | `5/5` | `NO_DECISION_POINT, LOCKED_DOMAIN_PATTERN, FORBIDDEN_WORLD_INPUT` | `PASS` |
| `T06` | `source` | `3/3` | `OOF_SAME_WAVE_LEAK, FUTURE_ANCHOR` | `PASS` |
| `T07` | `source` | `3/3` | `SELECTED_POOL_ILLEGAL` | `PASS` |
| `T08` | `source` | `5/5` | `DENOMINATOR_DROP, H32_RESTART` | `PASS` |
| `T09` | `source` | `3/3` | `EV21_INELIGIBLE_KEEP_ORIGINAL, DOUBLE_COUNT_AFTER_EXIT` | `PASS` |
| `T10` | `source` | `6/6` | `OVER_BUDGET` | `PASS` |
| `T11` | `source` | `3/3` | `SAME_SYMBOL_HOLD, WAVE_KEY_SPOOF_INVALID` | `PASS` |
| `T12` | `source` | `6/6` | `NONFINITE_INPUT` | `PASS` |
| `T13` | `source` | `4/4` | `SINGLE_LOT_LIMITED, NO_REENTRY_COUNT_MISSED` | `PASS` |
| `T14` | `source` | `4/4` | `PRESPEND_UNFILLED_EXIT` | `PASS` |
| `T15` | `source` | `3/3` | `ABANDONED_ARM_CANNOT_PROXY` | `PASS` |
| `T16` | `source` | `5/5` | `DOUBLE_COUNT_UNREALIZED` | `PASS` |
| `GT01` | `source` | `5/5` | `ANCHOR_CHANGED` | `PASS` |
| `GT02` | `source` | `5/5` | `ORDER_NOT_RECOVERABLE_FROM_PARENT` | `PASS` |
| `GT03` | `source` | `3/3` | `UNCLOSED_PARENT, PARENT_INCOMPLETE` | `PASS` |
| `GT04` | `source` | `9/9` | `EXTREME_SHRINK` | `PASS` |
| `GT05` | `source` | `3/3` | `ALERT_BUDGET_EXCEEDED` | `PASS` |
| `GT06` | `source` | `3/3` | `DUPLICATE_WAVE_VOTE` | `PASS` |
| `GT07` | `source` | `8/8` | `BACKFILL_ALERT_FORBIDDEN, ATR_NONPOSITIVE` | `PASS` |
| `GT08` | `source` | `2/2` | `-` | `PASS` |
| `GT09` | `source` | `3/3` | `-` | `PASS` |
| `GT10` | `source` | `3/3` | `TOP5_RETENTION_FAIL` | `PASS` |
| `GT11` | `source` | `2/2` | `OVER_BUDGET` | `PASS` |
| `GT12` | `source` | `4/4` | `UNREALISTIC_STOP_FILL` | `PASS` |
| `GT13` | `source` | `2/2` | `SINGLE_LOT_LIMITED` | `PASS` |
| `GT14` | `source` | `2/2` | `OVER_BUDGET` | `PASS` |
| `GT15` | `source` | `3/3` | `-` | `PASS` |
| `GT16` | `source` | `6/6` | `LOCKED_DOMAIN_PATTERN, LOCKED_DOMAIN_PATTERN, LOCKED_DOMAIN_PATTERN, LOCKED_DOMAIN_SYMBOL, LOCKED_DOMAIN_NOT_SYNTHETIC` | `PASS` |
| `G-NEW-01` | `source` | `6/6` | `CLOCK_FEATURE_FORBIDDEN, NONZERO_GENERATOR_DRIFT` | `PASS` |
| `G-NEW-02` | `source` | `6/6` | `SINGLE_LOT_LIMITED` | `PASS` |
| `G-NEW-03` | `source` | `7/7` | `EMPTY_MONITOR_SEQ` | `PASS` |
| `G-NEW-04` | `source` | `4/4` | `CROSS_FOLD_OVERLAP_PURGE, INVALID_P_VALUE` | `PASS` |
| `G-NEW-05` | `source` | `5/5` | `CROSS_CONTRACT_SPLICE, ROLL_GAP_AS_PNL` | `PASS` |
| `X01` | `source` | `6/6` | `UNCLOSED_PARENT, PARENT_INCOMPLETE` | `PASS` |
| `X02` | `source` | `6/6` | `LOCKED_DOMAIN_PATTERN` | `PASS` |
| `X03` | `source` | `19/19` | `-` | `PASS` |
| `X04` | `source` | `3/3` | `CANNOT_CLAIM_AVOIDED, DELAYED_ENTRY_NEW_TRAJECTORY` | `PASS` |
| `X05` | `source` | `7/7` | `OVER_BUDGET, OVER_BUDGET, PRESPEND_UNFILLED_EXIT` | `PASS` |
| `X06` | `source` | `5/5` | `LOCKED_DOMAIN_PATTERN, LOCKED_DOMAIN_PATTERN, LOCKED_DOMAIN_SYMBOL, STALE_FORECAST_VERSION, LOCKED_DOMAIN_SYMBOL` | `PASS` |
| `SEG01` | `source` | `5/5` | `B0_NOT_IMPLIED_BY_TRIPLE` | `PASS` |
| `B01` | `boundary` | `3/3` | `-` | `PASS` |
| `B02` | `boundary` | `4/4` | `SLOT_DELETED` | `PASS` |
| `B03` | `boundary` | `4/4` | `NOT_PUBLISHED` | `PASS` |
| `B04` | `boundary` | `3/3` | `NOT_IN_FILL_INTERSECTION` | `PASS` |
| `B05` | `boundary` | `13/13` | `NONPHYSICAL_ZERO, MISSING_WINDOW_INPUT, MISSING_WINDOW_INPUT, MISSING_WINDOW_INPUT, NONFINITE_INPUT, FAKE_ZERO_ON_MISSING` | `PASS` |
| `B06` | `boundary` | `5/5` | `ZERO_OCCUPANCY` | `PASS` |
| `B07` | `boundary` | `3/3` | `ZERO_DENOMINATOR` | `PASS` |

## 3. Three-View & Seven-Table Invariants

| Check | Detail | Status |
| :--- | :--- | :---: |
| `validate_7_tables_schema` | `7/7 tables valid` | `PASS` |
| `trunc_vs_full_world_unchanged` | `a82f366846d2` | `PASS` |
| `replace_t_plus_1_world_unchanged` | `a82f366846d2` | `PASS` |
| `fills_and_account_world_unchanged` | `a82f366846d2` | `PASS` |
| `truth_changes_when_future_changes` | `censored->mature` | `PASS` |
| `action_changes_with_fills` | `0 vs 1 fill` | `PASS` |
| `clock_same_second_monotonic_seq` | `seq 1..6` | `PASS` |
| `clock_reverse_rejected` | `CLOCK_ORDER` | `PASS` |
| `clock_same_second_tie_rejected` | `SAME_SECOND_UNORDERED` | `PASS` |
| `additive_mirror_symmetry_le_1e12` | `max_err=0.000e+00` | `PASS` |
| `exit_flag_disguised_in_world_rejected` | `FORBIDDEN_WORLD_INPUT` | `PASS` |
| `schema_mut_dup_key` | `DUP_KEY` | `PASS` |
| `schema_mut_future_in_trace` | `FUTURE_FIELD_IN_INPUT` | `PASS` |
| `schema_mut_multi_writer` | `MULTI_WRITER` | `PASS` |
| `schema_mut_missing_common` | `MISSING_COMMON` | `PASS` |
| `schema_mut_fk_missing` | `FK_MISSING` | `PASS` |

## 4. Smoke Wiring Sample & Penalty Reselection Summary (`40` IDs)

| ID | Route Taken | Seed (`uint64`) | `label_hash` | `null_hash` | `pen=0.0` (`real/null`) | `pen=0.05` (`real/null`) | Flipped |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `N0-01` | `v3A` | `18150172959288866881` | `dcbe8e2f840d` | `0f6472d5c0a0` | `b/b` | `b/b` | `False` |
| `N0-02` | `v3A` | `4664707673608052100` | `8963916e2878` | `94b801c913e3` | `qx_nl/x` | `b/q` | `True` |
| `N0-03` | `v3A` | `5070689799512851546` | `4a14afc20df3` | `4352d08c348d` | `b/x` | `b/x` | `False` |
| `N0-04` | `v3A` | `3986820517706209687` | `447e1a9f5d59` | `668f0d1fbb1a` | `q/x` | `b/b` | `True` |
| `N0-05` | `v3A` | `9083047862716188527` | `286231d84e8e` | `b637a7074f9e` | `b/qx_nl` | `b/q` | `True` |
| `N1-01` | `v3A` | `2980397698473476778` | `bb93b4866803` | `6d16fc4fb28e` | `x/b` | `b/b` | `True` |
| `N1-02` | `v3A` | `14696450259582108032` | `c6e78f699870` | `24836e4e3fee` | `q/x` | `q/b` | `True` |
| `N1-03` | `v3A` | `7132510960200952377` | `11674426bfd0` | `e7451d8dde3e` | `qx_nl/b` | `b/b` | `True` |
| `N1-04` | `v3A` | `9676969756702128484` | `7fe6fa046fe3` | `342fd5a20b9e` | `q/b` | `q/b` | `False` |
| `N1-05` | `v3A` | `1083457048023716854` | `9b63af015b3e` | `d9d98991f3b2` | `x/q` | `x/b` | `True` |
| `N2-01` | `v3B` | `8432309408265000476` | `ec4748b20e32` | `9d3de75b4b2c` | `b/q` | `b/q` | `False` |
| `N2-02` | `v3B` | `2788336440519676008` | `6612579d5f1b` | `cf3e8e885533` | `b/b` | `b/b` | `False` |
| `N2-03` | `v3B` | `10903166625570448091` | `4d37d8c89e7f` | `8a471ae82297` | `qx_nl/b` | `b/b` | `True` |
| `N2-04` | `v3B` | `5447551867936846500` | `420b864b6685` | `07338905e3a7` | `b/b` | `b/b` | `False` |
| `N2-05` | `v3B` | `15173733090392962313` | `ab3722dbac64` | `e028ac9e4562` | `q/b` | `b/b` | `True` |
| `N2STEP-01` | `v3B` | `16541072804590287930` | `bc4b638c27b9` | `da236feb7456` | `x/x` | `q/x` | `True` |
| `N2STEP-02` | `v3B` | `1203924187897346735` | `7ba6250c0e7a` | `18a8e2152905` | `qx_nl/q` | `b/b` | `True` |
| `N2STEP-03` | `v3B` | `3454285328312151635` | `bbc6ed06790b` | `fdda7d0a7eb5` | `qx_nl/q` | `b/b` | `True` |
| `N2STEP-04` | `v3B` | `12660809362854879493` | `8cbcaa34b132` | `fa95ac9cf04e` | `q/qx_nl` | `b/x` | `True` |
| `N2STEP-05` | `v3B` | `6755974123217140429` | `561c4150810c` | `760c84beb6e9` | `b/b` | `b/b` | `False` |
| `N3-01` | `v3B (exchange weight <0.8 -> reject A)` | `1922855263214352053` | `9871957c657e` | `c6f6ca577b85` | `x/b` | `x/b` | `False` |
| `N3-02` | `v3B (exchange weight <0.8 -> reject A)` | `15227228647345728184` | `32df048a5aa4` | `65db9fbaf186` | `q/q` | `b/q` | `True` |
| `N3-03` | `v3B (exchange weight <0.8 -> reject A)` | `4367093488084626772` | `dd34a0718370` | `b59cf5e83418` | `b/x` | `b/x` | `False` |
| `N3-04` | `v3B (exchange weight <0.8 -> reject A)` | `7682679240652425993` | `3237c0341a3f` | `e758dfafc31e` | `q/x` | `q/x` | `False` |
| `N3-05` | `v3B (exchange weight <0.8 -> reject A)` | `6615992970540182143` | `4e4f9513a813` | `8348f7b6882a` | `x/qx_nl` | `b/b` | `True` |
| `N4-01` | `v3B` | `18273128554692062320` | `5d787c0eb820` | `fcd7e49bf306` | `x/q` | `b/q` | `True` |
| `N4-02` | `v3B` | `10906937078463890240` | `f5f5d2fbc4cb` | `f5b718098af0` | `q/q` | `b/q` | `True` |
| `N4-03` | `v3B` | `16312597083188155663` | `6163a7420764` | `57d8f9b0247c` | `qx_nl/x` | `b/b` | `True` |
| `N4-04` | `v3B` | `10493628862073395123` | `39abf86112dc` | `03e0d17544a1` | `q/x` | `b/b` | `True` |
| `N4-05` | `v3B` | `3605526173106449887` | `e6cb5e612822` | `f72bcc37767a` | `b/b` | `b/b` | `False` |
| `P1-01` | `P1_readout` | `9165486668834843552` | `068d912c6f70` | `068d912c6f70` | `qx_nl/qx_nl` | `b/b` | `True` |
| `P1-02` | `P1_readout` | `17009449559788727419` | `c0ac8e4b5a80` | `c0ac8e4b5a80` | `qx_nl/qx_nl` | `b/b` | `True` |
| `P1-03` | `P1_readout` | `984903089442303435` | `e930555ad547` | `e930555ad547` | `b/b` | `b/b` | `False` |
| `P1-04` | `P1_readout` | `3985742877007576571` | `508b7d6adea5` | `508b7d6adea5` | `x/x` | `x/x` | `False` |
| `P1-05` | `P1_readout` | `11278684593853089488` | `546e13caad5e` | `546e13caad5e` | `qx_nl/qx_nl` | `q/q` | `True` |
| `P2-01` | `v3B` | `17745618089777256438` | `ce408763c752` | `9cb2e4a0147c` | `qx_nl/b` | `b/b` | `True` |
| `P2-02` | `v3B` | `16916823986126791087` | `2370fe281e2e` | `9af9fe4da2dd` | `b/b` | `b/b` | `False` |
| `P2-03` | `v3B` | `14002620345908392088` | `fcebcb6f286a` | `06e00bb9edde` | `qx_nl/q` | `b/q` | `True` |
| `P2-04` | `v3B` | `15020523468252687489` | `0083a37d88b2` | `d93674dbfc8a` | `x/x` | `b/b` | `True` |
| `P2-05` | `v3B` | `2979684453363461978` | `5f45e8852654` | `e2ef15eae3cf` | `x/qx_nl` | `b/b` | `True` |

## 5. Manual Wilson 95% Boundary Verification (`N = 2000`, `z = 1.95996398454`)

| Check | `k` | `n` | `lo` | `hi` | 50-Digit Decimal Diff | Vote / Reject | Status |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `false_positive_126_2000` | `126` | `2000` | `0.053166899529155` | `0.074508599794660` | `6.939e-18` | `PASS` | `PASS` |
| `false_positive_127_2000` | `127` | `2000` | `0.053626856130583` | `0.075046726145950` | `6.939e-18` | `HOLD` | `PASS` |
| `false_positive_173_2000` | `173` | `2000` | `0.074959445846823` | `0.099625952254773` | `0.000e+00` | `HOLD` | `PASS` |
| `false_positive_174_2000` | `174` | `2000` | `0.075426473216681` | `0.100157007837634` | `1.388e-17` | `FAIL` | `PASS` |
| `power_1564_2000` | `1564` | `2000` | `0.763373408905561` | `0.799545376427812` | `0.000e+00` | `FAIL` | `PASS` |
| `power_1565_2000` | `1565` | `2000` | `0.763887386600052` | `0.800029481686040` | `1.110e-16` | `HOLD` | `PASS` |
| `power_1635_2000` | `1635` | `2000` | `0.799968514352842` | `0.833814160623562` | `0.000e+00` | `HOLD` | `PASS` |
| `power_1636_2000` | `1636` | `2000` | `0.800485528511196` | `0.834295229417927` | `0.000e+00` | `PASS` | `PASS` |
| `mixed_env` | `-` | `-` | `-` | `-` | `-` | `NO_FORMAL_VOTE_MIXED_ENV` | `PASS` |
| `n200` | `-` | `-` | `-` | `-` | `-` | `NO_FORMAL_VOTE_N` | `PASS` |
| `dup_rounds` | `-` | `-` | `-` | `-` | `-` | `NO_FORMAL_VOTE_ROUNDS` | `PASS` |
| `missing_rounds` | `-` | `-` | `-` | `-` | `-` | `NO_FORMAL_VOTE_ROUNDS` | `PASS` |
