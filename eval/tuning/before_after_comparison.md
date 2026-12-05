# Verdict Tuning: Before vs After Comparison

## Summary Metrics

| Metric | Baseline | Tuned Best | Delta |
| --- | ---: | ---: | ---: |
| Weights Preset | `portfolio` | `portfolio` | - |
| `T_go` | 70.0 | 60.0 | -10 |
| `T_no` | 50.0 | 40.0 | -10 |
| `floor` | 1.5 | 1.0 | -0.5 |
| Agreement | 0.6000 | 1.0000 | +0.4000 |
| False Positive GO | 0 | 0 | +0 |
| False Negative GO | 0 | 0 | +0 |

## Recommendation

- **Action**: `update_config`
- **Expected Agreement Gain**: `+0.4000`
- **Rationale**: Higher agreement (1.0000 vs 0.6000) with preserves false_positive_go=0; T_go=60.0, T_no=40.0, floor=1.0 under preset 'portfolio'.

## Before Confusion Matrix (Human rows vs System columns)

| Human \ System | GO | PIVOT | NO-GO | INSUFFICIENT_EVIDENCE |
| --- | ---: | ---: | ---: | ---: |
| GO | 1 | 1 | 0 | 0 |
| PIVOT | 0 | 1 | 0 | 0 |
| NO-GO | 0 | 1 | 0 | 0 |
| INSUFFICIENT_EVIDENCE | 0 | 0 | 0 | 1 |

## After Confusion Matrix (Human rows vs System columns)

| Human \ System | GO | PIVOT | NO-GO | INSUFFICIENT_EVIDENCE |
| --- | ---: | ---: | ---: | ---: |
| GO | 2 | 0 | 0 | 0 |
| PIVOT | 0 | 1 | 0 | 0 |
| NO-GO | 0 | 0 | 1 | 0 |
| INSUFFICIENT_EVIDENCE | 0 | 0 | 0 | 1 |
