# Go HRI Study Application

Complete code of the AID 466 HRI term project *"How Nonverbal Robot Gestures
Shape Human–Robot Relationships in a Go Game"*.

| Part | Folder | Author |
|------|--------|--------|
| Robot avatar (URDF), gestures, ROS 2 `gesture_node` | repository root (see `README.md` there) | Efekan Kuşkaya |
| Go board application, KataGo analysis, logging | `go_hri_board/` (this folder) | Doğan Ergezen |
| Statistical analysis | `go_hri_board/analysis/` | Doğan Ergezen |

A participant sees a 9×9 Go position, selects **one legal move**, and gets
a two-second feedback window. During this window a Turkish move-quality
label is shown on the screen and a command is sent to the robot avatar over
**ROS 2**:

| Move quality (score loss) | Label on screen | Robot command: reactive group | Robot command: neutral group |
|---------------------------|-----------------|-------------------------------|------------------------------|
| strong (≤ 1.0 point)      | Güçlü hamle     | `STRONG`                      | `NEUTRAL`                    |
| intermediate              | Orta hamle      | `INTERMEDIATE`                | `NEUTRAL`                    |
| weak (≥ 3.0 points)       | Zayıf hamle     | `WEAK`                        | `NEUTRAL`                    |

Practice positions always send `NEUTRAL`. Both groups see the same positions,
the same labels and the same timing; the only difference is the robot command.

Move quality comes from KataGo results that are **computed once in advance**
(`precompute.py`) and stored in `cache/evaluations.json`. KataGo does not run
during sessions, so every participant gets identical classifications and timing.

## 1. Prepare the positions

* Main positions: `sgf/*.sgf`. `problem_01` … `problem_12` are the 12 positions
  used in the study; `sgf/practice/` holds the 2 practice positions.
* Practice positions: `sgf/practice/*.sgf` (2 for the study).
* Each SGF needs `SZ[9]`, the stones (`AB[..]` / `AW[..]`) and the player to
  move (`PL[B]` or `PL[W]`). Main-line moves (`;B[..];W[..]`) are also accepted.
* Rules are always Japanese with komi 6.5; the komi in the SGF file is ignored.

**Position orders** (counterbalancing): order A is alphabetical and order B is
its reverse. To use other fixed orders, list the file names in `ORDER_A` /
`ORDER_B` in `config.py`.

## 2. Precompute the KataGo results (once, on any computer with KataGo)

Install KataGo and a network (on macOS: `brew install katago`, which also
installs `kata1-b18c384nbt-…bin.gz` in `$(brew --prefix)/share/katago`).
Copy the network to `katago/model.bin.gz`, or pass it with `--model`.

```bash
pip3 install pygame
```

```bash
python3 precompute.py --visits 500
```

For every position the script evaluates **every legal move** and prints how many
moves are strong / intermediate / weak. Use this output to calibrate the thresholds in
`config.py` (`STRONG_MAX_SCORE_LOSS`, `WEAK_MIN_SCORE_LOSS`) and to replace
ambiguous positions. Then **freeze** `config.py`, `sgf/` and
`cache/evaluations.json`. The cache stores the KataGo version, model SHA-256,
config checksum, visits, rules and komi.

`katago/analysis.cfg` turns off KataGo's randomisation and uses one search
thread per position so that the results are reproducible. If an SGF file
changes after precomputing, the application refuses to start until
`precompute.py` is run again.

## 3. Run a session (Ubuntu with ROS 2)

The study sessions were started with one script, which launches the robot
(RViz and `gesture_node`) in the background, waits until the robot node is up, starts
the board and stops the robot again when the board closes:

```bash
./go_session.sh --participant P001 --condition reactive --order A --scale 0.8
```

`--scale 0.8` makes the board and the robot fit side by side. The script expects the
robot package built in `~/ros2_ws` (`WS_DIR`) and sources ROS 2 from `/opt/ros/lyrical`
(set `ROS_DISTRO_NAME=jazzy` for another distribution).

Without the script, in two terminals:

```bash
source /opt/ros/lyrical/setup.bash && source ~/ros2_ws/install/setup.bash
ros2 launch go_hri_robot avatar.launch.py
```

```bash
source /opt/ros/lyrical/setup.bash
python3 main.py --participant P001 --condition reactive --order A --scale 0.8
```

* `--condition reactive | neutral` and `--order A | B` come from the saved
  allocation schedule.
* The participant ID must not contain names (letters, digits, `-`, `_`).
* `--robot print` prints the commands on the terminal instead of ROS 2. Use it for
  testing on a computer without ROS (e.g. macOS).
* `--no-practice` skips the practice positions.
* `--scale 0.8` shrinks the board window (default 1.0 = 1100×780) so that the board and the
  RViz robot fit side by side; the layout keeps its proportions.

Session flow:

1. The start screen appears; the experimenter presses **Space** to begin.
2. Practice positions (if any), then a screen that asks for **Space** to continue.
3. Main positions. Each position: one legal move → 2 s feedback window → 1 s pause → next position.
   Illegal moves (occupied point, suicide, ko) are refused with a message and counted.
4. A closing screen asks the participant to call the experimenter.

**Esc twice** within 2 seconds stops the session (participant's right to
stop); the logs record it as `terminated`.

## 4. ROS 2 interface

| Topic | Direction | Type | Content |
|-------|-----------|------|---------|
| `/go_hri/feedback` | board → robot | `std_msgs/String` (JSON) | `{"id", "command", "category", "condition", "phase", "trial", "move", "stamp"}` |
| `/go_hri/robot_event` | robot → board | `std_msgs/String` (JSON) | `{"id", "command", "event": "started|finished|interrupted|rejected", "stamp"}` |

QoS: reliable, keep last 10. The robot side (URDF avatar, `gesture_node`, gesture
configuration, test tool) is the ROS 2 package in the repository root; build and run it as
described in the root `README.md`.

## 5. Logs (`logs/`)

| File | Content |
|------|---------|
| `<ID>_<time>_session.json` | participant, condition, order, positions and their SHA-256, engine information, thresholds, timing, status, number of trials with a confirmed robot response |
| `<ID>_<time>_events.jsonl` | every event with wall-clock and monotonic time stamps (position shown, illegal move, move, feedback sent, robot events, stop) |
| `<ID>_<time>_trials.csv` | one row per trial: phase, position, selected move, score loss, category, robot command, decision time, feedback time, robot start/finish, robot latency, illegal attempts |

The robot has to report `started` within 500 ms; otherwise a
`robot_no_response` event is logged (proposal success criterion: correct
feedback in ≥ 95 % of trials).

## 6. Configuration (`config.py`)

| Setting | Default | Meaning |
|---------|---------|---------|
| `STRONG_MAX_SCORE_LOSS` / `WEAK_MIN_SCORE_LOSS` | 1.0 / 3.0 | category bands (points) |
| `FEEDBACK_WINDOW_MS` | 2000 | label + gesture window |
| `INTER_TRIAL_MS` | 1000 | pause before the next position |
| `ORDER_A` / `ORDER_B` | None | custom position orders |
| `PRECOMPUTE_VISITS` | 500 | KataGo search budget |
| `ROBOT_BACKEND` | ros2 | `ros2` or `print` |
| `QUALITY_LABELS`, `UI_TEXT` | Turkish | participant-facing text |

## 7. Analysis (`analysis/analyze.py`)

Reproduces the statistics of the final report from the session logs and the
questionnaire export (neither is part of this repository):

```bash
pip3 install numpy scipy openpyxl
python3 analysis/analyze.py --logs logs --survey responses.xlsx
```

It prints group means, Welch t-tests with 95% CIs and Hedges' g, Holm correction for the
secondary outcomes, Mann–Whitney and permutation tests for warmth, and robot reliability
(correct commands, latency, feedback window). `--subset P001,P002,...` repeats the analysis
for a subset of participants.

## Files

```
main.py               start a session (participant, condition, order)
app.py                pygame window and trial flow
precompute.py         offline KataGo analysis -> cache/evaluations.json
evaluation_cache.py   cache loading, checks and classification
katago_engine.py      KataGo analysis engine wrapper (used by precompute.py)
robot_interface.py    ROS 2 publisher/subscriber (and print backend)
session_logger.py     session, event and trial logs
go_rules.py           board, legal moves, captures, ko
sgf_parser.py         SGF reader
config.py             protocol settings
katago/analysis.cfg   KataGo settings for precompute.py
sgf/                  main positions; sgf/practice/ practice positions
analysis/analyze.py   statistical analysis of the study
go_session.sh         starts robot + board for one session
```
