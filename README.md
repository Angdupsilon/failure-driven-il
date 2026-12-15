# Failure-Driven Data Collection for Real-Robot Imitation Learning

![Left: the policy trained on late-open demos opens low and pushes the cylinder away. Right: after adding 20 early-open demos it opens high, grasps and places in the bowl.](media/so101_before_after.gif)

*Same start position, 1.5x speed. Left: + targeted demos (gripper opens low, pushes the cylinder). Right: + 20 early-open demos (clean grasp, into the bowl).*

An end-to-end imitation-learning pipeline on a real **SO-101** arm (teleop → record → train ACT on a DGX Spark → deploy), used to test one question:

> Does collecting extra demos **at the policy's observed failure cases** fix those failures?

(A same-size *random* control set was planned but not run in the time available.)

Alongside it: bring-up and control of a **Franka Emika Panda** from my own code (impedance control, reflex recovery, and a scripted pick-and-place that scored **9/10**).

## Results

Task: pick a cylinder from a taped grid on the table and place it in a bowl. **Success:** the cylinder ends in the bowl and the arm is back at rest without a collision, within 20 s of the policy starting. Each policy gets 20 trials on the same taped grid, scored from video. The start positions were meant to match trial by trial, but only 4 of the + targeted policy's 20 trials were within 30 px of the baseline trial with the same number ([eval/targeted_review.md](eval/targeted_review.md)); the two early-open evals placed the cylinder from reference photos of the baseline positions ([EVAL.md](EVAL.md)), but how closely they matched wasn't measured.

| Policy | Training demos | Success |
|---|---|---|
| Baseline | 47 | 8/20 |
| + 20 targeted | 47 + 20 | 8/20 |
| **+ 20 targeted + 20 early-open** | 47 + 20 + 20 | **11/20** |
| + 20 early-open only (ablation) | 47 + 20 | 4/20 |

One eval of 20 trials per policy, so these are small samples. 8 → 11 is within noise (Fisher's exact test, p ≈ 0.53). 11 vs. 4 is the largest gap but still only borderline (p ≈ 0.05): a real difference is likely, not established.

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
- [x] Scripted pick-and-place, **9/10** on a 10-trial eval (below)

### Scripted pick-and-place

Same task as the SO-101 (cylinder from a taped spot into a bowl, success within 20 s), run by [`franka/pickplace.py`](franka/pickplace.py):
- **Teach by hand:** the arm goes into free-drive and I guide the fingertips to the bowl and to 5 start spots spread 21–26 cm around it (0.37–0.77 m from the base). The script stores the positions and builds a workspace box from them.
- **One controller for every move:** Cartesian impedance at 800 N/m and 30 Hz, minimum-jerk waypoints, every target clamped into the box.
- **Grasp:** a slow descent with a contact guard (it stops if the vertical force jumps), then a grasp whose width must match the cylinder. A miss retries up to twice, 1 cm to either side.
- **Place:** a slow descent to just above the bowl's rim, release, and a 10 cm/s retreat.

| Eval | Trials | In the bowl | Time per trial |
|---|---|---|---|
| Pass 1 | 5 spots | 4/5 | 16.3–17.5 s |
| Pass 2 | 5 spots | 5/5 | 16.6–17.4 s |
| **Total** | **10** | **9/10** | all within 20 s, no retries |

Scored by eye and checked against the front and wrist camera recordings. The only miss (pass 1, spot 3): the cylinder was placed a little off its spot, the gripper closed on its curved side, and it slid out during the lift. Per-trial CSVs: [`franka/results/`](franka/results/).

| One pass 2 trial (2x) | The pass 1 miss (1.5x) |
|---|---|
| ![Franka grasps the cylinder from spot 1 and places it in the bowl](media/franka_pickplace.gif) | ![The cylinder slips out of an off-centre grasp during the lift](media/franka_slip.gif) |

Full clips (front camera | wrist camera):
- [media/franka_0_eval_pass2.mp4](media/franka_0_eval_pass2.mp4): all of pass 2 at 2x, 58 s
- [media/franka_1_p03_slip.mp4](media/franka_1_p03_slip.mp4): the pass 1 miss at real speed, 20 s

What it took, from the run log:
- **A finger attachment changed the grasp width.** The 4 cm cylinder reads 26–29 mm between the padded fingers at 30 N, so the width check rejected real grasps until the expected width was re-measured (32 mm).
- **Trials ran right at the 20 s limit** (18.9–20.0 s). Only the two upward moves (the lift after the grasp and the retreat after the release) were sped up, from 5 to 10 cm/s. Every move toward the table or the bowl stays at 5 cm/s, and trials dropped to 16–17.5 s.
- **The eval records its own video:** `eval` starts a separate, low-priority camera recorder ([`franka/record_cams.py`](franka/record_cams.py)) so recording can't slow the control loop. Each frame is stamped with the same clock as the run log, so every log line can be found in the video.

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

Step-by-step eval procedure: [EVAL.md](EVAL.md).
