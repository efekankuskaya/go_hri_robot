#!/usr/bin/env bash
# Starts one study session: the robot (RViz + gesture_node) in the background,
# waits until the robot node is up, then the board. All arguments go to main.py:
#   ./go_session.sh --participant P001 --condition reactive --order A --scale 0.8
# The robot is stopped automatically when the board closes.
WS_DIR="${WS_DIR:-$HOME/ros2_ws}"
GO_HRI_DIR="${GO_HRI_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)}"   # this folder
ROS_DISTRO_NAME="${ROS_DISTRO_NAME:-lyrical}"                               # ROS 2 used in the study
source "/opt/ros/$ROS_DISTRO_NAME/setup.bash"
source "$WS_DIR/install/setup.bash"
ros2 launch go_hri_robot avatar.launch.py place_window:=false &
ROBOT_PID=$!
trap 'kill -INT $ROBOT_PID 2>/dev/null; wait $ROBOT_PID 2>/dev/null' EXIT
for i in $(seq 1 40); do                      # wait up to 20 s for the robot node
    if ros2 node list 2>/dev/null | grep -q "/go_hri_robot"; then break; fi
    sleep 0.5
done
sleep 1
cd "$GO_HRI_DIR" && python3 main.py "$@"
