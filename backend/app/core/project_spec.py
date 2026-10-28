"""
Canonical Hardware & Operational Baseline Specification.

Single source of truth for all engineering and academic document synthesis.
Prevents model hallucinations and contradictory specifications (e.g. 500mAh batteries,
unsupported DJI airframes, or conflicting Jetson compute boards).
"""

from typing import Any, Dict

CANONICAL_SYSTEM_SPEC: Dict[str, Any] = {
    "project_title": "Autonomous Perimeter Surveillance and Dynamic Mesh Drone Network",
    "airframe": "Custom 450mm Carbon-Fiber Quadrotor (All-Up Weight: 1.85 kg)",
    "propulsion_hover_power": "240 W (hovering at nominal payload)",
    "avionics_power": "25 W (flight controller + sensors + Jetson module)",
    "total_nominal_power": "265 W",
    "battery_pack": "6S1P Li-Po 5200 mAh (22.2 V nominal, 115.4 Wh, 580 g)",
    "endurance_flight_time": "18 to 22 minutes (with 20% reserve threshold)",
    "onboard_compute": "NVIDIA Jetson Orin Nano 8GB (6-core ARM Cortex-A78AE, 1024-core NVIDIA Ampere GPU, 40 INT8 TOPS, 15 W power mode)",
    "flight_controller": "Pixhawk 6C running PX4 v1.13 via micro-XRCE-DDS over ROS 2 Humble (400 Hz control loop)",
    "sensor_suite": {
        "thermal_camera": "FLIR Lepton 3.5 LWIR (160x120 resolution, 9 Hz, 8-14 µm spectral band, 0.5 W)",
        "rgb_camera": "Sony IMX586 4K RGB (downscaled to 960x540 @ 15 fps for real-time fusion, 2.2 W)",
        "fusion_pipeline": "Spatial-Temporal Boundary Attention (ST-BA) backbone producing feature maps at 15 fps (28 ms total latency)",
    },
    "mesh_networking": {
        "radio_hardware": "Dual-Band ESP32-S3 telemetry transceiver running IEEE 802.11s mesh (2.4 GHz) with LoRa 915 MHz fallback",
        "mesh_metrics": "Sub-30 ms telemetry latency, maximum 4 mesh hops, 99.3% packet delivery ratio",
    },
    "swarm_deployment_scale": "6 physical UAVs evaluated in field trial; 32 to 48 UAVs evaluated in ROS 2 / Gazebo simulation over a 1.2 km² perimeter",
}


def format_canonical_spec_prompt() -> str:
    """
    Formats the CANONICAL_SYSTEM_SPEC into an authoritative prompt block
    with strict anti-hallucination and anti-contradiction directives.
    """
    sensors = CANONICAL_SYSTEM_SPEC["sensor_suite"]
    mesh = CANONICAL_SYSTEM_SPEC["mesh_networking"]

    return (
        "### CANONICAL HARDWARE & OPERATIONAL BASELINE (AUTHORITATIVE TRUTH):\n"
        f"- Project Title: {CANONICAL_SYSTEM_SPEC['project_title']}\n"
        f"- Airframe & Mass: {CANONICAL_SYSTEM_SPEC['airframe']}\n"
        f"- Hover Propulsion Power: {CANONICAL_SYSTEM_SPEC['propulsion_hover_power']}\n"
        f"- Avionics Power: {CANONICAL_SYSTEM_SPEC['avionics_power']}\n"
        f"- Total Nominal Power: {CANONICAL_SYSTEM_SPEC['total_nominal_power']}\n"
        f"- Battery Pack: {CANONICAL_SYSTEM_SPEC['battery_pack']}\n"
        f"- Flight Endurance: {CANONICAL_SYSTEM_SPEC['endurance_flight_time']}\n"
        f"- Onboard Compute: {CANONICAL_SYSTEM_SPEC['onboard_compute']}\n"
        f"- Flight Controller & Stack: {CANONICAL_SYSTEM_SPEC['flight_controller']}\n"
        f"- Thermal Sensor: {sensors['thermal_camera']}\n"
        f"- RGB Sensor: {sensors['rgb_camera']}\n"
        f"- Sensor Fusion Pipeline: {sensors['fusion_pipeline']}\n"
        f"- Mesh Transceiver & Protocol: {mesh['radio_hardware']}\n"
        f"- Mesh Performance: {mesh['mesh_metrics']}\n"
        f"- Swarm Deployment Scale: {CANONICAL_SYSTEM_SPEC['swarm_deployment_scale']}\n\n"
        "MANDATORY HARDWARE CONSISTENCY RULES:\n"
        "1. You MUST use EXACTLY the specifications above across all chapters, tables, and equations.\n"
        "2. Strictly FORBIDDEN to introduce conflicting hardware (e.g., DJI Matrice 300, 2S 18650 cells, AGX Xavier, 500mAh batteries) "
        "unless explicitly referenced as an external third-party baseline in a comparison table.\n"
        "3. Power calculations must remain mathematically consistent with 240 W hover + 25 W avionics = 265 W total draw from the 115.4 Wh battery (yielding 18-22 min endurance)."
    )
