# Failure-Driven Data Collection for Real-Robot Imitation Learning

<!-- TODO: GIF here: late-open policy pushing the cylinder → final policy grasping cleanly -->

An end-to-end imitation-learning pipeline on a real **SO-101** arm (teleop → record → train ACT on a DGX Spark → deploy), used to test one question:

> Does collecting extra demos **at the policy's observed failure cases** fix those failures?

(A same-size *random* control set was planned but not run in the time available.)

Alongside it: bring-up and control of a **Franka Emika Panda** from my own code (impedance control, reflex recovery, pick-and-place).

## Results

Task: pick a cylinder from a taped grid on the table and place it in a bowl. **Success:** the cylinder ends in the bowl and the arm is back at rest without a collision, within 20 s of the policy starting. Each policy gets 20 trials at the same start positions in the same order, scored from video.

| Policy | Training demos | Success |
|---|---|---|
| Baseline | 47 | 8/20 |
| + 20 targeted | 47 + 20 | 8/20 |
| **+ 20 targeted + 20 early-open** | 47 + 20 + 20 | **11/20** |
| + 20 early-open only (ablation) | 47 + 20 | 4/20 |

One eval of 20 trials per policy, so about ±2 trials is noise: the 8 → 11 gain is suggestive, the 11 vs. 4 ablation gap is not noise.

**1. Baseline failure analysis** ([eval/baseline_review.md](eval/baseline_review.md)):
- All 12 failures were **missed grasps**: the arm reached the cylinder, then hovered or pecked around it without closing.
- Every successful grasp led to a success (8/8). Reaching, transport and placing work; **grasping is the bottleneck**.
- Failures concentrated **near the base** and **far** from it. Almost every eval position was within ~30 px of a training start, so the problem is grasp reliability, not unseen positions.

**2. Targeted demos** (20): 8 near the base, 6 far, and 6 *recovery* demos that approach off-target, pause, re-center and then grasp.
Result: still 8/20, but the *kind* of failure changed ([eval/targeted_review.md](eval/targeted_review.md)). Near the base went from 1/5 to 4/5, while mid-range positions got worse.

**3. Why it didn't help overall: the demos taught a bad habit.** Joint data showed 17 of the 20 targeted demos opened the gripper *late*, with the arm already low next to the cylinder (shoulder lift at opening: about 0° vs. about −85° in the original demos). The retrained policy copied it: its median shoulder lift at opening moved from −87° to −32°, and the wrist camera shows the opening jaws pushing the cylinder away.

**4. Fix: 20 early-open demos** (gripper opens while the arm is still raised). Adding them on top of everything gave **11/20**, and the policy now opens high. The ablation that drops the 20 late-open targeted demos scored only 4/20, mostly hovering and re-grasping without a clean close: the targeted demos still carried useful grasp coverage once their timing problem was corrected.

**Takeaway:** failure-targeted data helps only if the demos themselves are checked. Here a single motion detail (when the gripper opens) cancelled the benefit, and it was visible in the joint data before any retraining.

## Pipeline

```
leader-follower teleop ──▶ lerobot-record (top + wrist cam, 30 Hz)
        ──▶ trim idle frames / exclude bad episodes (raw data untouched)
        ──▶ ACT training on DGX Spark (80k steps, batch 8)
        ──▶ lerobot-rollout on the arm ──▶ video review ──▶ targeted demos ──▶ retrain
```

| | |
|---|---|
| Robot | SO-101 (leader-follower), Feetech servos |
| Cameras | fixed overhead + wrist, 640×480 |
| Policy | ACT, 100-step action chunks |
| Training | NVIDIA DGX Spark (GB10), ~3.8 steps/s |
| Inference | Apple MPS: 54 ms per chunk median (baseline), 108 ms (final policy); control loop ~29 Hz |

Data-discipline tools in [`tools/`](tools/):
- `trim_dataset.py`: trims idle time at the start and end of each episode (checked frame-accurate against the source).
- `check_camera.py`: measures live camera drift against a reference frame with phase correlation; drift across all 50 demos was under 3 px.

## Franka Panda

Brought up on a PREEMPT_RT control PC with panda-py / libfranka 0.9.2 ([`franka/bringup.py`](franka/bringup.py)):
- [x] State check and a first joint motion under my own code
- [x] Move to the home pose
- [x] Cartesian impedance control (200 N/m commanded, ~140–200 N/m measured from hand pushes)
- [x] Triggered a Cartesian reflex on purpose and recovered from it
- [ ] Force-guarded pick-and-place: descend under impedance until contact, then grasp

<!-- TODO: impedance + reflex-recovery clips -->

## What broke (selected from the debugging log)

- **Live visualization stalled the control loop.** The Rerun display took 76% of loop time, so camera frames went stale (1.1 s) and recording crashed. Fix: turn the display off during recording.
- **The camera got bumped mid-dataset.** Found it with a phase-correlation drift check, then re-recorded all 50 demos with the camera on an overhead boom.
- **Wrong libfranka for the firmware.** The arm is a Panda (FCI v5), so it needs libfranka 0.9.x; a newer FR3-targeted build doesn't work with it.
- **The force reading has a ~3 N resting offset**, so a baseline is subtracted in code before any contact detection.
- **Recordings kept stopping on their own.** LeRobot's macOS keyboard listener hears keys in *every* app, so typing Esc/q elsewhere stopped the recording. Patched it to read keys only from the focused terminal (`LEROBOT_KEYBOARD=terminal`).
- **An extra → keypress crashed an eval** (an empty episode was saved). Patched the rollout loop to drop stray keypresses and re-run empty episodes.
- **Waiting ~30 s between eval trials** was video encoding. LeRobot's batch encoding then crashed on a new dataset; streaming encoding works. The unencoded frames were recovered with [`tools/encode_pending_videos.py`](tools/encode_pending_videos.py).
- **Episodes that ended mid-motion** left the next episode starting with the arm raised. They are excluded at training time instead of being deleted.

## Reproduce

```bash
git clone https://github.com/Angdupsilon/failure-driven-il && cd failure-driven-il
git clone https://github.com/huggingface/lerobot && git -C lerobot checkout 83a9ac3
uv venv && source .venv/bin/activate
uv pip install -e "./lerobot[dataset,training,feetech]"
git -C lerobot apply ../patches/lerobot-local.patch   # terminal-only keys, rollout fixes
```

Datasets (LeRobot format, top + wrist cameras, 30 fps):

| Dataset | Episodes | Used for |
|---|---|---|
| [so101-pick-bin-baseline](https://huggingface.co/datasets/Angdupsilon/so101-pick-bin-baseline) | 47 | Baseline policy |
| [so101-pick-bin-targeted](https://huggingface.co/datasets/Angdupsilon/so101-pick-bin-targeted) | 20 | Demos targeted at baseline failures |
| [so101-pick-bin-baseline-plus-targeted](https://huggingface.co/datasets/Angdupsilon/so101-pick-bin-baseline-plus-targeted) | 67 | + Targeted policy |

Checkpoints: *(TODO)*

Step-by-step eval procedure: [EVAL.md](EVAL.md).
