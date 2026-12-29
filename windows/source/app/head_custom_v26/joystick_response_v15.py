"""Proportional, position-based head response after exact-zero center gate.

Like a controller axis, the neutral center is 0, and output increases with
displacement beyond the deadzone. Unlike a velocity-based joystick, a fixed
head angle maps to a fixed in-game viewing angle rather than endless turning.
Roll is always zero.
"""
import math

class ProportionalHeadResponse:
    def __init__(self, yaw_input_max=36.0, pitch_input_max=27.0,
                 yaw_output_max=105.0, pitch_output_max=62.0,
                 exponent=1.15):
        self.yaw_input_max=float(yaw_input_max)
        self.pitch_input_max=float(pitch_input_max)
        self.yaw_output_max=float(yaw_output_max)
        self.pitch_output_max=float(pitch_output_max)
        self.exponent=float(exponent)
        if min(self.yaw_input_max,self.pitch_input_max,self.yaw_output_max,
               self.pitch_output_max,self.exponent)<=0:
            raise ValueError("All response geometry values must be positive")

    def recenter(self):
        # Stateless mapping: the upstream center deadzone owns center state.
        pass

    @staticmethod
    def axis(angle_beyond_deadzone, max_physical_angle, max_view_angle,
             sensitivity=1.0, deadzone_degrees=4.0, hysteresis_degrees=0.8,
             exponent=1.15):
        angle=float(angle_beyond_deadzone)
        sensitivity=float(sensitivity)
        deadzone_degrees=float(deadzone_degrees)
        values=(angle,sensitivity,deadzone_degrees)
        if not all(math.isfinite(v) for v in values):
            raise ValueError("Invalid response input")
        if not 0.5<=sensitivity<=2.0 or not 0.5<=deadzone_degrees<=12.0:
            raise ValueError("Invalid sensitivity or deadzone")
        # The gate already subtracted deadzone+hysteresis. This is the
        # remaining physical head excursion, not a velocity request.
        available=max(1.0,max_physical_angle-deadzone_degrees-hysteresis_degrees)
        fraction=min(1.0,abs(angle)/available)
        output=max_view_angle*(fraction**exponent)*sensitivity
        return math.copysign(min(output,max_view_angle*1.7),angle) if angle else 0.0

    def update(self,yaw,pitch,roll=0.0,*,sensitivity=1.0,deadzone=4.0):
        return (
            self.axis(yaw,self.yaw_input_max,self.yaw_output_max,
                      sensitivity,deadzone,exponent=self.exponent),
            self.axis(pitch,self.pitch_input_max,self.pitch_output_max,
                      sensitivity,deadzone,exponent=self.exponent),
            0.0
        )
