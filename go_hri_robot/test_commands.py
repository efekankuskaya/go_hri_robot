"""
Test tool for the robot side, without the Go board (spec §7).

    ros2 run go_hri_robot test_commands send STRONG     # one command (the "test button")
    ros2 run go_hri_robot test_commands demo            # nod_ok -> neutral -> shake -> tilt, 3 s apart
    ros2 run go_hri_robot test_commands check           # automatic acceptance checks (spec §7)
    ros2 run go_hri_robot test_commands check --stress 100

It publishes on /go_hri/feedback exactly like the board (node name go_hri_test)
and listens to /go_hri/robot_event.
"""

import argparse
import json
import random
import threading
import time

import rclpy
from rclpy.executors import SingleThreadedExecutor
from rclpy.qos import HistoryPolicy, QoSProfile, ReliabilityPolicy
from std_msgs.msg import String

FEEDBACK_TOPIC = "/go_hri/feedback"
EVENT_TOPIC = "/go_hri/robot_event"
COMMANDS = ["STRONG", "INTERMEDIATE", "WEAK", "NEUTRAL"]
FINAL = ("finished", "interrupted", "rejected")


class Tester:
    def __init__(self):
        rclpy.init()
        self.node = rclpy.create_node("go_hri_test")
        qos = QoSProfile(reliability=ReliabilityPolicy.RELIABLE,
                         history=HistoryPolicy.KEEP_LAST, depth=10)
        self.pub = self.node.create_publisher(String, FEEDBACK_TOPIC, qos)
        self.node.create_subscription(String, EVENT_TOPIC, self.on_event, qos)
        self.events = []
        self.lock = threading.Lock()
        self.next_id = int(time.time()) % 100000 * 100
        self.sent = {}
        self.exe = SingleThreadedExecutor()
        self.exe.add_node(self.node)
        self._stop = threading.Event()
        self._spin_thread = threading.Thread(target=self._spin, daemon=True)
        self._spin_thread.start()

    def _spin(self):
        # Short timeouts so close() can stop the thread and join it before rclpy shuts down
        # (shutting down while this thread was still inside the executor's wait aborted the
        # process with "terminate called without an active exception").
        while not self._stop.is_set() and rclpy.ok():
            self.exe.spin_once(timeout_sec=0.05)

    def on_event(self, msg):
        try:
            data = json.loads(msg.data)
        except json.JSONDecodeError:
            data = {"event": "?", "raw": msg.data}
        with self.lock:
            self.events.append(data)
        print(f"   <- {msg.data}")

    def wait_for_robot(self, timeout=10.0):
        end = time.time() + timeout
        while time.time() < end:
            if self.pub.get_subscription_count() > 0 and self.node.count_publishers(EVENT_TOPIC) > 0:
                time.sleep(0.5)          # let discovery settle
                return True
            time.sleep(0.1)
        return False

    def send_raw(self, data):
        msg = String()
        msg.data = data
        self.pub.publish(msg)

    def send(self, command, category=None):
        self.next_id += 1
        payload = {"id": self.next_id, "command": command, "category": category or command,
                   "condition": "reactive" if command != "NEUTRAL" else "neutral", "phase": "main",
                   "trial": "test", "move": "E5", "stamp": time.time()}
        self.sent[self.next_id] = payload
        print(f"-> {json.dumps(payload)}")
        self.send_raw(json.dumps(payload))
        return self.next_id

    def events_for(self, cmd_id):
        with self.lock:
            return [e for e in self.events if e.get("id") == cmd_id]

    def close(self):
        self._stop.set()
        self._spin_thread.join(timeout=2.0)
        self.exe.shutdown()
        self.node.destroy_node()
        rclpy.shutdown()


class Report:
    def __init__(self):
        self.rows = []

    def check(self, name, ok, detail=""):
        self.rows.append((name, ok, detail))
        print(f"   [{'PASS' if ok else 'FAIL'}] {name} {detail}")

    def summary(self):
        print("\n==== SUMMARY ====")
        for name, ok, detail in self.rows:
            print(f"[{'PASS' if ok else 'FAIL'}] {name} {detail}")
        n_fail = sum(1 for _, ok, _ in self.rows if not ok)
        print(f"{len(self.rows) - n_fail}/{len(self.rows)} checks passed")
        return n_fail == 0


def timing(t, cmd_id):
    ev = t.events_for(cmd_id)
    started = [e for e in ev if e["event"] == "started"]
    final = [e for e in ev if e["event"] in FINAL]
    lat = (started[0]["stamp"] - t.sent[cmd_id]["stamp"]) * 1000 if started else None
    dur = (final[0]["stamp"] - started[0]["stamp"]) if (started and final) else None
    return started, final, lat, dur


def check_normal(t, rep, command, category=None):
    cmd_id = t.send(command, category)
    time.sleep(3.0)
    started, final, lat, dur = timing(t, cmd_id)
    label = f"{command}" + (f" (category={category})" if category else "")
    rep.check(f"{label}: one started + one finished",
              len(started) == 1 and len(final) == 1 and final[0]["event"] == "finished",
              f"events={[e['event'] for e in t.events_for(cmd_id)]}")
    if lat is not None:
        rep.check(f"{label}: latency < 100 ms", lat < 100, f"({lat:.1f} ms)")
    if dur is not None:
        rep.check(f"{label}: finished 2.0 s +/- 50 ms after started", abs(dur - 2.0) <= 0.05, f"({dur:.3f} s)")


def run_check(t, stress):
    rep = Report()
    print("\n== 1. The four commands ==")
    for c in COMMANDS:
        check_normal(t, rep, c)
    print("\n== 2. NEUTRAL with category WEAK (must NOT move: watch RViz) ==")
    check_normal(t, rep, "NEUTRAL", category="WEAK")

    print("\n== 3. Invalid messages ==")
    before = len(t.events)
    cmd_id = t.send("HELLO")
    t.send_raw(json.dumps({"id": 999999991, "category": "STRONG"}))
    t.send_raw("this is not json")
    time.sleep(1.0)
    rep.check("unknown command HELLO -> rejected",
              [e["event"] for e in t.events_for(cmd_id)] == ["rejected"])
    rep.check("missing command field -> rejected",
              [e["event"] for e in t.events_for(999999991)] == ["rejected"])
    with t.lock:
        new = t.events[before:]
    rep.check("invalid JSON -> rejected", any(e.get("id") is None and e["event"] == "rejected" for e in new))

    print("\n== 4. Two commands 0.5 s apart ==")
    a = t.send("STRONG")
    time.sleep(0.5)
    b = t.send("WEAK")
    time.sleep(3.0)
    ea, eb = [e["event"] for e in t.events_for(a)], [e["event"] for e in t.events_for(b)]
    rep.check("first -> started, interrupted", ea == ["started", "interrupted"], f"{ea}")
    rep.check("second -> started, finished", eb == ["started", "finished"], f"{eb}")

    if stress:
        print(f"\n== 5. {stress} random commands, 3 s apart (about {stress * 3 // 60 + 1} min) ==")
        ids = []
        for i in range(stress):
            ids.append(t.send(random.choice(COMMANDS)))
            time.sleep(3.0)
        time.sleep(0.5)
        bad, lats, durs = [], [], []
        for cmd_id in ids:
            started, final, lat, dur = timing(t, cmd_id)
            if not (len(started) == 1 and len(final) == 1 and final[0]["event"] == "finished"):
                bad.append(cmd_id)
            if lat is not None:
                lats.append(lat)
            if dur is not None:
                durs.append((cmd_id, dur))
        rep.check("stress: every id has one started + one finished", not bad, f"(bad ids: {bad[:5]})")
        if lats:
            rep.check("stress: every latency < 100 ms", max(lats) < 100,
                      f"(max {max(lats):.1f} ms, mean {sum(lats) / len(lats):.1f} ms)")
        if durs:
            # Event stamps are wall-clock time: a clock step (e.g. WSL time sync) shows up here.
            off = [(i, round(d, 3)) for i, d in durs if abs(d - 2.0) > 0.05]
            ds = [d for _, d in durs]
            rep.check("stress: every finished 2.0 s +/- 50 ms after started", not off,
                      f"(min {min(ds):.3f} s, max {max(ds):.3f} s; outside: {off[:5]})")
    return rep.summary()


def main():
    parser = argparse.ArgumentParser(description="Go HRI robot test tool")
    sub = parser.add_subparsers(dest="mode", required=True)
    s = sub.add_parser("send", help="send one command")
    s.add_argument("command", help="STRONG | INTERMEDIATE | WEAK | NEUTRAL (anything else tests 'rejected')")
    d = sub.add_parser("demo", help="STRONG -> NEUTRAL -> WEAK -> INTERMEDIATE, 3 s apart")
    d.add_argument("--repeat", type=int, default=1)
    c = sub.add_parser("check", help="automatic acceptance checks")
    c.add_argument("--stress", type=int, default=0, help="also send N random commands 3 s apart")
    args = parser.parse_args()

    t = Tester()
    try:
        if not t.wait_for_robot():
            print("The robot node is not running (no subscriber on /go_hri/feedback). "
                  "Start it first: ros2 launch go_hri_robot avatar.launch.py")
            return 1
        if args.mode == "send":
            t.send(args.command)
            time.sleep(2.5)
        elif args.mode == "demo":
            for _ in range(args.repeat):
                for cmd in ["STRONG", "NEUTRAL", "WEAK", "INTERMEDIATE"]:
                    print(f"\n{cmd}")
                    t.send(cmd)
                    time.sleep(3.0)
        else:
            return 0 if run_check(t, args.stress) else 1
        return 0
    finally:
        t.close()


if __name__ == "__main__":
    raise SystemExit(main())
