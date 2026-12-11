# Dec 11: Franka scripted pick-and-place (ship day)

Scope: the scripted pick-and-place is the Franka deliverable. No demo collection or ACT training.
Run everything on the control PC (`icic-P7560`) with `/usr/bin/python3`, keeping the external stop button in your hand.
The detailed steps (and what each one does) are in [DAY2.md](DAY2.md).

```bash
cd ~/failure-driven-il-franka
```

## 1. Set up (about 30 min)
1. Move the cylinder (4.0 cm) and bowl to the Franka table. Tape 5 start spots, 0.35–0.75 m from the base.
2. Run the gripper check (DAY2 §1):
   ```bash
   /usr/bin/python3 pickplace.py gripper-test
   ```
3. Teach `bowl`, then `p01` … `p05` (DAY2 §2):
   ```bash
   /usr/bin/python3 pickplace.py teach bowl
   ```
4. Check the taught points and the workspace box:
   ```bash
   /usr/bin/python3 pickplace.py show
   ```

## 2. First runs
Put the cylinder on p01 and run:
```bash
/usr/bin/python3 pickplace.py run p01
```
Repeat on each spot. If grasps miss, change one knob at a time (`GRASP_DZ`, `CONTACT_N`; DAY2 §3).
**Cut-off:** if it isn't reliable by about 14:00, film the best runs and report the attempt honestly ("contact-sensing grasp, X/Y").

## 3. Eval: 10 trials
The eval does one trial per taught spot, so run it twice:
```bash
/usr/bin/python3 pickplace.py eval --out results/scripted_eval_1.csv
```
```bash
/usr/bin/python3 pickplace.py eval --out results/scripted_eval_2.csv
```
Use the same success rule as the SO-101: in the bowl, back home, no reflex, ≤ 20 s. Confirm "in bowl" by eye or from video.

## 4. Film (phone, landscape, fixed on a stand)
For the 60–90 s video, you need:
- [ ] one clean scripted pick-and-place, end to end (10–15 s);
- [ ] a close-up of the descent → contact → grasp (shows the force-guarded touch);
- [ ] if one happens, a **retry** after a missed grasp (the most interesting shot);
- [ ] the impedance push from Dec 9, if not already filmed: push the arm by hand and let it spring back.

## 5. Send back
Put `results/*.csv`, `runs.log` and the phone clips in the Mac repo (`franka/results/`, `media/`).
Claude then fills in the README Franka section and the video cut.

## Notes from the run (Dec 11 afternoon)
- Camera correction: `top` (usb-0:2.4 → video6) is **wrist-mounted**, not overhead; it moves with
  the gripper. `front` (usb-0:1 → video12) is fixed at the far end of the table and sees the
  whole desk, small. The `top` name and the "overhead" comments in pickplace.py/record_cams.py
  are kept as-is so the PC copies keep their md5s.
- The front view shows a person working at the back desk: crop or blur before sharing clips.
- `cyl_d` is 0.032: the finger add-on reads ~32 mm on the 4 cm cylinder (26–29 mm at 30 N).
- p03/p04 were re-taught around the cylinder and marked with tape.
- SPEED_LIFT 0.10 m/s for the post-grasp lift and post-release retreat; trials now 16–17.5 s.
- `eval` records both cameras itself (record_cams.py in a subprocess) next to the CSV.
- Pass 1 was saved as `results/scriped_eval_1.*` (typo). Score by eye: 4/5; p03 slipped out of
  an off-centre grasp on the cylinder's curved side.
- Pass 2 (`results/scripted_eval_2.*`): 5/5 auto_success, 5/5 in the bowl by eye, 16.6–17.4 s.
- **Final scripted eval: 9/10 in the bowl** (5 spots × 2 passes, 20 s limit, 0 retries in
  all 10 trials). Only miss: pass 1 p03, off-centre grasp slipped out. CSV copies in
  `franka/results/` (pass 1 renamed from the PC's `scriped_eval_1.csv`).
- After pass 2 the front camera was lowered and tilted down; pass 1/2 front videos use the old angle.
