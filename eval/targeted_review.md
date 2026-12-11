# Retrained eval review (act_v3trim_67ep = 47 original + 20 targeted demos)

**Result: 8/20 (40%), the same as the baseline (8/20).** Scored by video review: cylinder in the bowl and arm back at rest within 20 s.
Successes were trials 5, 11, 12, 13, 15, 16, 18 and 20. Timing was fine: loop median 29.6 Hz, inference median 77 ms.

## Caveat: the positions were not the same
Detected from the first frame, only 4 of the 20 trials (3, 10, 12, 15) were within 30 px of the baseline trial with the same number.
The set leaned right: 9 right-side trials, compared with 7 in the baseline. So compare zone by zone rather than trial by trial (`eval/targeted_positions.json`).

| Zone | Baseline | Retrained |
|---|---|---|
| near the base (targeted) | 1/5 | **4/5** |
| far, toward the bowl (targeted) | 0/4 | 1/1 (left-far) |
| left-mid / left far side | 4/6 | 1/4 |
| right-mid / right far side | 3/5 | 3/9 |
| next to the gripper (center) | 0/1 | 0/2 |

The targeted zones improved: near the base went from 1/5 to 4/5. Mid-range positions on both sides got worse.

## Why: the targeted demos taught "open the gripper late, at the cylinder"
The user's observation, that the jaws open too low and push the cylinder, is confirmed by the joint data and the wrist camera.

Here, "open" means the first moment the gripper reading rises above 15. Shoulder lift is -105° at rest; the higher the number, the lower the arm.

| | Shoulder lift when the gripper opens (median) | Arm motion from open to close |
|---|---|---|
| Original 47 demos | **-79° to -95°** (opens during lift-off, high) | ~190–220° |
| Targeted 20 demos | **-16° to +18°** (opens at the cylinder, low) | ~30–45° |
| Baseline policy | -87° | 177° |
| Retrained policy | -32° | 55° |

- 17 of the 20 targeted demos opened late; only 7 of the 47 originals did. ACT learned the late opening.
- Retrained trials that opened **early** (while the arm was still folded): 4/7 succeeded. Trials that opened **late**: 4/13.
- In the wrist camera, late-opening trials (1, 2, 6, 8, 19) show the cylinder large and off-center when the jaws open, then pushed sideways out of view within about 1 s. When the gripper opens early (trial 13), the jaws come down from above with the cylinder centered.

## Fix
Re-record the targeted demos with one consistent grasp: **open the gripper fully right after lift-off (high), come down over the cylinder with the jaws already open and centered, then close.**
Replace the 20 late-open demos with these, keeping the original 47 plus 20 new ones, and retrain with the same settings (about 6 h on a Spark). Then evaluate again, this time placing the cylinder from `eval/positions/trial_NN.png` in order.
