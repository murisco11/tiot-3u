import math
import random
from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class Conditions:
    temperature: float
    humidity: float
    illuminance: float


@dataclass(frozen=True)
class State:
    temperature: float
    humidity: float


def _hour(value: datetime) -> float:
    return value.hour + value.minute / 60 + value.second / 3600


def _daily_curve(hour: float, low: float, high: float) -> float:
    if hour >= 15 or hour < 5:
        elapsed = hour - 15 if hour >= 15 else hour + 9
        fraction = elapsed / 14
        return high + (low - high) * (1 - math.cos(math.pi * fraction)) / 2
    fraction = (hour - 5) / 10
    return low + (high - low) * (1 - math.cos(math.pi * fraction)) / 2


def base_conditions(now: datetime) -> Conditions:
    hour = _hour(now)
    temp = _daily_curve(hour, 19.0, 27.0)
    humidity = _daily_curve(hour, 75.0, 50.0)
    if hour >= 18 or hour < 6:
        illuminance = 0.0
    else:
        daylight = (hour - 6) / 12
        illuminance = 25000 * math.sin(math.pi * daylight)
    return Conditions(temp, humidity, illuminance)


def targets(now: datetime, devices: dict[str, bool], scenario: str) -> Conditions:
    base = base_conditions(now)
    temperature = base.temperature
    humidity = base.humidity
    illuminance = base.illuminance
    if scenario == "onda_calor":
        temperature = max(base.temperature + 7, 33)
        humidity -= 10
    elif scenario == "seca":
        humidity -= 30
        temperature += 2
    if devices.get("ventilador", False):
        temperature -= 6
        humidity -= 5
    if devices.get("luz", False):
        temperature += 1.5
        illuminance += 8000
    if devices.get("bomba", False):
        humidity += 20
        temperature -= 0.5
    return Conditions(temperature, humidity, max(0, illuminance))


def initial_state(now: datetime) -> State:
    base = base_conditions(now)
    return State(base.temperature, base.humidity)


def step(state: State, now: datetime, devices: dict[str, bool], scenario: str, dt: float, acceleration: float = 1.0, rng: random.Random | None = None) -> tuple[State, Conditions]:
    if dt <= 0 or acceleration <= 0:
        raise ValueError("dt e aceleração devem ser positivos")
    target = targets(now, devices, scenario)
    alpha = 1 - math.exp(-dt * acceleration / 90)
    generator = rng if rng is not None else random
    temperature = state.temperature + (target.temperature - state.temperature) * alpha + generator.gauss(0, 0.1)
    humidity = state.humidity + (target.humidity - state.humidity) * alpha + generator.gauss(0, 0.3)
    result = State(min(50, max(5, temperature)), min(100, max(5, humidity)))
    return result, Conditions(result.temperature, result.humidity, target.illuminance)
