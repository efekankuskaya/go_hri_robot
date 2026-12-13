"""
go_hri_robot gesture node.

Subscribes  /go_hri/feedback     (std_msgs/String, JSON)  board -> robot
Publishes   /go_hri/robot_event  (std_msgs/String, JSON)  robot -> board
Publishes   /joint_states        (sensor_msgs/JointState) -> robot_state_publisher -> RViz

The animation is chosen ONLY from the "command" field (spec §3).
All gesture values come from config/gestures.yaml (parameter: config_file).
"""

import json
import os
import time

import rclpy
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node
from rclpy.qos import HistoryPolicy, QoSProfile, ReliabilityPolicy
from sensor_msgs.msg import JointState
from std_msgs.msg import String

from go_hri_robot.animations import JOINTS, ConfigError, GestureLibrary, Player

FEEDBACK_TOPIC = "/go_hri/feedback"
EVENT_TOPIC = "/go_hri/robot_event"


def default_config_path():
    try:
        from ament_index_python.packages import get_package_share_directory
        return os.path.join(get_package_share_directory("go_hri_robot"), "config", "gestures.yaml")
    except Exception:
        return os.path.join(os.path.dirname(__file__), "..", "config", "gestures.yaml")


class GestureNode(Node):
    def __init__(self):
        super().__init__("go_hri_robot")
        path = self.declare_parameter("config_file", default_config_path()).value
        try:
            self.lib = GestureLibrary.from_file(path)
        except (OSError, ConfigError) as e:
            raise SystemExit(f"[go_hri_robot] cannot load gesture config {path}: {e}")
        self.player = Player(self.lib)

        qos = QoSProfile(reliability=ReliabilityPolicy.RELIABLE,
                         history=HistoryPolicy.KEEP_LAST, depth=10)
        self.event_pub = self.create_publisher(String, EVENT_TOPIC, qos)
        self.joint_pub = self.create_publisher(JointState, "/joint_states", 10)
        self.create_subscription(String, FEEDBACK_TOPIC, self.on_feedback, qos)
        self.create_timer(1.0 / self.lib.rate_hz, self.on_timer)

        self.get_logger().info(
            f"gestures.yaml version={self.lib.version} frozen={self.lib.frozen} "
            f"sha256={self.lib.sha256[:12]} board_side={self.lib.board_side} "
            f"rate={self.lib.rate_hz:g} Hz duration={self.lib.duration:g} s file={path}")
        if not self.lib.frozen:
            self.get_logger().warn("gestures.yaml is not frozen yet (calibration mode).")
        self.publish_joints(self.player.positions(time.monotonic()))

    # -- callbacks ----------------------------------------------------------
    def on_feedback(self, msg):
        now = time.monotonic()
        events = self.player.handle(msg.data, now)
        if any(e["event"] == "started" for e in events):
            # first joint state of the new animation BEFORE 'started' (spec §3.2)
            self.publish_joints(self.player.positions(now))
        for e in events:
            self.publish_event(e)

    def on_timer(self):
        q, events = self.player.tick(time.monotonic())
        self.publish_joints(q)
        for e in events:
            self.publish_event(e)

    # -- publishing ---------------------------------------------------------
    def publish_joints(self, q):
        js = JointState()
        js.header.stamp = self.get_clock().now().to_msg()
        js.name = list(JOINTS)
        js.position = [float(q[j]) for j in JOINTS]
        self.joint_pub.publish(js)

    def publish_event(self, e):
        e = dict(e)
        e["stamp"] = time.time()
        msg = String()
        msg.data = json.dumps(e, ensure_ascii=False)
        self.event_pub.publish(msg)
        text = f"id={e['id']} {e['command']} -> {e['event']}"
        if e["event"] == "rejected":
            self.get_logger().warn(f"{text} ({e.get('error')})")
        else:
            self.get_logger().info(text)


def main(args=None):
    rclpy.init(args=args)
    node = GestureNode()
    try:
        rclpy.spin(node)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == "__main__":
    main()
