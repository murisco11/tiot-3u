from datetime import datetime
import random

from simulador.physics import Conditions, State, base_conditions, initial_state, step, targets


def test_heat_wave_crosses_thirty_within_five_minutes():
    now = datetime.fromisoformat("2026-06-01T15:00:00-03:00")
    state = initial_state(now)
    for _ in range(60):
        state, _ = step(state, now, {}, "onda_calor", 5, rng=random.Random(7))
    assert state.temperature > 30


def test_fan_cools_more_than_without_fan_after_three_minutes():
    now = datetime.fromisoformat("2026-06-01T15:00:00-03:00")
    initial = initial_state(now)
    without_fan = initial
    with_fan = initial
    for _ in range(36):
        without_fan, _ = step(without_fan, now, {}, "normal", 5, rng=random.Random(9))
        with_fan, _ = step(with_fan, now, {"ventilador": True}, "normal", 5, rng=random.Random(9))
    assert with_fan.temperature < without_fan.temperature


def test_heat_wave_crosses_thirty_at_night_within_five_minutes():
    now = datetime.fromisoformat("2026-06-01T02:00:00-03:00")
    state = initial_state(now)
    for _ in range(60):
        state, _ = step(state, now, {}, "onda_calor", 5, rng=random.Random(3))
    assert state.temperature > 30


def test_fan_brings_heat_wave_below_thirty_within_three_minutes():
    now = datetime.fromisoformat("2026-06-01T15:00:00-03:00")
    state = State(targets(now, {}, "onda_calor").temperature, 40)
    assert state.temperature > 30
    for _ in range(36):
        state, _ = step(state, now, {"ventilador": True}, "onda_calor", 5, rng=random.Random(5))
    assert state.temperature < 30


def test_pump_increases_humidity_target():
    now = datetime.fromisoformat("2026-06-01T12:00:00-03:00")
    assert targets(now, {"bomba": True}, "normal").humidity > targets(now, {}, "normal").humidity


def test_night_light_is_zero_and_light_adds_illuminance():
    night = datetime.fromisoformat("2026-06-01T22:00:00-03:00")
    day = datetime.fromisoformat("2026-06-01T12:00:00-03:00")
    assert base_conditions(night).illuminance == 0
    assert targets(night, {"luz": True}, "normal").illuminance > base_conditions(night).illuminance
    assert targets(day, {"luz": True}, "normal").illuminance > targets(day, {}, "normal").illuminance


def test_physical_limits_are_respected():
    now = datetime.fromisoformat("2026-06-01T15:00:00-03:00")
    state, _ = step(State(50, 100), now, {"bomba": True}, "onda_calor", 5, rng=random.Random(1))
    assert 5 <= state.temperature <= 50
    assert 5 <= state.humidity <= 100
