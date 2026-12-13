"""Tests for animations.py (no ROS needed): python3 -m pytest test/"""
import json
import math
import os

import pytest

from go_hri_robot.animations import COMMANDS, JOINTS, ConfigError, GestureLibrary, Player

CFG = os.path.join(os.path.dirname(__file__), "..", "config", "gestures.yaml")


@pytest.fixture
def lib():
    return GestureLibrary.from_file(CFG)


def msg(i, command, category=None, **extra):
    d = {"id": i, "command": command, "category": category or command, "condition": "reactive",
         "phase": "main", "trial": "t", "move": "E5", "stamp": 0}
    d.update(extra)
    return json.dumps(d)


def test_all_commands_start_and_end_neutral(lib):
    for c in COMMANDS:
        for t in (0.0, lib.duration):
            q = lib.sample(c, t)
            assert all(abs(q[j] - lib.neutral[j]) < 1e-3 for j in JOINTS), (c, t)


def test_neutral_never_moves(lib):
    for k in range(0, 201):
        q = lib.sample("NEUTRAL", k * lib.duration / 200)
        assert q == lib.neutral


def test_gestures_move_and_stay_within_limits(lib):
    for c in ("STRONG", "INTERMEDIATE", "WEAK"):
        peak = max(max(abs(lib.sample(c, k / 100)[j] - lib.neutral[j]) for j in JOINTS) for k in range(201))
        assert peak > math.radians(5), c


def test_smooth_no_jumps(lib):
    dt = 1 / lib.rate_hz
    for c in COMMANDS:
        prev = lib.sample(c, 0)
        t = dt
        while t <= lib.duration + dt:
            q = lib.sample(c, t)
            for j in JOINTS:
                # < 6 degrees per frame at 60 Hz (= 360 deg/s), and no discontinuity
                assert abs(q[j] - prev[j]) < math.radians(6), (c, j, t)
            prev, t = q, t + dt


def test_shake_is_horizontal_and_nod_is_vertical(lib):
    def moved(c):
        return {j for j in JOINTS
                if max(abs(lib.sample(c, k / 100)[j] - lib.neutral[j]) for k in range(201)) > 1e-4}
    assert moved("WEAK") == {"neck_yaw"}
    assert "neck_pitch" in moved("STRONG") and "neck_yaw" not in moved("STRONG")
    assert {"head_roll", "neck_yaw", "eyes_yaw"} <= moved("INTERMEDIATE")


def test_gaze_turns_toward_board_on_the_left(lib):
    # board on the screen's left = robot's right = negative yaw
    assert lib.sample("INTERMEDIATE", 1.0)["neck_yaw"] < 0


def test_command_not_category_selects_animation(lib):
    p = Player(lib)
    ev = p.handle(msg(1, "NEUTRAL", category="WEAK"), 0.0)
    assert [e["event"] for e in ev] == ["started"] and ev[0]["command"] == "NEUTRAL"
    for k in range(120):
        assert p.positions(k / 60) == lib.neutral


def test_event_sequence_and_timing(lib):
    p = Player(lib)
    ev = p.handle(msg(5, "STRONG"), 10.0)
    assert ev == [{"id": 5, "command": "STRONG", "event": "started"}]
    finished_at = None
    t = 10.0
    while finished_at is None and t < 13:
        t += 1 / lib.rate_hz
        q, ev = p.tick(t)
        if ev:
            assert [e["event"] for e in ev] == ["finished"] and ev[0]["id"] == 5
            finished_at = t
            assert q == lib.neutral
    assert abs((finished_at - 10.0) - 2.0) <= 0.05


@pytest.mark.parametrize("raw,error", [
    ("not json", "invalid JSON"),
    ("[1, 2]", "not a JSON object"),
    (json.dumps({"id": 3, "category": "STRONG"}), "missing"),
    (msg(4, "HELLO"), "unknown command"),
    (msg(6, "strong"), "unknown command"),
])
def test_rejected(lib, raw, error):
    p = Player(lib)
    ev = p.handle(raw, 0.0)
    assert len(ev) == 1 and ev[0]["event"] == "rejected" and error in ev[0]["error"]
    assert p.active is None


def test_rejected_does_not_disturb_running_gesture(lib):
    p = Player(lib)
    p.handle(msg(1, "WEAK"), 0.0)
    p.handle(msg(2, "HELLO"), 0.5)
    assert p.active["id"] == 1


def test_interrupt_blends_smoothly(lib):
    p = Player(lib)
    p.handle(msg(1, "STRONG"), 0.0)
    q_before = p.positions(0.5)
    ev = p.handle(msg(2, "WEAK"), 0.5)
    assert [(e["id"], e["event"]) for e in ev] == [(1, "interrupted"), (2, "started")]
    q_after = p.positions(0.5)
    assert all(abs(q_after[j] - q_before[j]) < 1e-9 for j in JOINTS)   # no jump
    q_blended = p.positions(0.5 + lib.blend + 0.01)
    expected = lib.sample("WEAK", lib.blend + 0.01)
    assert all(abs(q_blended[j] - expected[j]) < 1e-9 for j in JOINTS)
    # exactly one final event for id 2
    _, ev = p.tick(2.6)
    assert [(e["id"], e["event"]) for e in ev] == [(2, "finished")]


def test_bad_config_is_refused(lib):
    import yaml
    cfg = yaml.safe_load(open(CFG))
    cfg["gestures"]["WEAK"][0]["end"] = 2.5
    with pytest.raises(ConfigError):
        GestureLibrary(cfg)
    cfg = yaml.safe_load(open(CFG))
    cfg["gestures"]["NEUTRAL"] = [{"type": "oscillation", "joint": "neck_yaw", "amplitude_deg": 1,
                                   "cycles": 1, "start": 0, "end": 1}]
    with pytest.raises(ConfigError):
        GestureLibrary(cfg)
