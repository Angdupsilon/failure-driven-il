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
