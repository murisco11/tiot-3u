import json
import paho.mqtt.client as mqtt


class ClienteMQTT:
    def __init__(self, config):
        self.config = config
        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="agente-estufa")
        if config.mqtt_user:
            self.client.username_pw_set(config.mqtt_user, config.mqtt_pass)
        self.client.will_set("agente/status", "offline", qos=1, retain=True)

    def conectar(self):
        self.client.connect(self.config.mqtt_host, self.config.mqtt_port)
        self.client.loop_start()
        self.publicar("agente/status", "online", True)
        self.client.subscribe("bot/entrada", qos=1)
        self.client.subscribe("estufa/sensor/+", qos=1)

    def publicar(self, topico, payload, retain=False):
        if not isinstance(payload, str):
            payload = json.dumps(payload, ensure_ascii=False)
        return self.client.publish(topico, payload, qos=1, retain=retain)
