# Baseline eval review

Policy: act_v2trim_47ep (step 80k). There were 20 trials, each scored against the success criterion: the cylinder is in the bowl and the arm is back at rest within 20 s.

**Result: 8/20 (40%) by video and joint-state review (confirmed; the live count of 4/20 was a miscount).** Video review is the scoring method for every policy.
Successes were trials 2, 3, 7, 11, 12, 14, 18 and 19. The arm was back at rest after 12.6–15.3 s.

## How it failed
- **All 12 failures were failed grasps.** The arm reached the cylinder, then hovered or pecked around it without closing on it, sometimes for the whole 20 s. Three times it swung to the bowl empty-handed, and three times it returned to rest empty and then went out again.
- **Every successful grasp led to a success:** 8/8, with no drops in transit, no misses of the bowl and no collisions. Reaching, placing and returning are solved. **Grasping is the bottleneck.**

## Where it failed (cylinder position from the first frame; map in `baseline_positions.png`)
| Zone | Success |
|---|---|
| left-mid (beside the gripper, left) | 4/6 |
| right-mid | 2/3 |
| far right side | 1/2 |
| near the base, in front of the arm (left and right) | 1/5 |
| far (toward/beside the bowl, far right) | 0/4 |

- All but one of the eval positions were within about 30 px of a training-demo start; the exception is trial 9 at 52 px. So most failures are **not** positions the policy never saw.
  The grasp itself is unreliable. The same spot gave 2 successes and 1 failure (trials 1, 2 and 12, all at about (182, 276)).
- Your observation holds: the near-base and far positions are the weakest.

## Targeted demos (~20)
1. **Near the base (8):** 4 front-left, 3 front-right, and 1 directly beside the gripper.
2. **Far (6):** 3 far-left (toward the bowl's left), 2 far-right, and 1 at about trial 9's position (upper right).
3. **Recovery (6), at mixed positions:** approach slightly off-target on purpose, pause, re-center over the cylinder, then grasp. This shows the policy how to get out of the hovering state it keeps getting stuck in.

For every demo, grasp the same way: come in from above, center the jaws, close firmly, then lift clearly before moving. A consistent grasp is easier for ACT to learn.
