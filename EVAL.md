# Baseline eval procedure (20 trials)

Policy: `outputs/act_v2trim_47ep/pretrained_model`. This is the step-80k checkpoint from spark2, trained on 47 trimmed demos; final loss 0.050.
It runs on the Mac's GPU (MPS): about 41 ms per 100-step action chunk, with a 3 s warm-up on the first call.
Success criterion: the object ends inside the bowl, and the arm gets back to rest without a collision, within 20 s of the policy starting.

Every command below assumes:
```bash
cd ~/Documents/failure-driven-il && source .venv/bin/activate
```

## 1. Plug in and check the hardware
1. Plug in the follower arm (12 V supply) and both cameras. **The leader arm isn't needed.**
2. Check the follower port. It should still be `/dev/tty.usbmodem5B7B0154811`:
   ```bash
   ls /dev/tty.usbmodem*
   ```
3. Check that the top camera hasn't moved. It must print OK; if it says MOVE CAMERA, follow its hints and run it again:
   ```bash
   python tools/check_camera.py
   ```
4. Put the arm at its **rest pose** (the folded pose the demos started from) **before** launching.
   The rollout records this startup pose and drives back to it after every trial.

## 2. Run the 20 trials
```bash
lerobot-rollout --strategy.type=episodic --policy.path=outputs/act_v2trim_47ep/pretrained_model --policy.device=mps --robot.type=so101_follower --robot.port=/dev/tty.usbmodem5B7B0154811 --robot.id=follower --robot.cameras="{ top: {type: opencv, index_or_path: 1, width: 640, height: 480, fps: 30}, wrist: {type: opencv, index_or_path: 0, width: 640, height: 480, fps: 30}}" --dataset.repo_id=local/rollout_eval_act_v2trim_47ep --dataset.root=data/rollout_eval_act_v2trim_47ep --dataset.single_task="Pick up the object and place it in the bowl" --dataset.num_episodes=20 --dataset.episode_time_s=20 --dataset.reset_time_s=60 --dataset.push_to_hub=false --dataset.no_stamp=true --display_data=false 2>&1 | tee logs/eval_baseline.log
```
- Each trial runs the policy for 20 s; that's the success time limit. **Let every trial run the full 20 s** so all trials are timed the same way, and judge the result at the end.
  Watch whether the arm gets back to rest *by itself*. The automatic return to rest afterwards doesn't count.
- After each trial there's a reset phase of up to 60 s. The arm holds its rest pose while you place the cylinder at the next position. Then press **→** to start the next trial.
- **←** throws away the current trial and re-runs it. Use it only for setup mistakes (for example, the cylinder was misplaced), never because the policy failed.
- **Esc** stops the session and saves everything recorded so far.
- Keep your hands out of the camera view while a trial is running.
- Every trial's video is saved in `data/rollout_eval_act_v2trim_47ep`. Failures are the input for this afternoon's targeted demos, so this footage matters.

**Start positions:** go through the taped grid in a fixed order, the same order used for every policy's eval. Write each trial's position ID in the sheet.

## 3. Log every trial
Fill in one row per trial in `eval/baseline_trials.csv`:
- `stage`: the furthest stage the arm reached: none / reach / grasp / lift / place / return.
- `failure_mode`: a short tag, for example `missed_grasp`, `dropped_in_transit`, `missed_bowl`, `collision`, `no_return`, `timeout`, `hesitation`.

The inference latency for each action chunk is logged every 5 s in `logs/eval_baseline.log`:
```bash
grep "Rollout:" logs/eval_baseline.log
```

## Day 3: retrained policy (act_v3trim_67ep, 80k steps)

Same setup, same 20 s limit, same 20 cylinder positions as the baseline.
Before trial N, place the cylinder as in `eval/positions/trial_NN.png` (overview: `eval/positions/all_trials.png`).

```
python tools/check_camera.py
```

```
lerobot-rollout --strategy.type=episodic --policy.path=outputs/act_v3trim_67ep/pretrained_model --policy.device=mps --robot.type=so101_follower --robot.port=/dev/tty.usbmodem5B7B0154811 --robot.id=follower --robot.cameras="{ top: {type: opencv, index_or_path: 1, width: 640, height: 480, fps: 30}, wrist: {type: opencv, index_or_path: 0, width: 640, height: 480, fps: 30}}" --dataset.repo_id=local/rollout_eval_act_v3trim_67ep --dataset.root=data/rollout_eval_act_v3trim_67ep --dataset.single_task="Pick up the object and place it in the bowl" --dataset.num_episodes=20 --dataset.episode_time_s=20 --dataset.reset_time_s=60 --dataset.push_to_hub=false --dataset.no_stamp=true --display_data=false 2>&1 | tee logs/eval_targeted.log
```

## Day 3b: early-open retrains (80k steps each)

- **A** `act_v4a_87ep`: 47 original + 20 late-open + 20 early-open demos
- **B** `act_v4b_67ep`: 47 original + 20 early-open demos

Place the cylinder at `eval/positions/trial_01.png` … `trial_20.png`, in order, for both runs. Keys only work in the focused terminal (`LEROBOT_KEYBOARD=terminal`).

```bash
LEROBOT_KEYBOARD=terminal lerobot-rollout --strategy.type=episodic --policy.path=outputs/act_v4a_87ep/pretrained_model --policy.device=mps --robot.type=so101_follower --robot.port=/dev/tty.usbmodem5B7B0154811 --robot.id=follower --robot.cameras="{ top: {type: opencv, index_or_path: 1, width: 640, height: 480, fps: 30}, wrist: {type: opencv, index_or_path: 0, width: 640, height: 480, fps: 30}}" --dataset.repo_id=local/rollout_eval_act_v4a_87ep --dataset.root=data/rollout_eval_act_v4a_87ep --dataset.single_task="Pick up the object and place it in the bowl" --dataset.num_episodes=20 --dataset.episode_time_s=20 --dataset.reset_time_s=60 --dataset.push_to_hub=false --dataset.no_stamp=true --display_data=false 2>&1 | tee logs/eval_v4a.log
```

```bash
LEROBOT_KEYBOARD=terminal lerobot-rollout --strategy.type=episodic --policy.path=outputs/act_v4b_67ep/pretrained_model --policy.device=mps --robot.type=so101_follower --robot.port=/dev/tty.usbmodem5B7B0154811 --robot.id=follower --robot.cameras="{ top: {type: opencv, index_or_path: 1, width: 640, height: 480, fps: 30}, wrist: {type: opencv, index_or_path: 0, width: 640, height: 480, fps: 30}}" --dataset.repo_id=local/rollout_eval_act_v4b_67ep --dataset.root=data/rollout_eval_act_v4b_67ep --dataset.single_task="Pick up the object and place it in the bowl" --dataset.num_episodes=20 --dataset.streaming_encoding=true --dataset.episode_time_s=20 --dataset.reset_time_s=60 --dataset.push_to_hub=false --dataset.no_stamp=true --display_data=false 2>&1 | tee logs/eval_v4b.log
```

Eval A crashed after trial 4 (a double → press made trial 5 record zero frames; saving it raised ValueError). Trials 1–4 are saved in `data/rollout_eval_act_v4a_87ep`. `episodic.py` is now patched (stray → presses are dropped at episode start; empty episodes re-run). Finish trials 5–20:

```bash
LEROBOT_KEYBOARD=terminal lerobot-rollout --strategy.type=episodic --policy.path=outputs/act_v4a_87ep/pretrained_model --policy.device=mps --robot.type=so101_follower --robot.port=/dev/tty.usbmodem5B7B0154811 --robot.id=follower --robot.cameras="{ top: {type: opencv, index_or_path: 1, width: 640, height: 480, fps: 30}, wrist: {type: opencv, index_or_path: 0, width: 640, height: 480, fps: 30}}" --dataset.repo_id=local/rollout_eval_act_v4a_87ep_part2 --dataset.root=data/rollout_eval_act_v4a_87ep_part2 --dataset.single_task="Pick up the object and place it in the bowl" --dataset.num_episodes=16 --dataset.video_encoding_batch_size=16 --dataset.episode_time_s=20 --dataset.reset_time_s=60 --dataset.push_to_hub=false --dataset.no_stamp=true --display_data=false 2>&1 | tee logs/eval_v4a_part2.log
```

Faster resets: `--dataset.video_encoding_batch_size=N` (added to the part2 and B commands) defers video encoding to the end of the run. Between trials only the episode data is written (a few s) instead of ~30 s of AV1 encoding. The control loop is unchanged (frames are still written as PNGs during the episode). Expect a few minutes of encoding after the last trial — let it finish.

**Do not use `--dataset.video_encoding_batch_size`.** It crashed at the end of A part2 (`meta.episodes` is None for a new dataset → TypeError), leaving PNGs unencoded. Recovered with `tools/encode_pending_videos.py`. Trial 5 (part2 ep 0) top-camera video was lost during recovery and replaced by black frames; wrist video and joint data are intact. Eval B uses `--dataset.streaming_encoding=true` instead (encodes during the episode; save is near-instant).
