# Failure-Driven Data Collection for Real-Robot Imitation Learning

<!-- TODO: GIF here — baseline missing the grasp → retrained policy grasping cleanly -->

An end-to-end imitation-learning pipeline on a real **SO-101** arm (teleop → record → train ACT on a DGX Spark → deploy), used to test one question:

> With a fixed budget of 20 extra demos, does collecting them **at the policy's observed failure cases** help more than collecting them at random?

Alongside it: bring-up and control of a **Franka Emika Panda** from my own code (impedance control, reflex recovery, pick-and-place).

## Results

Task: pick a cylinder from a taped grid on the table and place it in a bowl. **Success:** the cylinder ends in the bowl and the arm is back at rest without a collision, within 20 s of the policy starting. Each policy gets 20 trials at the same start positions in the same order, scored from video.

| Policy | Training demos | Success | Grasp success | Near base | Far |
|---|---|---|---|---|---|
| Baseline | 47 | **8/20** | 8/20 | 1/5 | 0/4 |
| + 20 random | 47 + 20 | _/20 | _/20 | _/5 | _/4 |
| + 20 targeted | 47 + 20 | _/20 | _/20 | _/5 | _/4 |

**Baseline failure analysis** ([eval/baseline_review.md](eval/baseline_review.md)):
- All 12 failures were **missed grasps**: the arm reached the cylinder, then hovered or pecked around it without closing.
- Every successful grasp led to a success (8/8). Reaching, transport and placing work; **grasping is the bottleneck**.
- Failures concentrated **near the base** and **far** from it. Almost every eval position was within ~30 px of a training start, so the problem is grasp reliability, not unseen positions.

<!-- TODO: before/after position map (eval/baseline_positions.png + retrained version) -->

**Targeted demos** (20): 8 near the base, 6 far, and 6 *recovery* demos that deliberately approach off-target, pause, re-center and then grasp, to teach the policy how to leave the hovering state.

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
| Inference | Apple MPS, **54 ms per chunk** median; control loop 29.7 Hz |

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
- **Episodes that ended mid-motion** left the next episode starting with the arm raised. They are excluded at training time instead of being deleted.

## Reproduce

```bash
git clone https://github.com/Angdupsilon/failure-driven-il && cd failure-driven-il
git clone https://github.com/huggingface/lerobot && git -C lerobot checkout 83a9ac3
uv venv && source .venv/bin/activate
uv pip install -e "./lerobot[dataset,training,feetech]"
```

Datasets (LeRobot format, top + wrist cameras, 30 fps):

| Dataset | Episodes | Used for |
|---|---|---|
| [so101-pick-bin-baseline](https://huggingface.co/datasets/Angdupsilon/so101-pick-bin-baseline) | 47 | Baseline policy |
| [so101-pick-bin-targeted](https://huggingface.co/datasets/Angdupsilon/so101-pick-bin-targeted) | 20 | Demos targeted at baseline failures |
| [so101-pick-bin-baseline-plus-targeted](https://huggingface.co/datasets/Angdupsilon/so101-pick-bin-baseline-plus-targeted) | 67 | + Targeted policy |

Checkpoints: *(TODO)*

Step-by-step eval procedure: [EVAL.md](EVAL.md).
