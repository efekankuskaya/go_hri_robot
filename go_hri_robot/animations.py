"""
Gesture animations and command handling of the Go HRI robot avatar.

Pure Python (no ROS imports) so that it can be tested without ROS 2.
All values come from config/gestures.yaml; nothing is hard-coded here.

    lib = GestureLibrary.from_file("gestures.yaml")
    player = Player(lib)
    events = player.handle(raw_json_string, now)   # on every /go_hri/feedback message
    positions, events = player.tick(now)           # at rate_hz

`now` is a monotonic time in seconds. Events are dicts without "stamp"; the
ROS node adds the Unix time stamp when it publishes them.
"""

import hashlib
import json
import math

import yaml

# Joints driven by the node (mimic joints in the URDF follow automatically).
JOINTS = [
    "neck_yaw", "neck_pitch", "head_roll", "eyes_yaw",
    "r_shoulder_pitch", "r_shoulder_roll", "r_elbow",
    "r_wrist_roll", "r_wrist_pitch",
    "r_index", "r_fingers", "r_thumb",
]
COMMANDS = ("STRONG", "INTERMEDIATE", "WEAK", "NEUTRAL")
END_TOLERANCE_RAD = math.radians(0.05)


class ConfigError(ValueError):
    pass


def min_jerk(s):
    """Smooth 0 -> 1 step with zero velocity and acceleration at both ends."""
    s = min(1.0, max(0.0, s))
    return s * s * s * (10.0 + s * (-15.0 + 6.0 * s))


class Component:
    def add(self, q, t):
        raise NotImplementedError


class Pose(Component):
    def __init__(self, spec, neutral, board_sign):
        try:
            self.t_in = [float(x) for x in spec["in"]]
            self.t_out = [float(x) for x in spec["out"]]
            targets = spec["targets"]
        except (KeyError, TypeError, ValueError) as e:
            raise ConfigError(f"pose needs 'in', 'out' and 'targets': {e}")
        if not (self.t_in[0] < self.t_in[1] <= self.t_out[0] < self.t_out[1]):
            raise ConfigError(f"pose times must satisfy in0 < in1 <= out0 < out1: {spec}")
        self.targets = {}
        for joint, value in targets.items():
            _check_joint(joint)
            if isinstance(value, dict):
                deg = float(value["deg"]) * (board_sign if value.get("toward_board") else 1.0)
            else:
                deg = float(value)
            self.targets[joint] = math.radians(deg)
        self.neutral = neutral
        self.end = self.t_out[1]

    def weight(self, t):
        if t < self.t_in[1]:
            return min_jerk((t - self.t_in[0]) / (self.t_in[1] - self.t_in[0]))
        if t < self.t_out[0]:
            return 1.0
        return 1.0 - min_jerk((t - self.t_out[0]) / (self.t_out[1] - self.t_out[0]))

    def add(self, q, t):
        w = self.weight(t)
        if w <= 0.0:
            return
        for joint, target in self.targets.items():
            q[joint] += (target - self.neutral[joint]) * w


class Oscillation(Component):
    def __init__(self, spec):
        try:
            self.joint = spec["joint"]
            self.amp = math.radians(float(spec["amplitude_deg"]))
            self.cycles = float(spec["cycles"])
            self.start = float(spec["start"])
            self.end = float(spec["end"])
            self.shape = spec.get("shape", "two_sided")
        except (KeyError, TypeError, ValueError) as e:
            raise ConfigError(f"oscillation needs joint, amplitude_deg, cycles, start, end: {e}")
        _check_joint(self.joint)
        if self.shape not in ("one_sided", "two_sided"):
            raise ConfigError(f"unknown oscillation shape: {self.shape}")
        if not (self.end > self.start and self.cycles > 0):
            raise ConfigError(f"oscillation needs end > start and cycles > 0: {spec}")

    def offset(self, t):
        if t <= self.start or t >= self.end:
            return 0.0
        u = (t - self.start) / (self.end - self.start)
        phase = 2.0 * math.pi * self.cycles * u
        if self.shape == "one_sided":
            return self.amp * 0.5 * (1.0 - math.cos(phase))
        # two_sided: smooth envelope that reaches 1 at the first and last peak
        r = 1.0 / (4.0 * self.cycles)
        env = min(1.0, min_jerk(u / r), min_jerk((1.0 - u) / r))
        return self.amp * math.sin(phase) * env

    def add(self, q, t):
        q[self.joint] += self.offset(t)


def _check_joint(joint):
    if joint not in JOINTS:
        raise ConfigError(f"unknown joint '{joint}' (known: {', '.join(JOINTS)})")


class GestureLibrary:
    def __init__(self, cfg, source_text=""):
        try:
            self.version = str(cfg["version"])
            self.frozen = bool(cfg.get("frozen", False))
            self.rate_hz = float(cfg["rate_hz"])
            self.duration = float(cfg["duration_s"])
            self.blend = float(cfg["interrupt_blend_s"])
            board_side = cfg.get("board_side", "left")
            neutral_deg = cfg["neutral"]
            gestures = cfg["gestures"]
        except (KeyError, TypeError, ValueError) as e:
            raise ConfigError(f"missing or invalid top-level setting: {e}")
        if board_side not in ("left", "right"):
            raise ConfigError("board_side must be 'left' or 'right'")
        # Camera faces the robot: screen left = robot's right = negative yaw.
        self.board_sign = -1.0 if board_side == "left" else 1.0
        self.board_side = board_side
        if self.rate_hz < 50:
            raise ConfigError("rate_hz must be at least 50 (spec §4)")
        missing = [j for j in JOINTS if j not in neutral_deg]
        if missing:
            raise ConfigError(f"neutral pose is missing joints: {missing}")
        for j in neutral_deg:
            _check_joint(j)
        self.neutral = {j: math.radians(float(neutral_deg[j])) for j in JOINTS}

        if set(gestures) != set(COMMANDS):
            raise ConfigError(f"gestures must define exactly {COMMANDS}, got {sorted(gestures)}")
        self.gestures = {}
        for command, comps in gestures.items():
            built = []
            for spec in comps or []:
                kind = spec.get("type")
                if kind == "pose":
                    built.append(Pose(spec, self.neutral, self.board_sign))
                elif kind == "oscillation":
                    built.append(Oscillation(spec))
                else:
                    raise ConfigError(f"{command}: unknown component type {kind!r}")
                if built[-1].end > self.duration:
                    raise ConfigError(f"{command}: a component ends at {built[-1].end} s, "
                                      f"after duration_s = {self.duration} s")
            self.gestures[command] = built
        if self.gestures["NEUTRAL"]:
            raise ConfigError("NEUTRAL must have no components (no movement at all)")
        self.sha256 = hashlib.sha256(source_text.encode("utf-8")).hexdigest()
        self._check_returns_to_neutral()

    @classmethod
    def from_file(cls, path):
        with open(path, "r", encoding="utf-8") as f:
            text = f.read()
        return cls(yaml.safe_load(text), text)

    def _check_returns_to_neutral(self):
        for command in COMMANDS:
            q = self.sample(command, self.duration)
            for j in JOINTS:
                if abs(q[j] - self.neutral[j]) > END_TOLERANCE_RAD:
                    raise ConfigError(f"{command} does not return to neutral by "
                                      f"{self.duration} s (joint {j})")

    def sample(self, command, t):
        q = dict(self.neutral)
        for comp in self.gestures[command]:
            comp.add(q, t)
        return q


class Player:
    """Command state machine. Exactly one 'started' and one final event per accepted command."""

    def __init__(self, library):
        self.lib = library
        self.active = None            # dict(id, command, t0, blend_from)
        self.last_q = dict(library.neutral)

    # -- incoming command -------------------------------------------------
    def handle(self, raw, now):
        """Parse one /go_hri/feedback message. Returns the events to publish, in order.

        The caller must publish the joint state for `now` (positions(now))
        BEFORE it publishes the returned events, so that 'started' really
        follows the first joint state of the new animation.
        """
        try:
            msg = json.loads(raw)
        except (json.JSONDecodeError, TypeError) as e:
            return [self._event(None, None, "rejected", error=f"invalid JSON: {e}")]
        if not isinstance(msg, dict):
            return [self._event(None, None, "rejected", error="message is not a JSON object")]
        cmd_id = msg.get("id")
        command = msg.get("command")        # 'category' is NEVER used to choose the animation
        if command is None:
            return [self._event(cmd_id, None, "rejected", error="missing 'command' field")]
        if command not in self.lib.gestures:
            return [self._event(cmd_id, command, "rejected",
                                error=f"unknown command {command!r}")]
        events = []
        blend_from = None
        if self.active is not None:
            events.append(self._event(self.active["id"], self.active["command"], "interrupted"))
            blend_from = dict(self.last_q)
        self.active = {"id": cmd_id, "command": command, "t0": now, "blend_from": blend_from}
        events.append(self._event(cmd_id, command, "started"))
        return events

    # -- periodic update ----------------------------------------------------
    def tick(self, now):
        """Returns (joint positions, events). Call at rate_hz."""
        events = []
        if self.active is not None and now - self.active["t0"] >= self.lib.duration:
            events.append(self._event(self.active["id"], self.active["command"], "finished"))
            self.active = None
        return self.positions(now), events

    def positions(self, now):
        if self.active is None:
            q = dict(self.lib.neutral)
        else:
            t = now - self.active["t0"]
            q = self.lib.sample(self.active["command"], t)
            src = self.active["blend_from"]
            if src is not None and t < self.lib.blend:
                w = min_jerk(t / self.lib.blend)
                q = {j: src[j] + (q[j] - src[j]) * w for j in JOINTS}
        self.last_q = q
        return q

    @staticmethod
    def _event(cmd_id, command, event, **extra):
        e = {"id": cmd_id, "command": command, "event": event}
        e.update(extra)
        return e
