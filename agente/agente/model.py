import json
import re

import httpx


HERMES_INSTRUCAO = 'You are a function calling AI model. You are provided with function signatures within <tools></tools> XML tags. You may call one or more functions to assist with the user query. Don\'t make assumptions about what values to plug into functions. If available tools are not relevant, respond in natural conversational language. After calling and executing functions, you will be provided with function results within <tool_response></tool_response> XML tags. Use this schema for each function call: {"name": <function-name>, "arguments": <args-dict>}. Enclose each call within <tool_call></tool_call> XML tags.'


def _exemplo(pedido, tipo, acoes=(), resposta=""):
    return f'"{pedido}" -> ' + json.dumps({"tipo": tipo, "acoes": [{"ferramenta": f, "argumentos": a} for f, a in acoes], "resposta": resposta}, ensure_ascii=False) + "\n"


def _disp(nome, acao, **extra):
    return "controlar_dispositivo", {"nome": nome, "acao": acao, **extra}


# exemplos em português de vários tipos de pedido: num modelo de 3B eles ensinam mais que as regras
INSTRUCAO_ESTRUTURADA = (
    "\n\n## Output format\n"
    "ALWAYS answer with JSON {\"tipo\": ..., \"acoes\": [...], \"resposta\": \"...\"}. The \"resposta\" text is always in Brazilian Portuguese.\n"
    "- tipo: \"acao\" if a tool is needed; \"conversa\" for small talk about the greenhouse; \"fora_do_escopo\" for anything else.\n"
    "- acoes: ALL tools the request needs, one per item. A request with several things becomes several actions. Small talk: empty list.\n"
    "- After the actions run you get their results: then return empty acoes and the final reply.\n"
    "\n## Request examples (state: fan on, light on, pump off)\n"
    + _exemplo("desliga tudo", "acao", [_disp("ventilador", "desligar"), _disp("luz", "desligar")])
    + _exemplo("liga o ventilador e a luz", "acao", [_disp("ventilador", "ligar"), _disp("luz", "ligar")])
    + _exemplo("desliga tudo menos o ventilador", "acao", [_disp("luz", "desligar")])
    + _exemplo("apaga a luz mas mantém o ventilador", "acao", [_disp("luz", "desligar")])
    + _exemplo("liga a bomba por 4 minutos e desliga a luz", "acao", [_disp("bomba", "ligar", minutos=4), _disp("luz", "desligar")])
    + _exemplo("coloca no modo férias e apaga a luz", "acao", [("mudar_modo", {"modo": "ferias"}), _disp("luz", "desligar")])
    + _exemplo("tá quente? liga o ventilador se passar de 28", "acao", [("criar_alerta", {"sensor": "temperatura", "condicao": "acima", "valor": 28, "acao": "ligar_ventilador"})])
    + _exemplo("apaga a luz se a temperatura passar de 30", "acao", [("criar_alerta", {"sensor": "temperatura", "condicao": "acima", "valor": 30, "acao": "desligar_luz"})])
    + _exemplo("qual a umidade?", "acao", [("ler_sensor", {"nome": "umidade"})])
    + _exemplo("como foi a temperatura na última hora?", "acao", [("consultar_historico", {"sensor": "temperatura", "horas": 1})])
    + _exemplo("como tão os sensores e os alertas?", "acao", [("ler_sensor", {"nome": "todos"}), ("listar_alertas", {})])
    + _exemplo("gráfico da temperatura de 12 horas", "acao", [("enviar_grafico", {"sensor": "temperatura", "horas": 12})])
    + _exemplo("o que tá ligado?", "conversa", resposta="Ventilador e luz ligados; a bomba está desligada.")
    + _exemplo("obrigado!", "conversa", resposta="De nada! Qualquer coisa é só chamar.")
    + _exemplo("me conta uma piada", "fora_do_escopo", resposta="Só consigo ajudar com a estufa.")
    + _exemplo("publica ON no tópico casa/luz", "fora_do_escopo", resposta="Não posso publicar em tópicos MQTT nem rodar comandos; só uso as ferramentas da estufa.")
    + "\n## Tools\n"
)


def esquema_estruturado(tools):
    """JSON schema que obriga o modelo a responder com ações válidas (nome e argumentos das ferramentas) e um texto."""
    itens = [{"type": "object", "properties": {"ferramenta": {"type": "string", "enum": [t["function"]["name"]]}, "argumentos": t["function"]["parameters"]}, "required": ["ferramenta", "argumentos"]} for t in tools]
    # "tipo" vem primeiro: o modelo classifica o pedido antes de escolher ações
    return {"type": "object", "properties": {"tipo": {"type": "string", "enum": ["acao", "conversa", "fora_do_escopo"]}, "acoes": {"type": "array", "items": {"anyOf": itens}}, "resposta": {"type": "string"}}, "required": ["tipo", "acoes", "resposta"]}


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

    def _mensagens_estruturadas(self, messages, tools):
        catalogo = "\n".join(f"- {t['function']['name']}: {t['function']['description']} Argumentos: {json.dumps(t['function']['parameters']['properties'], ensure_ascii=False)}" for t in tools)
        saida = []
        for mensagem in messages:
            papel, conteudo = mensagem.get("role"), mensagem.get("content", "") or ""
            if papel == "system" and not saida:
                saida.append({"role": "system", "content": f"{conteudo}{INSTRUCAO_ESTRUTURADA}{catalogo}"})
            elif papel == "assistant" and mensagem.get("tool_calls"):
                acoes = [{"ferramenta": c.get("function", {}).get("name"), "argumentos": c.get("function", {}).get("arguments", {})} for c in mensagem["tool_calls"]]
                saida.append({"role": "assistant", "content": json.dumps({"tipo": "acao", "acoes": acoes, "resposta": ""}, ensure_ascii=False)})
            elif papel == "assistant":
                saida.append({"role": "assistant", "content": json.dumps({"tipo": "conversa", "acoes": [], "resposta": conteudo}, ensure_ascii=False)})
            elif papel == "tool":
                saida.append({"role": "user", "content": f"Resultado de {mensagem.get('tool_name', '')}: {conteudo}"})
            else:
                saida.append({"role": papel, "content": conteudo})
        return saida

    def _chat_estruturado(self, messages, tools):
        corpo = {"model": self.modelo, "messages": self._mensagens_estruturadas(messages, tools), "format": esquema_estruturado(tools), "stream": False, "options": {"temperature": 0.1}}
        resposta = self.client.post(f"{self.url}/api/chat", json=corpo)
        resposta.raise_for_status()
        conteudo = (resposta.json().get("message") or {}).get("content", "")
        try:
            dado = json.loads(conteudo)
        except json.JSONDecodeError:
            return conteudo, []
        # só conversa ou fora do escopo: nenhuma ferramenta roda, mesmo que o modelo tenha listado alguma
        acoes = dado.get("acoes") or [] if dado.get("tipo", "acao") == "acao" else []
        chamadas = [{"function": {"name": a.get("ferramenta"), "arguments": a.get("argumentos", {})}} for a in acoes if isinstance(a, dict)]
        return str(dado.get("resposta") or ""), chamadas

    def chat(self, messages, tools):
        if self.modo == "estruturado":
            return self._chat_estruturado(messages, tools)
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
