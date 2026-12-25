# V43-REV1 independent local review

**PASS for synthetic tooling only.** HOLD_MISSING_TRIAL_ARM_INVENTORY for EV37. NEXT_NONE.

Prior sealed at 2026-12-19T10:21:45.967488+00:00 before inspecting implementation or results. Its 12 groups included an independent exact rational oracle. The ZIP passed inventory, path, duplicate, link and byte equality checks against the local public files. Both contracts matched their external fingerprints.

## Fresh offline replays

Python 3.9.6 on darwin. Two clean project directories. All commands returned zero in each. Both raw streams matched byte for byte on the first run, including unittest timing. Timing equality may vary on another run. The hashes below cover stdout and stderr respectively.

- `python3 -I -B verify.py --public`
  - `8ea08083d964dcbbd62aa54a157f90b63d0a2b4477a126dd6050f34b83123252`
  - `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855`
- `python3 -I -B verify.py --tamper-test`
  - `a7fc6b259036a2152c5890c83e51143fb7362579ea28d6a896ca4ed31bb73685`
  - `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855`
- `python3 -I -B -m unittest discover -s tests -v`
  - `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855`
  - `d5411be99bf9f2300fd7e2c10dab37613605ca5c08d57e85b4a6f7622d03316a`

## Independent controls

The prior oracle averages products over circular shifts using exact rational arithmetic and weights every positive shift by its finite sample survival factor. The figures compare both submitted formulas with that oracle.

|Case|Reference|Largest absolute error|
|---|---:|---:|
|A|0.0004072|5.421010862427522e-20|
|B|0.007353268495669424|8.673617379884035e-19|
|odd|1.96494140625|4.440892098500626e-16|
|iid|5.2|0.0|
|mid2|0.25|0.0|
|mid4|0.21875|0.0|
|mid6|0.19270833333333334|2.7755575615628914e-17|

All errors were below 1e-12. Full independence returned the lag-zero value exactly. Short, nonfinite and invalid probability inputs failed. Underbudget and unstable cases held. Positive constants blocked, while nonpositive constants contributed zero and stayed registered. The fully documented synthetic empty partition returned no p-value.

Static P55 review confirmed the lag cutoff and count-only defects. Public replay passed the S1 null, S2 edge and raw toggle, S3 survivor deletion and S4 guard scenarios. Innovation rounding and the stricter empty and positive-constant outputs are documented changes. The old adapter was never run.

The packaged suite rejected 22 attacks. Independent manifest rejections follow.

- ulp — external root
- delete — external root
- exclude — external root
- duplicate — stream partition
- arm — arm order or duplicate
- missing — external root
- count — expected_arms
- benchmark — external root
- cost — external root
- version — external root
- day — asynchronous
- empty — list evidence

The ulp probe changed one loser value by a single representable step. After clean replays, separate extracted copies received a report edit and a boolean in place of S1 K. Both refreshed internal manifests failed public verification as expected, with report and summary mismatches respectively. The temporary tree was removed.

## Scope and limits

Checked both source ledgers and static adapter fingerprints, private commitments including the attempt prefix, protected core (11 entries) and ledger (345 lines). Card dispositions, category membership and family slots match source metadata. 29 cards and 32 named slots cannot establish the full arm roster. K remains unknown. Only synthetic roots were tested. No real streams, market data or scientific trials were used.

Historical resource and access counters were inspected, not independently reconstructed. Authentication of the verifier and its constants requires the pinned external commit. Actual Linux temporary-directory replay is UNVERIFIED_LOCALLY. No promotion or real wiring is approved.
