"""Illustrative projectile presets, in SI units, shared by simulation and UI."""

from dataclasses import asdict, dataclass
from math import pi
from typing import Literal

Projectile = Literal[
    "ball", "cotton", "watermelon", "pingpong", "basketball", "baseball"
]

# Constant reference densities for this classroom model, not local weather.
AIR_DENSITY = {"earth": 1.225, "mars": 0.018375, "moon": 0.0}


@dataclass(frozen=True)
class Body:
    label: str
    mass_kg: float
    diameter_m: float
    cd: float

    @property
    def area_m2(self):
        return pi * (self.diameter_m / 2) ** 2

    def drag_factor(self, environment):
        # Acceleration = -k |v - w| (v - w), k in inverse metres.
        return AIR_DENSITY[environment] * self.cd * self.area_m2 / (2 * self.mass_kg)


# Calibrate the original laboratory ball to k = 0.01 / m on Earth.
LAB_MASS = AIR_DENSITY["earth"] * 0.47 * pi * 0.05**2 / (2 * 0.01)
BODIES: dict[Projectile, Body] = {
    "ball": Body("实验球", LAB_MASS, 0.10, 0.47),
    "cotton": Body("棉花", 0.002, 0.08, 1.0),
    "watermelon": Body("西瓜", 4.0, 0.20, 0.47),
    "pingpong": Body("乒乓球", 0.0027, 0.04, 0.47),
    "basketball": Body("篮球", 0.62, 0.24, 0.50),
    "baseball": Body("棒球", 0.145, 0.073, 0.35),
}


def catalog():
    return {
        name: {
            **asdict(body),
            "area_m2": body.area_m2,
            "k": {env: body.drag_factor(env) for env in AIR_DENSITY},
        }
        for name, body in BODIES.items()
    }
