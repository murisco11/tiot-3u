import logging
import os
import random
import time
from datetime import datetime
from zoneinfo import ZoneInfo

import paho.mqtt.client as mqtt

from .physics import base_conditions, initial_state, step

LOG = logging.getLogger("simulador")
DEVICES = ("ventilador", "luz", "bomba")
MODES = ("normal", "noite", "ferias")
SCENARIOS = ("normal", "onda_calor", "seca", "falha_sensor")


class GreenhouseSimulator:
    def __init__(self, client: mqtt.Client, interval: float = 5, acceleration: float = 1, timezone: str | None = None, log_readings: bool = False):
        self.client = client
        self.interval = interval
        self.acceleration = acceleration
        self.timezone = ZoneInfo(timezone or os.getenv("TZ", "America/Sao_Paulo"))
        self.log_readings = log_readings
        self.devices = {name: False for name in DEVICES}
        self.mode = "normal"
        self.scenario = "normal"
        now = datetime.now(self.timezone)
        initial = initial_state(now)
        self.state = initial
        self.available = True
        self.last_tick = time.monotonic()
        client.will_set("estufa/sensor/disponibilidade", "offline", qos=0, retain=True)
        client.on_connect = self.on_connect
        client.on_message = self.on_message

    def publish(self, topic: str, payload: str, retain: bool = True) -> None:
        self.client.publish(topic, payload, retain=retain)

    def on_connect(self, client, userdata, flags, reason_code, properties):
        if reason_code.is_failure:
            LOG.warning("Falha de conexão MQTT: %s", reason_code)
            return
        self.publish("estufa/sensor/disponibilidade", "offline" if self.scenario == "falha_sensor" else "online")
        for name in DEVICES:
            self.publish(f"estufa/dispositivo/{name}/estado", "ON" if self.devices[name] else "OFF")
        self.publish("estufa/modo/estado", self.mode)
        self.publish("estufa/simulacao/cenario/estado", self.scenario)
        client.subscribe("estufa/dispositivo/+/set")
        client.subscribe("estufa/modo/set")
        client.subscribe("estufa/simulacao/cenario/set")
        LOG.info("Conectado ao broker MQTT")

    def on_message(self, client, userdata, message):
        try:
            value = message.payload.decode("utf-8").strip().casefold()
        except UnicodeDecodeError:
            LOG.warning("Payload inválido ignorado em %s", message.topic)
            return
        parts = message.topic.split("/")
        if len(parts) == 4 and parts[:2] == ["estufa", "dispositivo"] and parts[3] == "set":
            name = parts[2]
            if name not in DEVICES or value not in ("on", "off"):
                LOG.warning("Comando inválido ignorado em %s", message.topic)
                return
            enabled = value == "on"
            if self.devices[name] != enabled:
                self.devices[name] = enabled
                canonical = "ON" if enabled else "OFF"
                self.publish(f"estufa/dispositivo/{name}/estado", canonical)
                LOG.info("Dispositivo %s: %s", name, canonical)
            return
        if message.topic == "estufa/modo/set":
            if value not in MODES:
                LOG.warning("Modo inválido ignorado: %s", value)
                return
            if value != self.mode:
                self.mode = value
                self.publish("estufa/modo/estado", self.mode)
                LOG.info("Modo: %s", self.mode)
            return
        if message.topic == "estufa/simulacao/cenario/set":
            if value not in SCENARIOS:
                LOG.warning("Cenário inválido ignorado: %s", value)
                return
            if value != self.scenario:
                self.scenario = value
                self.publish("estufa/simulacao/cenario/estado", self.scenario)
                if value == "falha_sensor":
                    self.available = False
                    self.publish("estufa/sensor/disponibilidade", "offline")
                else:
                    self.available = True
                    self.publish("estufa/sensor/disponibilidade", "online")
                LOG.info("Cenário: %s", self.scenario)
            return
        LOG.warning("Tópico ignorado: %s", message.topic)

    def tick(self, now: datetime | None = None, dt: float | None = None) -> None:
        if self.scenario == "falha_sensor":
            return
        current = now or datetime.now(self.timezone)
        elapsed = dt if dt is not None else self.interval
        self.state, readings = step(self.state, current, self.devices, self.scenario, elapsed, self.acceleration, random)
        values = (("temperatura", f"{readings.temperature:.1f}"), ("umidade", f"{readings.humidity:.1f}"), ("luminosidade", str(round(readings.illuminance))))
        for name, payload in values:
            self.publish(f"estufa/sensor/{name}", payload)
        if self.log_readings:
            LOG.info("Leituras: temperatura=%s umidade=%s luminosidade=%s", *(value for _, value in values))


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    host = os.getenv("MQTT_HOST", "mosquitto")
    port = int(os.getenv("MQTT_PORT", "1883"))
    username = os.getenv("MQTT_USER")
    password = os.getenv("MQTT_PASS")
    interval = float(os.getenv("SIM_INTERVALO_S", "5"))
    acceleration = float(os.getenv("SIM_ACELERACAO", "1"))
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="simulador-estufa")
    if username:
        client.username_pw_set(username, password)
    simulator = GreenhouseSimulator(client, interval, acceleration, os.getenv("TZ", "America/Sao_Paulo"), os.getenv("SIM_LOG_LEITURAS", "0") == "1")
    client.reconnect_delay_set(min_delay=1, max_delay=60)
    client.connect_async(host, port, keepalive=60)
    client.loop_start()
    try:
        while True:
            time.sleep(interval)
            simulator.tick()
    except KeyboardInterrupt:
        client.disconnect()
        client.loop_stop()


if __name__ == "__main__":
    main()


