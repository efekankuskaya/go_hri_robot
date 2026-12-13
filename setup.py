from glob import glob

from setuptools import setup

package_name = "go_hri_robot"

setup(
    name=package_name,
    version="0.1.0",
    packages=[package_name],
    data_files=[
        ("share/ament_index/resource_index/packages", ["resource/" + package_name]),
        ("share/" + package_name, ["package.xml", "README.md"]),
        ("share/" + package_name + "/urdf", glob("urdf/*.urdf")),
        ("share/" + package_name + "/config", glob("config/*.yaml")),
        ("share/" + package_name + "/rviz", glob("rviz/*.rviz")),
        ("share/" + package_name + "/launch", glob("launch/*.launch.py")),
    ],
    install_requires=["setuptools"],
    zip_safe=True,
    maintainer="Efekan Kuskaya",
    description="Virtual robot avatar and gesture node for the AID 466 Go HRI study.",
    license="MIT",
    tests_require=["pytest"],
    entry_points={
        "console_scripts": [
            "gesture_node = go_hri_robot.gesture_node:main",
            "test_commands = go_hri_robot.test_commands:main",
            "place_rviz_window = go_hri_robot.place_rviz_window:main",
        ],
    },
)
