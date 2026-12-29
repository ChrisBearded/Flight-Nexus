"""Star Citizen yaw/pitch orientation for Flight Nexus v28 local QA.

V7 live user test verified physical up/down is reversed in Star Citizen.
V28 live in-game check found yaw reversed; correct game-facing yaw and pitch.
Keep raw input, roll, curves, and filters unchanged.
"""
def game_orientation(yaw, pitch, roll):
    return -float(yaw), -float(pitch), float(roll)
