"""Faz uma vez o que antes era manual no HA: onboarding, integração MQTT, token do agente e reinício."""
import json
import os
import sys
import time

import httpx
import websocket

HA = os.getenv("HA_URL", "http://homeassistant:8123").rstrip("/")
CLIENT_ID = f"{HA}/"


def segredo(env, arquivo):
    """Valor do .env ou, se vazio, o gerado pelo serviço segredos."""
    if os.getenv(env):
        return os.getenv(env)
    with open(f"/segredos/{arquivo}", encoding="utf-8") as f:
        return f.read().strip()


USUARIO, SENHA = os.getenv("HA_USUARIO") or "admin", segredo("HA_SENHA", "ha_senha")
MQTT_SENHA = segredo("MQTT_PASS_HA", "mqtt_ha")
ARQUIVO_TOKEN = os.getenv("HA_TOKEN_ARQUIVO", "/segredos/ha_token")
AGENTE_UID = 10001  # usuário do container do agente


def log(texto):
    print(f"[ha-setup] {texto}", flush=True)


def esperar_ha(http):
    for _ in range(180):
        try:
            if http.get(f"{HA}/api/").status_code in (200, 401):
                return
        except httpx.HTTPError:
            pass
        time.sleep(2)
    sys.exit("[ha-setup] o Home Assistant não respondeu em 6 minutos")


def token_por_codigo(http, codigo):
    r = http.post(f"{HA}/auth/token", data={"grant_type": "authorization_code", "code": codigo, "client_id": CLIENT_ID})
    r.raise_for_status()
    return r.json()["access_token"]


def entrar(http):
    r = http.get(f"{HA}/api/onboarding")
    # depois do onboarding completo o HA remove esse endpoint (404)
    passos = {p["step"]: p["done"] for p in r.json()} if r.status_code == 200 else {"user": True}
    if not passos.get("user"):
        r = http.post(f"{HA}/api/onboarding/users", json={"client_id": CLIENT_ID, "name": "Administrador", "username": USUARIO, "password": SENHA, "language": "pt-BR"})
        r.raise_for_status()
        log(f"conta '{USUARIO}' criada")
        return token_por_codigo(http, r.json()["auth_code"]), passos
    fluxo = http.post(f"{HA}/auth/login_flow", json={"client_id": CLIENT_ID, "handler": ["homeassistant", None], "redirect_uri": CLIENT_ID}).json()
    r = http.post(f"{HA}/auth/login_flow/{fluxo['flow_id']}", json={"client_id": CLIENT_ID, "username": USUARIO, "password": SENHA})
    if r.json().get("type") != "create_entry":
        return None, passos
    return token_por_codigo(http, r.json()["result"]), passos


def concluir_onboarding(http, auth, passos):
    for passo, corpo in (("core_config", {}), ("analytics", {}), ("integration", {"client_id": CLIENT_ID, "redirect_uri": CLIENT_ID})):
        if passo in passos and not passos[passo]:
            http.post(f"{HA}/api/onboarding/{passo}", json=corpo, headers=auth).raise_for_status()


def configurar_mqtt(http, auth):
    if http.get(f"{HA}/api/config/config_entries/entry", params={"domain": "mqtt"}, headers=auth).json():
        return False
    fluxo = http.post(f"{HA}/api/config/config_entries/flow", json={"handler": "mqtt", "show_advanced_options": False}, headers=auth).json()
    r = http.post(f"{HA}/api/config/config_entries/flow/{fluxo['flow_id']}", json={"broker": "mosquitto", "port": 1883, "protocol": "5", "username": "ha", "password": MQTT_SENHA, "other_settings": {"set_client_cert": False, "set_ca_cert": "off", "transport": "tcp"}}, headers=auth).json()
    if r.get("type") != "create_entry":
        sys.exit(f"[ha-setup] integração MQTT não foi criada: {r}")
    log("integração MQTT criada")
    return True


def criar_token_longo(token):
    ws = websocket.create_connection(HA.replace("http", "ws", 1) + "/api/websocket", timeout=30)
    try:
        ws.recv()
        ws.send(json.dumps({"type": "auth", "access_token": token}))
        if json.loads(ws.recv()).get("type") != "auth_ok":
            sys.exit("[ha-setup] websocket recusou o token")
        ws.send(json.dumps({"id": 1, "type": "auth/long_lived_access_token", "client_name": f"agente {int(time.time())}", "lifespan": 3650}))
        resposta = json.loads(ws.recv())
        if not resposta.get("success"):
            sys.exit(f"[ha-setup] token longo não foi criado: {resposta}")
        return resposta["result"]
    finally:
        ws.close()


def token_salvo_valido(http):
    try:
        with open(ARQUIVO_TOKEN, encoding="utf-8") as f:
            token = f.read().strip()
    except OSError:
        return False
    return bool(token) and http.get(f"{HA}/api/", headers={"Authorization": f"Bearer {token}"}).status_code == 200


def main():
    with httpx.Client(timeout=30) as http:
        esperar_ha(http)
        token, passos = entrar(http)
        if not token:
            # HA configurado à mão antes: não mexe e deixa o agente usar o HA_TOKEN do .env
            log(f"o HA já tem conta e '{USUARIO}' não entrou com a senha; nada a fazer")
            return
        auth = {"Authorization": f"Bearer {token}"}
        concluir_onboarding(http, auth, passos)
        mqtt_novo = configurar_mqtt(http, auth)
        if not token_salvo_valido(http):
            with open(ARQUIVO_TOKEN, "w", encoding="utf-8") as f:
                f.write(criar_token_longo(token))
            os.chown(ARQUIVO_TOKEN, AGENTE_UID, AGENTE_UID)
            os.chmod(ARQUIVO_TOKEN, 0o600)
            log("token do agente salvo")
        if mqtt_novo:
            # sem reiniciar, a automação dos comandos "/" fica sem assinatura em bot/entrada (ver homeassistant/NOTAS.md)
            http.post(f"{HA}/api/services/homeassistant/restart", headers=auth)
            log("Home Assistant reiniciando para carregar o MQTT")
    log(f"pronto. Painel: http://localhost:8123  usuário: {USUARIO}  senha: {SENHA}")


if __name__ == "__main__":
    main()
