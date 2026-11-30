import json
import re

import httpx


HERMES_INSTRUCAO = 'You are a function calling AI model. You are provided with function signatures within <tools></tools> XML tags. You may call one or more functions to assist with the user query. Don\'t make assumptions about what values to plug into functions. If available tools are not relevant, respond in natural conversational language. After calling and executing functions, you will be provided with function results within <tool_response></tool_response> XML tags. Use this schema for each function call: {"name": <function-name>, "arguments": <args-dict>}. Enclose each call within <tool_call></tool_call> XML tags.'


class ClienteModelo:
    def __init__(self, url, modelo, timeout=60, client=None, modo="chat", think=None):
        self.url = url.rstrip("/")
        self.modelo = modelo
        self.client = client or httpx.Client(timeout=timeout)
        self.modo = modo
        self.think = think

    def _interpretar(self, texto, chamadas=None):
        chamadas = chamadas or []
        for achado in re.finditer(r"<tool_call>\s*(.*?)\s*</tool_call>", texto, re.S):
            try:
                item = json.loads(achado.group(1))
                chamadas.append({"function": item})
            except (json.JSONDecodeError, TypeError):
                chamadas.append({"function": {"name": "__chamada_malformada__", "arguments": {"raw": achado.group(1)}}})
        texto = re.sub(r"<tool_call>\s*.*?\s*</tool_call>", "", texto, flags=re.S).strip()
        if not chamadas:
            texto, chamadas = self._json_solto(texto)
        return texto, chamadas

    def _json_solto(self, texto):
        decodificador = json.JSONDecoder()
        chamadas, trechos, i = [], [], 0
        while (inicio := texto.find("{", i)) != -1:
            try:
                item, fim = decodificador.raw_decode(texto, inicio)
            except json.JSONDecodeError:
                i = inicio + 1
                continue
            if isinstance(item, dict) and isinstance(item.get("name"), str) and "arguments" in item:
                chamadas.append({"function": {"name": item["name"], "arguments": item["arguments"]}})
                trechos.append((inicio, fim))
            i = fim
        for inicio, fim in reversed(trechos):
            texto = texto[:inicio] + texto[fim:]
        return texto.strip(), chamadas

    def _prompt_hermes(self, messages, tools):
        sistema = next((m.get("content", "") for m in messages if m.get("role") == "system"), "")
        definicoes = json.dumps(tools, ensure_ascii=False)
        prompt = f"<|im_start|>system\n{HERMES_INSTRUCAO}\n<tools>\n{definicoes}\n</tools>\n{sistema}<|im_end|>"
        for mensagem in messages:
            papel = mensagem.get("role")
            if papel == "system":
                continue
            conteudo = mensagem.get("content", "")
            if papel == "assistant" and mensagem.get("tool_calls"):
                chamadas = []
                for chamada in mensagem["tool_calls"]:
                    funcao = chamada.get("function", {})
                    chamadas.append("<tool_call>" + json.dumps({"name": funcao.get("name"), "arguments": funcao.get("arguments", {})}, ensure_ascii=False) + "</tool_call>")
                conteudo = (str(conteudo) + "\n" if conteudo else "") + "\n".join(chamadas)
            if papel == "tool":
                ferramenta = mensagem.get("tool_name") or mensagem.get("name", "")
                try:
                    resultado = json.loads(conteudo)
                except (json.JSONDecodeError, TypeError):
                    resultado = conteudo
                conteudo = "<tool_response>" + json.dumps({"name": ferramenta, "content": resultado}, ensure_ascii=False) + "</tool_response>"
            prompt += f"\n<|im_start|>{papel}\n{conteudo}<|im_end|>"
        return prompt + "\n<|im_start|>assistant\n"

    def chat(self, messages, tools):
        if self.modo == "hermes_cru":
            corpo = {"model": self.modelo, "prompt": self._prompt_hermes(messages, tools), "raw": True, "stream": False, "options": {"stop": ["<|im_end|>"], "temperature": 0.2}}
            resposta = self.client.post(f"{self.url}/api/generate", json=corpo)
            resposta.raise_for_status()
            return self._interpretar(resposta.json().get("response", ""))
        corpo = {"model": self.modelo, "messages": messages, "tools": tools, "stream": False, "options": {"temperature": 0.1}}
        if self.think is not None:
            corpo["think"] = self.think
        resposta = self.client.post(f"{self.url}/api/chat", json=corpo)
        resposta.raise_for_status()
        mensagem = resposta.json().get("message") or {}
        return self._interpretar(mensagem.get("content", ""), mensagem.get("tool_calls") or [])

    def saudavel(self):
        resposta = self.client.get(f"{self.url}/api/tags")
        resposta.raise_for_status()
        return True
