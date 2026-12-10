"""Franka Panda bring-up, one step per subcommand. Runs on the Linux control PC.

Robot: Panda, FCI server version 5 -> panda-py 0.8.1 (bundled libfranka 0.9.2).
Usage:  /usr/bin/python3 bringup.py check | wiggle | home | impedance | recover
        (plain `python3` on the control PC is conda 3.14, which lacks numpy/panda_py)
Every motion step is slow (speed_factor 0.1) and sets explicit collision
thresholds first. Keep a hand on the external stop button for every motion step.
"""
import csv
import sys
import time

import numpy as np
import panda_py
from panda_py import controllers

HOST = "172.16.0.3"
SPEED = 0.1  # fraction of max velocity for all point-to-point moves

# libfranka example defaults: torques (Nm) per joint, forces (N/Nm) per Cartesian axis.
TORQUE = [20.0, 20.0, 18.0, 18.0, 16.0, 14.0, 12.0]
FORCE = [20.0, 20.0, 20.0, 25.0, 25.0, 25.0]


def set_thresholds(panda):
    panda.get_robot().set_collision_behavior(TORQUE, TORQUE, TORQUE, TORQUE,
                                             FORCE, FORCE, FORCE, FORCE)


def connect():
    panda = panda_py.Panda(HOST)
    set_thresholds(panda)
    return panda


def report(panda, label):
    s = panda.get_robot().read_once()  # fresh; panda.get_state() can be stale
    print(f"[{label}] mode={s.robot_mode}")
    print(f"[{label}] q   = {np.round(s.q, 3).tolist()}")
    print(f"[{label}] pos = {np.round(np.array(s.O_T_EE)[12:15], 4).tolist()}")  # col-major 4x4
    print(f"[{label}] ext wrench = {np.round(s.O_F_ext_hat_K, 2).tolist()}")


def check():
    """No motion: connect, set thresholds, print state."""
    panda = connect()
    report(panda, "check")


def wiggle():
    """Smallest possible motion: joint 7 (the wrist flange) +0.15 rad and back."""
    panda = connect()
    report(panda, "before")
    q0 = np.array(panda.q)
    for dq in (+0.15, 0.0):
        q = q0.copy()
        q[6] += dq
        panda.move_to_joint_position(q, speed_factor=SPEED)
    report(panda, "after")


def home():
    """Move to panda-py's standard start pose. Joint 1 may swing a long way."""
    panda = connect()
    report(panda, "before")
    panda.move_to_start(speed_factor=SPEED)
    report(panda, "after")


def impedance(seconds=20.0, log_path="impedance_log.csv"):
    """Hold the current pose softly; push the arm by hand and log the measured force."""
    panda = connect()
    pos0 = panda.get_position()
    ori0 = panda.get_orientation()
    # Soft: 200 N/m translational, 10 Nm/rad rotational (panda-py default is 600 / 40).
    ctrl = controllers.CartesianImpedance(
        impedance=np.diag([200.0, 200.0, 200.0, 10.0, 10.0, 10.0]))
    # Resting wrench (load-model offset, ~3 N here); logged forces have it subtracted.
    f0 = np.array(panda.get_state().O_F_ext_hat_K)
    panda.start_controller(ctrl)
    print(f"Impedance on for {seconds:.0f} s: push the arm gently by hand.")
    print(f"Baseline wrench subtracted: {np.round(f0, 2).tolist()}")
    t0 = time.time()
    try:
        with open(log_path, "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["t", "fx", "fy", "fz", "tx", "ty", "tz", "dx", "dy", "dz"])
            with panda.create_context(frequency=50, max_runtime=seconds) as ctx:
                while ctx.ok():
                    ctrl.set_control(pos0, ori0)
                    s = panda.get_state()
                    d = panda.get_position() - pos0
                    w.writerow([round(time.time() - t0, 3),
                                *np.round(np.array(s.O_F_ext_hat_K) - f0, 3),
                                *np.round(d, 4)])
        print(f"Done. Log written to {log_path}")
    except RuntimeError as e:
        print(f"REFLEX at t={time.time() - t0:.2f} s: {e}")
        print(f"Log written to {log_path}. Run `recover` before the next motion.")
    finally:
        try:
            panda.stop_controller()
        except RuntimeError:
            pass
    report(panda, "after")


def recover():
    """Clear a reflex (e.g. collision) in code, then confirm the robot is ready again."""
    panda = panda_py.Panda(HOST)
    s = panda.get_state()
    print(f"[before] mode={s.robot_mode}")
    print(f"[before] last_motion_errors={s.last_motion_errors}")
    panda.recover()
    set_thresholds(panda)  # re-apply ours after recovery
    report(panda, "after")


if __name__ == "__main__":
    steps = {"check": check, "wiggle": wiggle, "home": home, "impedance": impedance,
             "recover": recover}
    if len(sys.argv) != 2 or sys.argv[1] not in steps:
        sys.exit(f"usage: python3 bringup.py {' | '.join(steps)}")
    steps[sys.argv[1]]()
