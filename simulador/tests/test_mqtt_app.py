from datetime import datetime

from simulador.mqtt_app import GreenhouseSimulator


class FakeClient:
    def __init__(self):
        self.published = []
        self.subscriptions = []
        self.will = None

    def will_set(self, topic, payload, qos, retain):
        self.will = (topic, payload, qos, retain)

    def publish(self, topic, payload, retain=False):
        self.published.append((topic, payload, retain))

    def subscribe(self, topic):
        self.subscriptions.append(topic)


class ReasonCode:
    is_failure = False


def test_lwt_and_initial_connection_state():
    client = FakeClient()
    simulator = GreenhouseSimulator(client)
    assert client.will == ("estufa/sensor/disponibilidade", "offline", 0, True)
    simulator.on_connect(client, None, None, ReasonCode(), None)
    assert ("estufa/dispositivo/ventilador/estado", "OFF", True) in client.published
    assert ("estufa/modo/estado", "normal", True) in client.published
    assert "estufa/dispositivo/+/set" in client.subscriptions


def test_valid_set_is_echoed_as_retained_canonical_state():
    client = FakeClient()
    simulator = GreenhouseSimulator(client)
    message = type("Message", (), {"topic": "estufa/dispositivo/ventilador/set", "payload": b" on "})()
    simulator.on_message(client, None, message)
    assert simulator.devices["ventilador"] is True
    assert client.published == [("estufa/dispositivo/ventilador/estado", "ON", True)]


def test_invalid_payload_does_not_change_state():
    client = FakeClient()
    simulator = GreenhouseSimulator(client)
    message = type("Message", (), {"topic": "estufa/dispositivo/bomba/set", "payload": b"maybe"})()
    simulator.on_message(client, None, message)
    assert simulator.devices["bomba"] is False
    assert client.published == []


def test_sensor_failure_suppresses_readings_and_marks_offline():
    client = FakeClient()
    simulator = GreenhouseSimulator(client)
    message = type("Message", (), {"topic": "estufa/simulacao/cenario/set", "payload": b"falha_sensor"})()
    simulator.on_message(client, None, message)
    simulator.tick(datetime.fromisoformat("2026-06-01T15:00:00-03:00"), 5)
    assert ("estufa/sensor/disponibilidade", "offline", True) in client.published
    assert not any(topic.startswith("estufa/sensor/") and topic != "estufa/sensor/disponibilidade" for topic, _, _ in client.published)
