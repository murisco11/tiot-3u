import json
import re
import httpx


class ClienteModelo:
    def __init__(self, url, modelo, timeout=60, client=None):
        self.url = url.rstrip("/")
        self.modelo = modelo
        self.client = client or httpx.Client(timeout=timeout)

    def chat(self, messages, tools):
        resposta = self.client.post(f"{self.url}/api/chat", json={"model": self.modelo, "messages": messages, "tools": tools, "stream": False})
        resposta.raise_for_status()
        dado = resposta.json()
        mensagem = dado.get("message") or {}
        texto = mensagem.get("content", "")
        chamadas = mensagem.get("tool_calls") or []
        for achado in re.finditer(r"<tool_call>\s*(.*?)\s*</tool_call>", texto, re.S):
            item = json.loads(achado.group(1))
            chamadas.append({"function": item})
        texto = re.sub(r"<tool_call>\s*.*?\s*</tool_call>", "", texto, flags=re.S).strip()
        return texto, chamadas

    def saudavel(self):
        resposta = self.client.get(f"{self.url}/api/tags")
        resposta.raise_for_status()
        return True
