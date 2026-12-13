"""Robot side of the Go HRI study: robot_state_publisher + RViz 2 + gesture node.

    ros2 launch go_hri_robot avatar.launch.py
    ros2 launch go_hri_robot avatar.launch.py rviz:=false          # without the window
    ros2 launch go_hri_robot avatar.launch.py config_file:=/path/gestures.yaml
    ros2 launch go_hri_robot avatar.launch.py place_window:=false  # let the window manager place RViz
"""
import os

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, ExecuteProcess
from launch.conditions import IfCondition
from launch.substitutions import AndSubstitution
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node


def generate_launch_description():
    share = get_package_share_directory("go_hri_robot")
    with open(os.path.join(share, "urdf", "avatar.urdf"), "r", encoding="utf-8") as f:
        robot_description = f.read()

    return LaunchDescription([
        DeclareLaunchArgument("rviz", default_value="true"),
        # WSLg ignores the window position stored in the RViz config: place it ourselves
        DeclareLaunchArgument("place_window", default_value="true"),
        DeclareLaunchArgument("config_file",
                              default_value=os.path.join(share, "config", "gestures.yaml")),
        DeclareLaunchArgument("rviz_config",
                              default_value=os.path.join(share, "rviz", "avatar.rviz")),
        Node(package="robot_state_publisher", executable="robot_state_publisher",
             parameters=[{"robot_description": robot_description}], output="screen"),
        Node(package="go_hri_robot", executable="gesture_node", name="go_hri_robot",
             parameters=[{"config_file": LaunchConfiguration("config_file")}], output="screen"),
        Node(package="rviz2", executable="rviz2", name="rviz2", output="log",
             arguments=["-d", LaunchConfiguration("rviz_config")],
             condition=IfCondition(LaunchConfiguration("rviz"))),
        ExecuteProcess(cmd=["ros2", "run", "go_hri_robot", "place_rviz_window",
                            LaunchConfiguration("rviz_config")],
                       name="place_rviz_window", output="screen",
                       condition=IfCondition(AndSubstitution(LaunchConfiguration("rviz"),
                                                             LaunchConfiguration("place_window")))),
    ])
