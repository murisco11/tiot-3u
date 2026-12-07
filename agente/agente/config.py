import os
from dataclasses import dataclass
from zoneinfo import ZoneInfo


def _ler(caminho):
    try:
        with open(caminho, encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return ""


@dataclass(frozen=True)
class Config:
    mqtt_host: str = os.getenv("MQTT_HOST", "localhost")
    mqtt_port: int = int(os.getenv("MQTT_PORT", "1883"))
    mqtt_user: str = os.getenv("MQTT_USER", "agente")
    mqtt_pass: str = os.getenv("MQTT_PASS", "")
    ha_url: str = os.getenv("HA_URL", "http://localhost:8123").rstrip("/")
    ha_token: str = os.getenv("HA_TOKEN") or _ler(os.getenv("HA_TOKEN_ARQUIVO", "/segredos/ha_token"))
    ollama_url: str = os.getenv("OLLAMA_URL", "http://localhost:11434").rstrip("/")
    ollama_model: str = os.getenv("OLLAMA_MODEL", "qwen2.5:3b")
    ollama_timeout_s: float = float(os.getenv("OLLAMA_TIMEOUT_S", "60"))
    ollama_modo: str = os.getenv("OLLAMA_MODO", "estruturado")
    ollama_think: object = {"true": True, "false": False}.get(os.getenv("OLLAMA_THINK", "").strip().lower())
    numeros_autorizados: tuple = tuple(filter(None, os.getenv("NUMEROS_AUTORIZADOS", "").split(",")))
    bomba_max_min: int = int(os.getenv("BOMBA_MAX_MIN", "10"))
    confirmacao_expira_s: int = int(os.getenv("CONFIRMACAO_EXPIRA_S", "120"))
    agente_max_iteracoes: int = int(os.getenv("AGENTE_MAX_ITERACOES", "4"))
    resumo_hora: str = os.getenv("RESUMO_HORA", "18:00")
    whisper_modelo: str = os.getenv("WHISPER_MODELO", "base").strip()  # vazio desliga a transcrição de voz
    timezone: str = os.getenv("TZ", "America/Sao_Paulo")

    @property
    def tz(self):
        return ZoneInfo(self.timezone)
