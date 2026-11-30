from datetime import datetime, timedelta
import httpx


SENSORES = {"temperatura": ("sensor.estufa_temperatura", "°C"), "umidade": ("sensor.estufa_umidade", "%"), "luminosidade": ("sensor.estufa_luminosidade", "lx")}
DISPOSITIVOS = {"ventilador": "switch.estufa_ventilador", "luz": "switch.estufa_luz", "bomba": "switch.estufa_bomba"}


class ClienteHA:
    def __init__(self, url, token, timeout=10, client=None):
        self.url = url.rstrip("/")
        self.client = client or httpx.Client(timeout=timeout, headers={"Authorization": f"Bearer {token}"})

    def estado(self, entity_id):
        resposta = self.client.get(f"{self.url}/api/states/{entity_id}")
        resposta.raise_for_status()
        dado = resposta.json()
        if dado.get("state") in (None, "unknown", "unavailable"):
            raise RuntimeError(f"Sensor indisponível: {entity_id}")
        return dado

    def sensor(self, nome):
        entity, unidade = SENSORES[nome]
        dado = self.estado(entity)
        try:
            valor = float(dado["state"])
        except (ValueError, KeyError) as erro:
            raise RuntimeError(f"Leitura inválida de {nome}") from erro
        return {"valor": valor, "unidade": unidade, "ts": dado.get("last_changed")}

    def historico(self, nome, horas):
        entity, _ = SENSORES[nome]
        fim = datetime.now().astimezone()
        inicio = fim - timedelta(hours=horas)
        resposta = self.client.get(f"{self.url}/api/history/period/{inicio.isoformat()}", params={"filter_entity_id": entity, "end_time": fim.isoformat(), "minimal_response": "", "no_attributes": ""})
        resposta.raise_for_status()
        return resposta.json()
