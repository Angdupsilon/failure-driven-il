"""Franka scripted pick-and-place: teach, grasp, eval, and self-recording data collection.

Runs on the Linux control PC with the system Python (panda-py 0.8.1 / libfranka 0.9.2):
    /usr/bin/python3 pickplace.py <command> ...

Commands (run them in a terminal at the robot; eval/collect ask you to press Enter):
    gripper-test                 home the gripper, open, close, report widths (no arm motion)
    cam-test                     grab one frame from every /dev/videoN into cam_test/ to find
                                 the colour camera index (RealSense exposes several nodes)
    set cyl_d 0.045              store a setting (cyl_d = cylinder diameter in m)
    teach NAME [--seconds 20]    free-drive for N s, then store the fingertip position as NAME
                                 NAME: bowl (fingertips on the bowl's bottom centre) or
                                       p01, p02, ... (fingertips on the table at a start spot)
    show                         print taught positions and the derived workspace box
    run POS                      one pick-and-place from start spot POS (no recording)
    eval [--positions p01,p02] [--out FILE] [--no-video]
                                 one trial per position, manual reset between trials; records
                                 the top/front cameras to FILE-minus-.csv_{top,front}.mp4
    collect --episodes N [--cams top=PATH,front=PATH] [--out DIR] [--auto-reset]
                                 record N scripted episodes (cameras + state + action) for ACT.
                                 Default cameras: overhead D455 colour as `top`, front D436
                                 colour as `front` (stable /dev/v4l/by-path names).

Every arm motion runs through one Cartesian impedance controller at 30 Hz with targets
clamped to a workspace box built from the taught points. Keep the external stop button in
your hand whenever the arm can move.
"""
import argparse
import json
import math
import os
import queue
import random
import sys
import threading
import time

import numpy as np
import panda_py
from panda_py import controllers, libfranka

HOST = "172.16.0.3"
HERE = os.path.dirname(os.path.abspath(__file__))
TAUGHT = os.path.join(HERE, "taught.json")
RUNLOG = os.path.join(HERE, "runs.log")
TASK = "Pick up the object and place it in the bowl"
# Colour nodes of the two RealSense cameras, by USB port (stable across reboots/replugs).
DEFAULT_CAMS = ("top=/dev/v4l/by-path/pci-0000:00:14.0-usb-0:2.4:1.3-video-index0,"
                "front=/dev/v4l/by-path/pci-0000:00:14.0-usb-0:1:1.3-video-index0")

FPS = 30                 # control/record loop rate
SPEED_FREE = 0.20        # m/s, moves in free space
SPEED_NEAR = 0.05        # m/s, descents near the table / bowl
SPEED_LIFT = 0.10        # m/s, straight up after a grasp or a release (moves away from contact)
APPROACH_DZ = 0.15       # approach height above the table (m)
GRASP_DZ = 0.015         # fingertip height above the table when grasping
TOP_CONTACT_DZ = 0.03    # contact above this height = landed on the object's top
CONTACT_N = 5.0          # |delta Fz| that counts as contact (N), after baseline
OPEN_W = 0.08            # gripper fully open (m)
GRASP_FORCE = 30.0       # N
MAX_RETRIES = 2
RETRY_OFFSETS = [(0.0, 0.0), (0.01, 0.0), (-0.01, 0.0), (0.0, 0.01), (0.0, -0.01)]
TIME_LIMIT = 20.0        # success criterion, same as the SO-101 eval

# Collision thresholds: normal (motion) and relaxed (hand guiding while teaching).
TORQUE = [20.0, 20.0, 18.0, 18.0, 16.0, 14.0, 12.0]
FORCE = [20.0, 20.0, 20.0, 25.0, 25.0, 25.0]
TORQUE_TEACH = [100.0] * 7
FORCE_TEACH = [100.0] * 6

# Motion stiffness: 800 N/m translational, 40 Nm/rad rotational.
STIFFNESS = np.diag([800.0, 800.0, 800.0, 40.0, 40.0, 40.0])


# ---------------------------------------------------------------- utilities

def log(msg):
    line = f"{time.strftime('%Y-%m-%d %H:%M:%S')} {msg}"
    print(line, flush=True)
    with open(RUNLOG, "a") as f:
        f.write(line + "\n")


def load_taught():
    if os.path.exists(TAUGHT):
        with open(TAUGHT) as f:
            return json.load(f)
    return {"points": {}, "settings": {}}


def save_taught(t):
    with open(TAUGHT, "w") as f:
        json.dump(t, f, indent=2)


def mat2quat(R):
    """Rotation matrix -> quaternion (x, y, z, w)."""
    tr = R[0, 0] + R[1, 1] + R[2, 2]
    if tr > 0:
        s = math.sqrt(tr + 1.0) * 2
        w, x = 0.25 * s, (R[2, 1] - R[1, 2]) / s
        y, z = (R[0, 2] - R[2, 0]) / s, (R[1, 0] - R[0, 1]) / s
    elif R[0, 0] > R[1, 1] and R[0, 0] > R[2, 2]:
        s = math.sqrt(1.0 + R[0, 0] - R[1, 1] - R[2, 2]) * 2
        w, x = (R[2, 1] - R[1, 2]) / s, 0.25 * s
        y, z = (R[0, 1] + R[1, 0]) / s, (R[0, 2] + R[2, 0]) / s
    elif R[1, 1] > R[2, 2]:
        s = math.sqrt(1.0 + R[1, 1] - R[0, 0] - R[2, 2]) * 2
        w, x = (R[0, 2] - R[2, 0]) / s, (R[0, 1] + R[1, 0]) / s
        y, z = 0.25 * s, (R[1, 2] + R[2, 1]) / s
    else:
        s = math.sqrt(1.0 + R[2, 2] - R[0, 0] - R[1, 1]) * 2
        w, x = (R[1, 0] - R[0, 1]) / s, (R[0, 2] + R[2, 0]) / s
        y, z = (R[1, 2] + R[2, 1]) / s, 0.25 * s
    q = np.array([x, y, z, w])
    return q / np.linalg.norm(q)


def ee_pose(state):
    T = np.array(state.O_T_EE).reshape(4, 4, order="F")  # column-major
    return T[:3, 3].copy(), mat2quat(T[:3, :3])


def connect(teach=False):
    panda = panda_py.Panda(HOST)  # auto-recovers from a reflex on connect
    t, f = (TORQUE_TEACH, FORCE_TEACH) if teach else (TORQUE, FORCE)
    panda.get_robot().set_collision_behavior(t, t, t, t, f, f, f, f)
    return panda


class Workspace:
    """Axis-aligned box around the taught points; every target is clamped into it."""

    def __init__(self, taught):
        pts = taught["points"]
        if "bowl" not in pts or not any(k.startswith("p") for k in pts):
            sys.exit("Teach `bowl` and at least one start spot (p01, ...) first.")
        starts = [np.array(v) for k, v in pts.items() if k.startswith("p")]
        self.table_z = float(np.median([p[2] for p in starts]))
        allxy = np.array([p[:2] for p in starts] + [pts["bowl"][:2]])
        self.lo = np.r_[allxy.min(0) - 0.12, self.table_z + 0.003]
        self.hi = np.r_[allxy.max(0) + 0.12, self.table_z + 0.55]
        for k, v in pts.items():
            r = math.hypot(v[0], v[1])
            if not (0.25 <= r <= 0.85) or abs(v[1]) > 0.7:
                sys.exit(f"Taught point {k}={v} is outside the sane reach (r 0.25-0.85 m).")

    def include(self, p, margin=0.03):
        """Grow the box so it contains p (the home pose). Without this, the first target of a
        plan, which starts at home, could be clamped to the box edge: a setpoint jump that
        the 800 N/m impedance turns into a jerk or a force reflex."""
        p = np.asarray(p, float)
        self.lo = np.minimum(self.lo, p - margin)
        self.hi = np.maximum(self.hi, p + margin)
        self.lo[2] = max(self.lo[2], self.table_z + 0.003)  # never lower the table floor

    def clamp(self, p, lo_z=None):
        lo = self.lo.copy()
        if lo_z is not None:
            lo[2] = max(lo_z, self.table_z - 0.05)
        return np.clip(p, lo, self.hi)


# ------------------------------------------------------------------ camera

class Camera:
    """Keeps the latest frame from an OpenCV camera in a background thread."""

    def __init__(self, index, width=640, height=480):
        import cv2
        self.cv2 = cv2
        if isinstance(index, str) and index.isdigit():
            index = int(index)
        self.cap = cv2.VideoCapture(index, cv2.CAP_V4L2)
        self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, width)
        self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
        self.cap.set(cv2.CAP_PROP_FPS, 30)
        for _ in range(30):  # ~1 s so auto-exposure and white balance settle
            ok, frame = self.cap.read()
        if not ok:
            sys.exit(f"Camera {index} gave no frame.")
        self.frame = frame
        self.running = True
        threading.Thread(target=self._loop, daemon=True).start()

    def _loop(self):
        while self.running:
            ok, frame = self.cap.read()
            if ok:
                self.frame = frame

    def latest(self):
        return self.frame

    def close(self):
        self.running = False
        time.sleep(0.1)
        self.cap.release()


class Recorder:
    """Per-tick arrays plus one JPEG per camera per tick, written by a background thread."""

    def __init__(self, ep_dir, cams):
        import cv2
        self.cv2, self.dir, self.cams = cv2, ep_dir, cams  # cams: {name: Camera}
        for name in cams:
            os.makedirs(os.path.join(ep_dir, "frames", name), exist_ok=True)
        self.rows = {k: [] for k in ("t", "ee", "q", "wrench", "target", "grip_cmd",
                                      "grip_width", "phase")}
        self.q = queue.Queue(maxsize=600)
        self.n = 0
        self.writer = threading.Thread(target=self._write, daemon=True)
        self.writer.start()

    def _write(self):
        while True:
            item = self.q.get()
            if item is None:
                return
            name, i, frame = item
            self.cv2.imwrite(os.path.join(self.dir, "frames", name, f"{i:06d}.jpg"), frame,
                             [self.cv2.IMWRITE_JPEG_QUALITY, 90])

    def add(self, **row):
        if not self.writer.is_alive():
            raise RuntimeError("Recorder already closed")
        for k, v in row.items():
            self.rows[k].append(v)
        for name, cam in self.cams.items():
            self.q.put((name, self.n, cam.latest().copy()))
        self.n += 1

    def close(self, meta):
        self.q.put(None)
        self.writer.join()
        np.savez(os.path.join(self.dir, "data.npz"),
                 **{k: np.array(v) for k, v in self.rows.items()})
        with open(os.path.join(self.dir, "meta.json"), "w") as f:
            json.dump(meta, f, indent=2)


# --------------------------------------------------------------- the rig

class Rig:
    """Arm (impedance controller), gripper (async ops) and optional recorder."""

    def __init__(self, panda, gripper, ws, ori):
        self.panda, self.gripper, self.ws, self.ori = panda, gripper, ws, ori
        self.ctrl = None
        self.target = None
        self.grip_cmd = OPEN_W
        self.grip_width = OPEN_W
        self.rec = None
        self.phase = "start"
        self.t0 = time.time()
        self.lo_z = None  # temporary lower z limit override (e.g. inside the bowl)

    # -- state
    def state(self):
        return self.panda.get_state()  # fresh while the controller is running

    def pos(self):
        return ee_pose(self.state())[0]

    def fz(self):
        return float(self.state().O_F_ext_hat_K[2])

    # -- one control tick (called by the episode loop)
    def tick(self, target):
        self.target = self.ws.clamp(np.asarray(target, float), self.lo_z)
        self.ctrl.set_control(self.target, self.ori)
        if self.rec is not None:
            s = self.state()
            self.rec.add(t=time.time() - self.t0, ee=ee_pose(s)[0], q=np.array(s.q),
                         wrench=np.array(s.O_F_ext_hat_K), target=self.target.copy(),
                         grip_cmd=self.grip_cmd, grip_width=self.grip_width,
                         phase=self.phase)

    # -- plan primitives: generators yielding one target per tick
    def move(self, goal, speed):
        start = self.target.copy()
        goal = np.asarray(goal, float)
        dur = max(np.linalg.norm(goal - start) / speed, 0.3)
        n = max(int(dur * FPS), 1)
        for i in range(1, n + 1):
            s = i / n
            s = 10 * s**3 - 15 * s**4 + 6 * s**5  # min-jerk
            yield start + s * (goal - start)

    def hold(self, seconds):
        for _ in range(max(int(seconds * FPS), 1)):
            yield self.target.copy()

    def descend(self, goal_z, speed, thresh=CONTACT_N):
        """Lower straight down to goal_z; stop early on contact. Sets self.contact_z."""
        yield from self.hold(0.3)
        f0 = self.fz()
        self.contact_z = None
        start = self.target.copy()
        n = max(int(abs(start[2] - goal_z) / speed * FPS), 1)
        for i in range(1, n + 1):
            p = start.copy()
            p[2] = start[2] + (goal_z - start[2]) * i / n
            yield p
            if abs(self.fz() - f0) > thresh:
                self.contact_z = float(self.pos()[2])
                back = self.target.copy()
                back[2] = self.contact_z + 0.003
                yield from self.move(back, SPEED_NEAR)
                return
        yield from self.hold(0.2)

    def grip(self, op, *args):
        """Run a blocking gripper op in a thread while the arm keeps holding."""
        result = {}

        def run():
            try:
                result["ok"] = getattr(self.gripper, op)(*args)
            except Exception as e:  # noqa: BLE001
                result["ok"], result["err"] = False, str(e)
            result["width"] = self.gripper.read_once().width

        th = threading.Thread(target=run)
        th.start()
        while th.is_alive():
            yield self.target.copy()
        self.grip_width = result["width"]
        self.last_grip = result


# ------------------------------------------------------------ the episode

def pick_place_plan(rig, obj_xy, bowl, cyl_d, out):
    """Generator: home -> pick at obj_xy -> place in bowl -> home. Fills `out`."""
    ws = rig.ws
    home = rig.target.copy()
    out.update(stage="start", retries=0, top_contacts=0)

    for attempt in range(MAX_RETRIES + 1):
        dx, dy = RETRY_OFFSETS[attempt]
        x, y = obj_xy[0] + dx, obj_xy[1] + dy
        rig.phase = "reach"
        yield from rig.move([x, y, ws.table_z + APPROACH_DZ], SPEED_FREE)
        out["stage"] = "reach"
        rig.phase = "descend"
        yield from rig.descend(ws.table_z + GRASP_DZ, SPEED_NEAR)
        if rig.contact_z is not None and rig.contact_z > ws.table_z + TOP_CONTACT_DZ:
            out["top_contacts"] += 1  # landed on the object's top: misaligned
            log(f"  contact at z={rig.contact_z:.3f} (object top?) -> retry")
        else:
            rig.phase = "grasp"
            rig.grip_cmd = 0.0
            yield from rig.grip("grasp", cyl_d, 0.1, GRASP_FORCE, 0.01, 0.01)
            w = rig.grip_width
            if rig.last_grip.get("ok") and abs(w - cyl_d) < 0.012:
                out.update(stage="grasp", grasp_width=round(w, 4))
                break
            log(f"  grasp missed (width {w:.3f}, ok={rig.last_grip.get('ok')}) -> retry")
            rig.grip_cmd = OPEN_W
            yield from rig.grip("move", OPEN_W, 0.1)
        out["retries"] = attempt + 1
        rig.phase = "retreat"
        up = rig.target.copy()
        up[2] = ws.table_z + APPROACH_DZ
        yield from rig.move(up, SPEED_NEAR)
    else:
        out["retries"] = MAX_RETRIES
        rig.phase = "home"
        yield from rig.move(home, SPEED_FREE)
        return

    rig.phase = "lift"
    up = rig.target.copy()
    up[2] = ws.table_z + APPROACH_DZ
    yield from rig.move(up, SPEED_LIFT)
    out["stage"] = "lift"

    rig.phase = "transport"
    yield from rig.move([bowl[0], bowl[1], bowl[2] + APPROACH_DZ], SPEED_FREE)
    rig.phase = "lower"
    rig.lo_z = bowl[2] + 0.005
    yield from rig.descend(bowl[2] + GRASP_DZ + 0.015, SPEED_NEAR)
    out["held_before_release"] = bool(rig.gripper.read_once().is_grasped)
    rig.phase = "release"
    rig.grip_cmd = OPEN_W
    yield from rig.grip("move", OPEN_W, 0.1)
    out["stage"] = "place"
    rig.phase = "retreat"
    up = rig.target.copy()
    up[2] = bowl[2] + APPROACH_DZ
    yield from rig.move(up, SPEED_LIFT)
    rig.lo_z = None
    rig.phase = "home"
    yield from rig.move(home, SPEED_FREE)
    out["stage"] = "home"


def reset_plan(rig, bowl, next_xy, cyl_d, out):
    """Unrecorded reset: take the cylinder out of the bowl, put it at next_xy."""
    ws = rig.ws
    home = rig.target.copy()
    out["ok"] = False
    yield from rig.move([bowl[0], bowl[1], bowl[2] + APPROACH_DZ], SPEED_FREE)
    rig.lo_z = bowl[2] + 0.005
    yield from rig.descend(bowl[2] + GRASP_DZ, SPEED_NEAR)
    yield from rig.grip("grasp", cyl_d, 0.1, GRASP_FORCE, 0.01, 0.01)
    if not (rig.last_grip.get("ok") and abs(rig.grip_width - cyl_d) < 0.012):
        yield from rig.grip("move", OPEN_W, 0.1)
        up = rig.target.copy()
        up[2] = bowl[2] + APPROACH_DZ
        yield from rig.move(up, SPEED_NEAR)
        rig.lo_z = None
        yield from rig.move(home, SPEED_FREE)
        return
    up = rig.target.copy()
    up[2] = bowl[2] + APPROACH_DZ
    yield from rig.move(up, SPEED_NEAR)
    rig.lo_z = None
    yield from rig.move([next_xy[0], next_xy[1], ws.table_z + APPROACH_DZ], SPEED_FREE)
    yield from rig.descend(ws.table_z + GRASP_DZ + 0.005, SPEED_NEAR)
    yield from rig.grip("move", OPEN_W, 0.1)
    up = rig.target.copy()
    up[2] = ws.table_z + APPROACH_DZ
    yield from rig.move(up, SPEED_NEAR)
    yield from rig.move(home, SPEED_FREE)
    out["ok"] = True


def run_plan(panda, rig, plan):
    """Drive a plan generator through the impedance controller. Returns error or None."""
    panda.move_to_start(speed_factor=0.15)
    s = panda.get_robot().read_once()
    pos, _ = ee_pose(s)
    rig.ctrl = controllers.CartesianImpedance(impedance=STIFFNESS)
    panda.start_controller(rig.ctrl)
    rig.target = pos.copy()
    rig.t0 = time.time()
    err = None
    try:
        with panda.create_context(frequency=FPS) as ctx:
            for target in plan:
                if not ctx.ok():
                    break
                rig.tick(target)
    except RuntimeError as e:
        err = str(e)
        log(f"  REFLEX/ERROR: {err}")
    finally:
        try:
            panda.stop_controller()
        except RuntimeError:
            pass
    rig.duration = time.time() - rig.t0
    if err is not None:
        panda.recover()
        panda.get_robot().set_collision_behavior(TORQUE, TORQUE, TORQUE, TORQUE,
                                                 FORCE, FORCE, FORCE, FORCE)
        log("  recovered from the error")
    return err


# --------------------------------------------------------------- commands

def setup(need_points=True):
    taught = load_taught()
    ws = Workspace(taught) if need_points else None
    cyl_d = taught["settings"].get("cyl_d")
    if need_points and cyl_d is None:
        sys.exit("Set the cylinder diameter first: pickplace.py set cyl_d 0.045")
    if need_points and cyl_d > OPEN_W - 0.01:
        sys.exit(f"cyl_d={cyl_d} is too wide for the gripper (max {OPEN_W} m).")
    return taught, ws, cyl_d


def make_rig(panda, ws):
    gripper = libfranka.Gripper(HOST)
    gripper.move(OPEN_W, 0.1)
    panda.move_to_start(speed_factor=0.15)
    home, ori = ee_pose(panda.get_robot().read_once())
    ws.include(home)
    log(f"  home={np.round(home, 3).tolist()}  box lo={np.round(ws.lo, 3).tolist()} "
        f"hi={np.round(ws.hi, 3).tolist()}")
    return Rig(panda, gripper, ws, ori)


def cmd_gripper_test(_):
    g = libfranka.Gripper(HOST)
    log("gripper-test: homing (fingers move fully open and closed once)")
    g.homing()
    s = g.read_once()
    log(f"  max_width={s.max_width:.4f}")
    g.move(0.02, 0.05)
    log(f"  after move(0.02): width={g.read_once().width:.4f}")
    g.move(OPEN_W, 0.05)
    log(f"  after move(open): width={g.read_once().width:.4f}")


def cmd_cam_test(_):
    import glob
    import cv2
    out = os.path.join(HERE, "cam_test")
    os.makedirs(out, exist_ok=True)
    devs = sorted(glob.glob("/dev/video*"), key=lambda d: int(d.replace("/dev/video", "")))
    for d in devs:
        i = int(d.replace("/dev/video", ""))
        cap = cv2.VideoCapture(i, cv2.CAP_V4L2)
        ok, frame = cap.read() if cap.isOpened() else (False, None)
        cap.release()
        colour = (ok and frame is not None and frame.ndim == 3
                  and np.abs(frame[..., 0].astype(int) - frame[..., 2]).mean() > 3)
        if colour:
            path = os.path.join(out, f"video{i}.jpg")
            cv2.imwrite(path, frame)
            log(f"cam-test video{i}: {frame.shape[1]}x{frame.shape[0]} colour -> {path}")
        else:
            shape = None if frame is None else frame.shape
            log(f"cam-test video{i}: no colour frame (ok={ok}, shape={shape}; IR is grey)")


def cmd_set(a):
    t = load_taught()
    t["settings"][a.key] = float(a.value)
    save_taught(t)
    log(f"set {a.key} = {a.value}")


def cmd_teach(a):
    panda = connect(teach=True)
    log(f"teach {a.name}: free-drive for {a.seconds:.0f} s. Guide the fingertips to the spot, "
        "then let go before time runs out.")
    panda.teaching_mode(True)
    try:
        for left in range(int(a.seconds), 0, -1):
            if left <= 5 or left % 5 == 0:
                print(f"  {left} s left", flush=True)
            time.sleep(1)
    finally:
        panda.teaching_mode(False)
    pos, _ = ee_pose(panda.get_robot().read_once())
    t = load_taught()
    t["points"][a.name] = [round(float(v), 4) for v in pos]
    save_taught(t)
    log(f"  stored {a.name} = {t['points'][a.name]}")


def cmd_show(_):
    t = load_taught()
    print(json.dumps(t, indent=2))
    if t["points"]:
        ws = Workspace(t)
        print(f"table_z={ws.table_z:.4f}  box lo={np.round(ws.lo, 3).tolist()} "
              f"hi={np.round(ws.hi, 3).tolist()}")
        print("(run/eval/collect also grow this box to contain the home pose)")


def one_trial(panda, rig, taught, cyl_d, pos_name):
    out = {"position": pos_name}
    plan = pick_place_plan(rig, taught["points"][pos_name][:2], taught["points"]["bowl"],
                           cyl_d, out)
    err = run_plan(panda, rig, plan)
    out["duration_s"] = round(rig.duration, 2)  # from controller start, like the SO-101
    out["error"] = err
    out["auto_success"] = bool(err is None and out.get("stage") == "home"
                               and out.get("held_before_release")
                               and out["duration_s"] <= TIME_LIMIT)
    return out


def cmd_run(a):
    taught, ws, cyl_d = setup()
    panda = connect()
    rig = make_rig(panda, ws)
    out = one_trial(panda, rig, taught, cyl_d, a.pos)
    log(f"run {a.pos}: {json.dumps(out)}")


def start_video(prefix):
    """Run record_cams.py in its own low-priority process (no GIL sharing with the control
    loop). Returns the process, or None if it could not start."""
    import subprocess
    script = os.path.join(HERE, "record_cams.py")
    os.makedirs(os.path.dirname(prefix), exist_ok=True)
    logf = open(prefix + "_rec.log", "w")
    proc = subprocess.Popen([sys.executable, script, "--out", prefix],
                            stdout=logf, stderr=subprocess.STDOUT)
    time.sleep(3)  # cameras need ~1 s to open; fail early rather than mid-eval
    if proc.poll() is not None:
        log(f"  WARNING: video recorder exited (see {prefix}_rec.log); eval continues "
            "without video")
        return None
    log(f"  recording video -> {prefix}_top.mp4, {prefix}_front.mp4")
    return proc


def stop_video(proc):
    import signal
    if proc is None:
        return
    proc.send_signal(signal.SIGINT)
    try:
        proc.wait(timeout=15)
    except Exception:  # noqa: BLE001
        proc.kill()
    log("  video recorder stopped")


def cmd_eval(a):
    import csv
    taught, ws, cyl_d = setup()
    names = a.positions.split(",") if a.positions else sorted(
        k for k in taught["points"] if k.startswith("p"))
    panda = connect()
    rig = make_rig(panda, ws)
    rows = []
    video = None if a.no_video else start_video(os.path.splitext(os.path.abspath(a.out))[0])
    try:
        for i, name in enumerate(names):
            ans = input(f"[{i + 1}/{len(names)}] Put the cylinder on {name}, then Enter "
                        "(s = skip, q = quit): ").strip().lower()
            if ans == "q":
                break
            if ans == "s":
                continue
            out = one_trial(panda, rig, taught, cyl_d, name)
            log(f"eval {name}: {json.dumps(out)}")
            rows.append(out)
            input("  Remove the cylinder from the bowl, then Enter: ")
    finally:
        stop_video(video)
    keys = ["position", "stage", "retries", "top_contacts", "grasp_width",
            "held_before_release", "duration_s", "auto_success", "error"]
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    with open(a.out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=keys, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    ok = sum(r["auto_success"] for r in rows)
    log(f"eval done: {ok}/{len(rows)} auto_success (confirm object-in-bowl by video). "
        f"CSV: {a.out}")


def cmd_collect(a):
    taught, ws, cyl_d = setup()
    names = sorted(k for k in taught["points"] if k.startswith("p"))
    out_dir = os.path.expanduser(a.out)
    os.makedirs(out_dir, exist_ok=True)
    start_idx = len([d for d in os.listdir(out_dir) if d.startswith("ep_")])
    cams = {}
    for spec in a.cams.split(","):
        name, dev = spec.split("=", 1)
        cams[name] = Camera(dev)
        log(f"camera {name}: {dev}")
    panda = connect()
    rig = make_rig(panda, ws)
    order = [names[i % len(names)] for i in range(a.episodes)]
    random.shuffle(order)
    kept = 0
    try:
        for i, name in enumerate(order):
            ep = start_idx + i
            if i == 0 or not a.auto_reset or not reset_ok:
                ans = input(f"[{i + 1}/{len(order)}] Put the cylinder on {name}, then "
                            "Enter (q = quit): ").strip().lower()
                if ans == "q":
                    break
            ep_dir = os.path.join(out_dir, f"ep_{ep:04d}")
            rig.rec = Recorder(ep_dir, cams)
            out = one_trial(panda, rig, taught, cyl_d, name)
            out.update(episode=ep, fps=FPS, task=TASK)
            rig.rec.close(out)
            rig.rec = None
            kept += out["auto_success"]
            log(f"collect ep_{ep:04d} {name}: {json.dumps(out)}")
            reset_ok = False
            if a.auto_reset and out["auto_success"] and i + 1 < len(order):
                nxt = taught["points"][order[i + 1]][:2]
                r = {}
                err = run_plan(panda, rig, reset_plan(rig, taught["points"]["bowl"], nxt,
                                                      cyl_d, r))
                reset_ok = err is None and r.get("ok", False)
                log(f"  auto-reset to {order[i + 1]}: {'ok' if reset_ok else 'FAILED'}")
            if not reset_ok and i + 1 < len(order):
                input("  Take the cylinder out of the bowl, then Enter: ")
    finally:
        for cam in cams.values():
            cam.close()
    log(f"collect done: {kept} auto-successful episodes in {out_dir}")


def main():
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("gripper-test")
    sub.add_parser("cam-test")
    s = sub.add_parser("set")
    s.add_argument("key")
    s.add_argument("value")
    s = sub.add_parser("teach")
    s.add_argument("name")
    s.add_argument("--seconds", type=float, default=20)
    sub.add_parser("show")
    s = sub.add_parser("run")
    s.add_argument("pos")
    s = sub.add_parser("eval")
    s.add_argument("--positions", default="")
    s.add_argument("--out", default=os.path.join(HERE, "results", "scripted_eval.csv"))
    s.add_argument("--no-video", action="store_true",
                   help="don't record the top/front cameras (default: record next to --out)")
    s = sub.add_parser("collect")
    s.add_argument("--episodes", type=int, required=True)
    s.add_argument("--cams", default=DEFAULT_CAMS)
    s.add_argument("--out", default="~/franka_data/raw")
    s.add_argument("--auto-reset", action="store_true")
    a = p.parse_args()
    {"gripper-test": cmd_gripper_test, "cam-test": cmd_cam_test, "set": cmd_set, "teach": cmd_teach,
     "show": cmd_show, "run": cmd_run, "eval": cmd_eval,
     "collect": cmd_collect}[a.cmd](a)


if __name__ == "__main__":
    main()
