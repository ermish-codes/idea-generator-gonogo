# Verdict Tuning: Before vs After Comparison

## Summary Metrics

| Metric | Baseline | Tuned Best | Delta |
| --- | ---: | ---: | ---: |
| Weights Preset | `portfolio` | `startup` | - |
| `T_go` | 70.0 | 65.0 | -5 |
| `T_no` | 50.0 | 45.0 | -5 |
| `floor` | 1.5 | 1.0 | -0.5 |
| Agreement | 0.7500 | 1.0000 | +0.2500 |
| False Positive GO | 0 | 0 | +0 |
| False Negative GO | 0 | 0 | +0 |

## Recommendation

- **Action**: `update_config`
- **Expected Agreement Gain**: `+0.2500`
- **Rationale**: Higher agreement (1.0000 vs 0.7500) with preserves false_positive_go=0; T_go=65.0, T_no=45.0, floor=1.0 under preset 'startup'.

## Before Confusion Matrix (Human rows vs System columns)

| Human \ System | GO | PIVOT | NO-GO | INSUFFICIENT_EVIDENCE |
| --- | ---: | ---: | ---: | ---: |
| GO | 5 | 0 | 0 | 0 |
| PIVOT | 0 | 5 | 0 | 0 |
| NO-GO | 0 | 5 | 0 | 0 |
| INSUFFICIENT_EVIDENCE | 0 | 0 | 0 | 5 |

## After Confusion Matrix (Human rows vs System columns)

| Human \ System | GO | PIVOT | NO-GO | INSUFFICIENT_EVIDENCE |
| --- | ---: | ---: | ---: | ---: |
| GO | 5 | 0 | 0 | 0 |
| PIVOT | 0 | 5 | 0 | 0 |
| NO-GO | 0 | 0 | 5 | 0 |
| INSUFFICIENT_EVIDENCE | 0 | 0 | 0 | 5 |
