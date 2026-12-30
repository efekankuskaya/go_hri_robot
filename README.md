# go_hri_robot: virtual robot avatar for the Go HRI study

Code of the AID 466 project *"How Nonverbal Robot Gestures Shape
Human–Robot Relationships in a Go Game"*.

| Part | Folder | Author |
|---|---|---|
| Robot avatar (URDF), gestures, ROS 2 `gesture_node` (this README) | repository root | Efekan Kuşkaya |
| Go board application, KataGo analysis, logging, statistical analysis | `go_hri_board/` (see its README) | Doğan Ergezen |

The robot package implements `ROBOT_AVATAR_SPEC.md`.

* **Avatar:** `urdf/avatar.urdf`, a simple robot made only of URDF primitives
  (boxes, cylinders, spheres): torso, neck, head with eyes, right arm, and a hand
  with thumb, index finger and middle/ring/pinky fingers. No external 3D assets, so no
  third-party licence is needed.
* **Gesture node:** `go_hri_robot/gesture_node.py` subscribes to `/go_hri/feedback`,
  plays the animation for the `command` field (never `category`), publishes
  `/joint_states` at 60 Hz and reports `started` / `finished` / `interrupted` /
  `rejected` on `/go_hri/robot_event`.
* **All gesture values** (angles, cycles, timings, neutral pose, board side) are in
  `config/gestures.yaml`, together with a `version` field. The node logs the version and
  SHA-256 of this file when it starts, and refuses to start if a gesture does not return
  to neutral within `duration_s`.

| Command | Motion (default values, to calibrate) |
|---|---|
| `STRONG` | 2 nods (head pitch 13°) + right hand raised next to the head with the OK sign (ring held ≈ 1.0 s) |
| `INTERMEDIATE` | head tilt (roll 11°) + head (18°) and eyes (15°) turned toward the board |
| `WEAK` | small horizontal head shake (yaw ±11°, 2 cycles) |
| `NEUTRAL` | no movement for 2.0 s |

Every gesture is back in the neutral pose at 1.95 s; `finished` is published at 2.0 s.
Between commands the robot is completely still (no idle motion), identical in both groups.

## Requirements

Ubuntu 24.04 with ROS 2 **Jazzy** (`ros-jazzy-desktop`), for example in WSL2 on Windows.
Do not use a conda Python (`conda deactivate`).

## Build

```bash
mkdir -p ~/ros2_ws/src
cp -r go_hri_robot ~/ros2_ws/src/   # the whole repository folder; colcon ignores go_hri_board/
cd ~/ros2_ws
source /opt/ros/jazzy/setup.bash
colcon build --symlink-install
source install/setup.bash
```

## Run

```bash
ros2 launch go_hri_robot avatar.launch.py
```

Launch arguments: `rviz:=false`, `config_file:=/path/to/gestures.yaml`,
`rviz_config:=/path/to/avatar.rviz`.

Do not start `joint_state_publisher(_gui)` at the same time: it would also publish `/joint_states`.

## Test without the board

In a second terminal (after `source ~/ros2_ws/install/setup.bash`):

```bash
ros2 run go_hri_robot test_commands send STRONG     # one command (INTERMEDIATE, WEAK, NEUTRAL, HELLO ...)
ros2 run go_hri_robot test_commands demo            # STRONG -> NEUTRAL -> WEAK -> INTERMEDIATE, 3 s apart
ros2 run go_hri_robot test_commands check           # automatic checks of spec §7
ros2 run go_hri_robot test_commands check --stress 100
```

`check` verifies: one `started` + one `finished` per command, latency < 100 ms,
`finished` 2.0 s ± 50 ms after `started`, `NEUTRAL` with `category: WEAK`
accepted as `NEUTRAL`, `rejected` for an unknown command, a missing `command` and invalid
JSON, and `interrupted` → `started` for two commands 0.5 s apart. The visual checks
(smoothness, size, no movement in `NEUTRAL`) still have to be done by looking at RViz.

Unit tests of the animation logic (no ROS needed):

```bash
cd go_hri_robot && python3 -m pytest test/
```

## Integration with the board

Terminal 1: `ros2 launch go_hri_robot avatar.launch.py`.
Terminal 2: `cd go_hri_board && python3 main.py --participant TEST_E1 --condition reactive --order A --scale 0.8`
(the study sessions used `--scale 0.8`, so that the board on the left and RViz on the right fit side by side)
(see spec §7.1 for the log checks).

## Notes and decisions

* **Board side.** `board_side: left` in `gestures.yaml`. The RViz camera faces the robot,
  so the screen's left side is the robot's own right side (negative yaw). Values marked
  `toward_board: true` follow this setting automatically.
* **`rejected` events.** A rejected command produces only `rejected` (no `started`), because
  no animation was started. The board then also logs `robot_no_response` for it, which is
  correct for an invalid command. (The board never sends invalid commands during a session.)
* **Freezing.** After calibration with Dogan: raise `version`, set `frozen: true`, commit, and
  do not change `gestures.yaml`, `avatar.urdf` or `avatar.rviz` during the main study.
* **RViz view.** `rviz/avatar.rviz` hides the side panels and the grid and fixes the camera.
  Do not click or drag inside the RViz window during a session (the camera would move).
  Reload the configuration (restart the launch file) before each session.
* **RViz window position.** WSLg ignores the window position stored in `rviz/avatar.rviz`
  (the window opened at a different X every time). The launch file therefore also starts
  `place_rviz_window`, which moves the RViz window to the `Window Geometry` values of the
  config (X, Y = frame top-left; Width, Height = client size) and checks the result
  (`[place_rviz_window] placed: ...` in the terminal). It only reads the config.
  Disable with `place_window:=false`. To change the position, edit `Window Geometry` in
  `rviz/avatar.rviz`.
