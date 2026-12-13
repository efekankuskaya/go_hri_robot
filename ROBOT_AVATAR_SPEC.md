# Robot Avatar Specification (ROS 2)

**Project:** How Nonverbal Robot Gestures Shape Human–Robot Relationships in a Go Game (AID 466 HRI term project)
**Owner of this part:** Efekan Kuskaya. The complete robot side: 3D avatar, gestures, ROS 2 robot node.
**Owner of the board side:** Dogan Ergezen. Go board (pygame), cached KataGo results, move classification, experiment flow, logging, testing.

This document is written so that a developer **or an AI coding assistant** can implement the robot side without further context. Everything marked **MUST** is required by the study protocol (the project proposal). Everything marked **TO DECIDE** has not been decided yet and must be agreed with Dogan before it is implemented.

---

## 0. Instructions for an AI coding assistant

Read this whole document first. **Before writing any code, ask the user (Efekan) these questions and wait for the answers.** Do not assume defaults for them:

1. Which Ubuntu version and which ROS 2 distribution (Humble or Jazzy) are installed? Is ROS 2 already installed and working (`ros2 topic list` runs)?
2. Is the computer x86-64 or ARM64? Does it have a graphics card (RViz performance)?
3. Does conda or another Python environment run in the terminal? (`rclpy` needs the system Python of the ROS 2 installation.)
4. The open decisions in §9: screen layout (where the board and the robot appear), idle motion or a completely still robot. If they are not decided yet, tell the user to agree them with Dogan, and keep them configurable in `config/gestures.yaml` meanwhile.
5. What should the avatar look like (simple geometric shapes in the URDF, or an existing 3D model with a licence)?
6. Should you create the whole package at once, or step by step (first the URDF in RViz, then one gesture, then the rest)? Step by step is recommended.

Rules while implementing:
- Follow the interface contract in §3 **exactly** (topic names, JSON fields, event names). The board application already uses it and cannot be changed by you.
- Never choose the animation from `category`; use only `command`.
- You cannot see the RViz window. After each gesture, ask the user to run it and describe or film what he sees: is it smooth, is it the right size, does it cover the board? Adjust only from that feedback.
- Keep every gesture value (angles, cycles, durations) in `config/gestures.yaml`, never hard-coded.
- When something in this document is unclear or seems contradictory, ask the user instead of guessing.

---

## 1. Context (what the study needs from the robot)

- A participant sees a 9×9 Go position on a laptop screen and selects **one move**. Next to the board, a **virtual 3D robot** (an animated avatar) acts as a "Go practice companion". Each participant does 2 practice positions and 12 main positions.
- After the move, the board shows a move-quality label (strong / intermediate / weak) and, at the same moment, sends one command to the robot. The robot reacts **without speaking**. The feedback window lasts **2 seconds**.
- Two experimental groups (between-subjects):
  - **Reactive group:** the robot performs a gesture that matches the move quality.
  - **Neutral group:** the robot stays in its neutral pose for the same 2 seconds.
- Practice positions always use the neutral behaviour.
- The study measures how warm, supportive and trustworthy the robot seems (RoSAS questionnaire). That makes **the robot's appearance and timing part of the experiment**: they must be identical and reproducible for every participant.

**The robot never decides anything.** The board decides the command (including `NEUTRAL` for the neutral group and practice), and the robot only plays it. The robot node needs no group setting.

There is **no Help button and no pointing gesture** in the study.

---

## 2. System architecture

```
┌────────────────────────────────┐
│ go_hri_board node  (Dogan)     │  pygame board + cached KataGo results
│ decides the command per move   │
└───────┬───────────────▲────────┘
        │ /go_hri/feedback (std_msgs/String, JSON)
        ▼               │ /go_hri/robot_event (std_msgs/String, JSON)
┌───────────────────────┴────────┐
│ go_hri_robot gesture node      │  (Efekan)
│ plays animations               │
└───────┬────────────────────────┘
        │ /joint_states (sensor_msgs/JointState)
        ▼
┌────────────────────────────────┐
│ robot_state_publisher + RViz 2 │  shows the URDF avatar
└────────────────────────────────┘
```

- **ROS 2** (MUST). Use the same distribution on every machine: **Humble** (Ubuntu 22.04) or **Jazzy** (Ubuntu 24.04). **TO DECIDE:** which one.
- The board node and the robot node run on the **same Ubuntu laptop** during sessions. KataGo is not needed at session time.
- Avatar (recommended standard ROS approach; no physical robot is used): a **URDF/xacro** model shown in **RViz 2**, animated by publishing `sensor_msgs/JointState` on `/joint_states`.
- No speech, no sound, no camera (MUST).

---

## 3. Interface contract

Both topics use `std_msgs/msg/String`, whose `data` field contains **one JSON object**. QoS for both: **reliable, keep last, depth 10**. The board node is called `go_hri_board`.

### 3.1 `/go_hri/feedback`: board → robot (exactly one message per participant move)

```json
{"id": 17, "command": "STRONG", "category": "STRONG", "condition": "reactive",
 "phase": "main", "trial": "problem_03.sgf", "move": "E4", "stamp": 1765300000.123}
```

| Field | Type | Meaning |
|-------|------|---------|
| `id` | int | Unique, increasing message id. Copy it into every `robot_event` you publish for this command. |
| `command` | string | **What the robot must play:** `STRONG`, `INTERMEDIATE`, `WEAK` or `NEUTRAL`. **The only field used to choose the animation.** |
| `category` | string | The real move quality. For logging only. **Never use it to choose the animation** (in the neutral group it differs from `command`). |
| `condition` | string | `reactive` or `neutral`. For logging only. |
| `phase` | string | `practice` or `main`. For logging only. |
| `trial` | string | Position file name. |
| `move` | string | Participant move, e.g. `E4`. |
| `stamp` | float | Board time (Unix time, seconds) when the command was sent. |

### 3.2 `/go_hri/robot_event`: robot → board (for the experiment log)

```json
{"id": 17, "command": "STRONG", "event": "started", "stamp": 1765300000.140}
```

`event` is one of:
- `started`: the animation started (its first joint state was published). For `NEUTRAL`, publish it when the neutral hold starts.
- `finished`: the robot is back in the neutral pose (for `NEUTRAL`: the 2.0 s hold has ended).
- `interrupted`: a newer command replaced this one before it finished.
- `rejected`: the command was unknown or the JSON was invalid. Add an `"error"` field with the reason.

`stamp` is the robot's Unix time (`time.time()`) when the event happened. Board and robot run on the same computer, so the clocks are the same.

The board logs a warning when `started` does not arrive within **500 ms**. The protocol requires proof in the logs that the correct animation (or the neutral state) appeared in each trial (success criterion: ≥ 95 % of trials). **Every** command must therefore produce exactly one `started` event and then exactly one `finished`, `interrupted` or `rejected` event.

---

## 4. Gestures (MUST, from the proposal)

| Command | Behaviour | Total duration |
|---------|-----------|----------------|
| `STRONG` | Brief **nod** + **OK hand sign** with the right hand (thumb and index finger form a circle, other fingers extended) | 2.0 s |
| `INTERMEDIATE` | Slight **head tilt** (roll) + **gaze toward the board** | 2.0 s |
| `WEAK` | Small **horizontal head shake**, then return to neutral | 2.0 s |
| `NEUTRAL` | Hold the neutral pose: **no movement at all** | 2.0 s |

Requirements for all commands:
- **2.0 s includes the return to neutral.** `finished` must come at 2.0 s ± 50 ms after `started`.
- Start within **100 ms** of receiving the message. The board measures this latency from your `started` stamp.
- **Small, friendly, never exaggerated:** the weak-move reaction must be brief and non-insulting (ethics section of the proposal).
- Gestures must **never cover the Go board** on the screen.
- Use smooth motion (ease-in/ease-out, e.g. minimum-jerk or cosine interpolation). Publish `/joint_states` at **≥ 50 Hz**.
- **Starting values to calibrate together with Dogan:**
  - nod: head pitch 12–15°, 2 cycles
  - shake: head yaw ±10–12°, 2 cycles
  - tilt: head roll 10–12°, plus head/eye yaw toward the board
  - OK sign: hold about 1.0 s inside the 2.0 s window
- After calibration, store every value in **`config/gestures.yaml`** with a `version` field and **freeze** it before the main study (the proposal requires frozen animation files, durations and mappings). Log the version when the node starts.

**Idle behaviour:** between commands the robot holds the neutral pose. If any idle motion is added (blinking, breathing), it must be **identical in both groups**, independent of the game, and must also run during `NEUTRAL`. **TO DECIDE:** idle motion or a completely still robot.

**Overlapping commands:** normally they cannot overlap, because the board waits 2.0 s + 1.0 s between commands. If it happens anyway, the newest command wins: blend quickly (≤ 150 ms) to its start, publish `interrupted` for the old one and `started` for the new one.

---

## 5. Avatar model (URDF)

The proposal requires a head, a neck, a right arm and a hand (rig supporting nodding, head shaking, head tilting, gaze shifts and an OK hand sign). Minimum joint set (names are suggestions; keep them stable once chosen):

| Joint | Type | Used for |
|-------|------|----------|
| `neck_yaw` | revolute | shake, gaze toward the board |
| `neck_pitch` | revolute | nod |
| `head_roll` | revolute | tilt |
| `eyes_yaw` (optional) | revolute | gaze |
| `r_shoulder_pitch`, `r_shoulder_yaw`, `r_elbow` | revolute | raising the hand for the OK sign |
| `r_wrist_pitch` | revolute | hand orientation |
| `r_thumb`, `r_index`, `r_fingers` (middle/ring/pinky together) | revolute | OK sign |

- Friendly, simple appearance. **The same** colours, lighting, RViz camera viewpoint and background in both groups (MUST).
- Save the RViz configuration (`rviz/avatar.rviz`) so that the camera is identical in every session. Hide RViz panels and grids that would distract the participant.
- The board is on one side of the screen and the robot on the other: "gaze toward the board" means turning the head toward that side. **TO DECIDE:** screen layout (which side the board is on, window sizes) and how to show RViz without its tool panels.
- If any external 3D assets are used, keep their **licences** in the repository (a deliverable in the proposal).

---

## 6. ROS 2 package layout (suggested)

```
go_hri_robot/                 (ament_python package)
  package.xml
  setup.py
  go_hri_robot/
    gesture_node.py           subscribes /go_hri/feedback;
                              publishes /joint_states and /go_hri/robot_event
    animations.py             keyframes and interpolation, read from config
  urdf/avatar.urdf.xacro
  config/gestures.yaml        frozen gesture parameters (with version)
  rviz/avatar.rviz            fixed camera and scene
  launch/avatar.launch.py     robot_state_publisher + rviz2 + gesture_node
  README.md                   install and run instructions
```

Do **not** run `joint_state_publisher_gui` together with the gesture node: both publish `/joint_states` and would conflict.

Start the robot side:

```bash
ros2 launch go_hri_robot avatar.launch.py
```

---

## 7. Testing without the board

Run these from the ROS 2 command line:

```bash
ros2 topic pub --once /go_hri/feedback std_msgs/msg/String "{data: '{\"id\": 1, \"command\": \"STRONG\", \"category\": \"STRONG\", \"condition\": \"reactive\", \"phase\": \"main\", \"trial\": \"test\", \"move\": \"E5\", \"stamp\": 0}'}"
```

```bash
ros2 topic echo /go_hri/robot_event
```

Use three terminals: (1) `ros2 launch go_hri_robot avatar.launch.py`, (2) `ros2 topic echo /go_hri/robot_event`, (3) the `ros2 topic pub` command above, repeated with `INTERMEDIATE`, `WEAK`, `NEUTRAL` and an invalid command such as `HELLO`.

### 7.1 Integration test with the board application

KataGo is **not** needed: the board reads the frozen `cache/evaluations.json` from the repository.

One-time setup:

```bash
gh repo clone doganergezen33-alt/GO_HRI
```

```bash
sudo apt install python3-pygame
```

If conda is installed, run `conda deactivate` in every terminal first (conda's Python breaks `rclpy`).

Terminal 1, the robot:

```bash
source /opt/ros/jazzy/setup.bash
```

```bash
ros2 launch go_hri_robot avatar.launch.py
```

Terminal 2, the board (ROS 2 backend, no `--robot print`):

```bash
source /opt/ros/jazzy/setup.bash
```

```bash
cd GO_HRI
```

```bash
python3 main.py --participant TEST_E1 --condition reactive --order A
```

Press Space and play some positions: the robot must move at the same moment the label appears. Repeat with `--participant TEST_E2 --condition neutral --order B`: the label appears, but the robot must not move.

Check `logs/TEST_E1_*_trials.csv`:
- `robot_final_event` is `finished` in every row
- `robot_latency_ms` is below 100
- `command` equals `category` in the reactive session and is always `NEUTRAL` in the neutral session

If the board terminal prints `WARNING: the robot did not confirm command ...`, the robot did not publish `started` within 500 ms.

Troubleshooting:
- `ros2 topic list` must show `/go_hri/feedback` and `/go_hri/robot_event`.
- `ros2 topic echo /go_hri/feedback` shows what the board sends.
- Test IDs must start with `TEST` so that rehearsal logs are never mixed with study data.

The board application also has a mode without ROS: `--robot print` prints the commands on the terminal instead.

Acceptance checklist (to be passed before the protocol is frozen):
- [ ] `STRONG`, `INTERMEDIATE`, `WEAK` play the correct motion; `finished` comes at 2.0 s ± 50 ms after `started`.
- [ ] `NEUTRAL` produces no visible motion and still gives `started` and `finished` (2.0 s).
- [ ] The choice of animation depends only on `command`; a message with `"command": "NEUTRAL", "category": "WEAK"` gives no motion.
- [ ] An unknown command (for example `"HELLO"`), a missing `command` field and invalid JSON give `rejected` and do not crash the node.
- [ ] Two commands sent 0.5 s apart give `interrupted` for the first and `started` for the second, with a smooth transition.
- [ ] 100 random commands sent 3 s apart: every `id` has exactly one `started` and one final event, and every latency is under 100 ms.
- [ ] The gestures never cover the board.
- [ ] Same appearance, camera and idle behaviour in reactive and neutral sessions.
- [ ] A complete session with the board application (2 practice + 12 main positions, both conditions): the board's `*_trials.csv` shows `finished` for every trial.

---

## 8. What the board side (Dogan) provides

- Publishes `/go_hri/feedback` exactly as in §3 (node `go_hri_board`).
- Sends `NEUTRAL` in the neutral group and in all practice trials.
- Waits 2.0 s (feedback window) plus 1.0 s (pause) between positions, so commands come at least 3 s apart.
- Logs every `/go_hri/robot_event` message and the robot latency per trial.
- Shows the same Turkish move-quality label in both groups at the moment the command is sent.

## 9. Open decisions (agree before implementation)

1. ROS 2 distribution: Humble or Jazzy.
2. Screen layout: where the board window and the RViz window are, and their sizes.
3. Idle motion or a completely still robot (§4).
4. Final gesture amplitudes after the calibration session (§4).
