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
