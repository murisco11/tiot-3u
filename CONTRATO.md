# Contrato do sistema: Estufa IoT

Documento único que todos os componentes seguem. Se algo aqui estiver errado ou faltando, não invente outro formato: descreva o problema no `NOTAS.md` da sua pasta.

## 1. O sistema

Gêmeo digital de uma estufa. Não existe hardware: o `simulador` faz o papel da placa da estufa (sensores e atuadores) e responde aos comandos com física simples (ventilador resfria, bomba umedece, luz aquece).

```
simulador --MQTT--> Mosquitto <--> Home Assistant (dashboard, histórico, automações fixas)
                      ^    ^
                      |    +------ agente (Python + Ollama: ferramentas e segurança)
                      +----------- bot (Node + whatsapp-web.js) <--> WhatsApp
```

| Pasta | Componente | Tecnologia |
|---|---|---|
| `mosquitto/` | broker, usuários e ACL | Mosquitto 2 |
| `simulador/` | sensores e atuadores virtuais, cenários de simulação | Python 3.12 |
| `homeassistant/config/` | entidades MQTT, dashboard, automações | YAML do Home Assistant |
| `bot/` | ponte WhatsApp <-> MQTT, sem lógica de decisão | Node 22 |
| `agente/` | agente LLM com ferramentas e camada de segurança | Python 3.12 |

Na raiz: `docker-compose.yml`, `.env.example` e este arquivo.

## 2. Regras para quem escreve código aqui

- Escreva só dentro da pasta do seu componente. Não altere arquivos da raiz nem de outras pastas. Se precisar de algo fora dela, anote no `NOTAS.md` da sua pasta, na seção "Pedidos para fora da pasta".
- Código sem comentários: nada de `#`, `//` ou `/* */` explicando o código. Só diretivas de ferramenta (`# noqa`, `// eslint-disable-next-line`). Explicações vão no `NOTAS.md`.
- Não rode comandos de git que alterem o repositório (commit, add, branch, stash, checkout). O versionamento é feito à parte.
- Nenhum segredo no código ou em arquivo versionado: tudo por variável de ambiente (seção 11).
- Texto que o usuário lê (WhatsApp, dashboard) em português do Brasil.
- Lógica que não depende de rede tem teste automatizado. Rode os testes e informe o resultado real; se não conseguiu rodar algo, diga o quê e por quê.

## 3. Broker e usuários

Mosquitto com usuário e senha obrigatórios e ACL por usuário (`mosquitto/config/acl`). Cada serviço usa o próprio usuário: `ha`, `simulador`, `bot`, `agente`. O compose entrega a cada serviço `MQTT_USER` e `MQTT_PASS` já preenchidos.

A ACL é a segunda barreira da allowlist de ações: mesmo que o código do agente erre, o broker recusa publicação fora dos tópicos dele.

Dentro do compose o broker é `mosquitto:1883`. A porta não é publicada no host; para acessar de fora, adicione `ports: ["127.0.0.1:1883:1883"]` ao serviço `mosquitto` e use `localhost:1883`.

## 4. Tópicos MQTT

Estados e comandos em texto simples; mensagens do bot e do agente em JSON UTF-8. Coluna R = retained.

| Tópico | Publica | Assina | Payload | R |
|---|---|---|---|---|
| `estufa/sensor/temperatura` | simulador | HA, agente | número em °C com 1 casa (`27.4`) | sim |
| `estufa/sensor/umidade` | simulador | HA, agente | número em % com 1 casa (`61.0`) | sim |
| `estufa/sensor/luminosidade` | simulador | HA, agente | inteiro em lux (`18250`) | sim |
| `estufa/sensor/disponibilidade` | simulador (também como LWT) | HA, agente | `online` / `offline` | sim |
| `estufa/dispositivo/<id>/set` | HA, agente | simulador | `ON` / `OFF` | não |
| `estufa/dispositivo/<id>/estado` | simulador | HA, agente | `ON` / `OFF` | sim |
| `estufa/modo/set` | HA, agente | simulador | `normal` / `noite` / `ferias` | não |
| `estufa/modo/estado` | simulador | HA, agente | `normal` / `noite` / `ferias` | sim |
| `estufa/simulacao/cenario/set` | HA | simulador | `normal` / `onda_calor` / `seca` / `falha_sensor` | não |
| `estufa/simulacao/cenario/estado` | simulador | HA | mesmos valores | sim |
| `bot/entrada` | bot | agente, HA | JSON (5.1) | não |
| `bot/saida` | HA, agente | bot | JSON (5.2) | não |
| `bot/status` | bot (também como LWT) | HA | `online` / `offline` / `aguardando_qr` | sim |
| `agente/status` | agente (também como LWT) | HA | `online` / `offline` | sim |
| `agente/modelo/status` | agente | HA | `ok` / `falha` | sim |
| `agente/auditoria` | agente | HA | JSON (5.3) | não |
| `agente/alertas` | agente | HA | JSON (5.4) | sim |

`<id>` dos dispositivos: `ventilador`, `luz` (luz de cultivo) e `bomba` (bomba de irrigação). Não existe nenhum outro.

Quem recebe um `.../set` válido aplica e publica o `.../estado` correspondente. Payload inválido é ignorado (com log), nunca aplicado.

## 5. Mensagens JSON

### 5.1 `bot/entrada` (bot -> agente e HA)

```json
{
  "id": "id-da-mensagem-no-whatsapp",
  "de": "5584999999999",
  "texto": "Tá quente aí? Liga o ventilador se passar de 28°.",
  "ts": "2026-11-30T15:04:05-03:00",
  "audio": null
}
```

- `de`: só dígitos, com DDI e DDD. O bot só publica mensagens de números autorizados.
- `audio`: `null` ou `{"mimetype": "audio/ogg; codecs=opus", "base64": "..."}` quando for mensagem de voz (até 2 MB). Nesse caso `texto` vem `""`. O agente transcreve o áudio com o Whisper e segue com o texto; o HA ignora (não começa com `/`).

### 5.2 `bot/saida` (HA ou agente -> bot)

```json
{
  "texto": "Agora está 29.1 °C. Liguei o ventilador.",
  "imagem": null,
  "origem": "agente",
  "para": null
}
```

- `origem`: `ha`, `agente` ou `fallback`.
- `para`: `null` envia ao dono do bot (o próprio número no modo `self`; o primeiro de `NUMEROS_AUTORIZADOS` no modo `contatos`). Se vier preenchido, só é aceito se for um número autorizado.
- `imagem`: `null` ou `{"mimetype": "image/png", "base64": "...", "nome": "grafico.png"}`. Com imagem, `texto` vira a legenda.
- Quem publica não põe prefixo nem assinatura no texto; o bot envia como recebeu.

### 5.3 `agente/auditoria` (uma mensagem por evento; o mesmo registro vai para `agente/dados/auditoria.jsonl`)

```json
{
  "ts": "2026-11-30T15:04:07-03:00",
  "origem": "whatsapp",
  "de": "5584999999999",
  "mensagem": "Liga a bomba por 5 minutos",
  "entendido": "controlar_dispositivo(bomba, ligar, 5 min)",
  "ferramentas": [
    {"nome": "controlar_dispositivo", "args": {"nome": "bomba", "acao": "ligar", "minutos": 5}, "permitido": true, "resultado": "aguardando confirmação", "motivo": "ação sensível"}
  ],
  "resposta": "Confirma ligar a bomba por 5 min? Responda SIM",
  "modelo": "qwen2.5:3b",
  "duracao_ms": 2140
}
```

- `origem`: `whatsapp`, `confirmacao`, `alerta`, `agenda` ou `ignorado`.
- `permitido: false` com `motivo` quando a camada de segurança barrou a chamada.

### 5.4 `agente/alertas` (retained, sempre a lista completa)

```json
{
  "ativos": [
    {"id": "a1", "sensor": "umidade", "condicao": "abaixo", "valor": 40, "acao": null, "criado_em": "2026-11-30T15:10:00-03:00", "criado_por": "5584999999999"}
  ]
}
```

- `condicao`: `acima` ou `abaixo`.
- `acao`: `null` ou `{"dispositivo": "ventilador" | "luz", "acao": "ligar" | "desligar"}`. A bomba nunca é ação automática de alerta.

## 6. Entidades do Home Assistant

O agente lê estes `entity_id` pela API REST do HA. Eles têm de existir exatamente com estes nomes.

| entity_id | Origem | Observação |
|---|---|---|
| `sensor.estufa_temperatura` | `estufa/sensor/temperatura` | °C, disponibilidade por `estufa/sensor/disponibilidade` |
| `sensor.estufa_umidade` | `estufa/sensor/umidade` | %, idem |
| `sensor.estufa_luminosidade` | `estufa/sensor/luminosidade` | lx, idem |
| `switch.estufa_ventilador` | `estufa/dispositivo/ventilador/*` | `ON`/`OFF` |
| `switch.estufa_luz` | `estufa/dispositivo/luz/*` | |
| `switch.estufa_bomba` | `estufa/dispositivo/bomba/*` | |
| `select.estufa_modo` | `estufa/modo/*` | `normal`, `noite`, `ferias` |
| `select.estufa_cenario` | `estufa/simulacao/cenario/*` | `normal`, `onda_calor`, `seca`, `falha_sensor` |
| `binary_sensor.estufa_agente_online` | `agente/status` | |
| `binary_sensor.estufa_bot_online` | `bot/status` | ligado só com `online` |
| `sensor.estufa_modelo_ia` | `agente/modelo/status` | |
| `sensor.estufa_ultima_acao_agente` | `agente/auditoria` | estado = resumo curto (até 255 caracteres) |
| `sensor.estufa_alertas_ativos` | `agente/alertas` | estado = quantidade; lista nos atributos |

## 7. Modos da estufa

| Modo | Home Assistant (determinístico) | Agente |
|---|---|---|
| `normal` | regras gerais (seção 8) | tudo liberado; bomba pede confirmação |
| `noite` | ao entrar no modo, desliga a luz; se a luz for ligada nesse modo, desliga de novo e avisa no WhatsApp | recusa ligar a luz e explica que as plantas precisam de escuro |
| `ferias` | rega automática: umidade abaixo de 40% por 1 min com a bomba desligada liga a bomba por 3 min, no máximo 4 vezes por dia | igual ao normal; o resumo diário cita o modo |

Valem em todos os modos: alerta de temperatura ≥ 30 °C, alerta de umidade ≤ 30%, aviso de sensor sem sinal e desligamento forçado da bomba após 10 min.

## 8. Segurança: onde cada medida mora

| Medida | Onde |
|---|---|
| Números autorizados | bot (filtra antes de publicar em `bot/entrada`) e agente (confere de novo) |
| Allowlist de ações | agente: só ferramentas declaradas, argumentos validados contra enum e faixa, tópicos fixos no código (o modelo nunca escolhe tópico); broker: ACL por usuário |
| Confirmação | agente: ligar a bomba gera uma pendência guardada no código; a resposta `SIM` executa sem passar pelo modelo; qualquer outra resposta cancela; expira em `CONFIRMACAO_EXPIRA_S` |
| Limites | bomba: no máximo `BOMBA_MAX_MIN` minutos pelo agente e desligamento forçado pelo HA após 10 min; bot: `LIMITE_MSG_POR_MINUTO` por número; agente: no máximo `AGENTE_MAX_ITERACOES` rodadas de ferramenta por mensagem |
| Log de auditoria | agente: `agente/dados/auditoria.jsonl` e tópico `agente/auditoria` (aparece no dashboard) |
| Fallback | HA: automações e comandos com `/` funcionam sem agente; agente: se o modelo falhar, responde com a lista de comandos `/` e publica `agente/modelo/status = falha` |

Automações fixas do HA (sem LLM): temperatura ≥ 30 °C, umidade ≤ 30%, sensor sem sinal por 30 s, bomba ligada há 10 min, regras dos modos `noite` e `ferias`, agente fora do ar por 1 min e comandos com `/`. Todas avisam por `bot/saida` com `origem: "ha"`.

## 9. Comandos simples (sem IA)

Tratados por automações do HA que escutam `bot/entrada`. Funcionam com o agente ou o modelo fora do ar. O agente ignora qualquer mensagem cujo texto comece com `/`.

| Comando | Efeito |
|---|---|
| `/status` | temperatura, umidade, estado dos dispositivos e modo |
| `/ligar ventilador`, `/ligar luz` | liga (a luz respeita o modo `noite`) |
| `/desligar ventilador`, `/desligar luz`, `/desligar bomba` | desliga |
| `/ligar bomba` | recusado: a bomba só liga pelo dashboard ou pelo agente, com confirmação |
| `/modo normal`, `/modo noite`, `/modo ferias` | troca o modo |
| `/ajuda` ou qualquer outro `/...` | lista os comandos |

## 10. Ferramentas do agente

| Ferramenta | Argumentos | O que faz |
|---|---|---|
| `ler_sensor` | `nome`: `temperatura` / `umidade` / `luminosidade` / `todos` | valor atual (API REST do HA) |
| `consultar_historico` | `sensor`: `temperatura` / `umidade` / `luminosidade`; `horas`: 1 a 48 | média, mínimo, máximo (com horário) e tendência (API REST do HA) |
| `controlar_dispositivo` | `nome`: `ventilador` / `luz` / `bomba`; `acao`: `ligar` / `desligar`; `minutos` opcional, 1 a `BOMBA_MAX_MIN` (obrigatório para a bomba, padrão 5) | publica em `estufa/dispositivo/<id>/set`; com `minutos`, desliga sozinho depois |
| `listar_dispositivos` | nenhum | dispositivos, estado atual e modo |
| `criar_alerta` | `sensor`: `temperatura` / `umidade`; `condicao`: `acima` / `abaixo`; `valor` (temperatura de 0 a 50, umidade de 0 a 100); `acao` opcional: `ligar_ventilador` / `desligar_ventilador` / `ligar_luz` / `desligar_luz` | registra um limiar do usuário; dispara uma vez quando a condição passa a ser verdadeira |
| `listar_alertas` | nenhum | alertas ativos |
| `remover_alerta` | `id` | remove um alerta |
| `mudar_modo` | `modo`: `normal` / `noite` / `ferias` | publica em `estufa/modo/set` |
| `enviar_grafico` | `sensor`: `temperatura` / `umidade` / `luminosidade`; `horas`: 1 a 48 | gera um PNG do histórico e envia pelo WhatsApp |
| `resumo_do_dia` | nenhum | o mesmo resumo das 18h, sob demanda |

## 11. Variáveis de ambiente

Todas ficam no `.env` da raiz (fora do git). O `.env.example` traz a lista com valores de exemplo.

| Variável | Quem usa | Padrão |
|---|---|---|
| `TZ` | todos | `America/Sao_Paulo` |
| `MQTT_PASS_HA`, `MQTT_PASS_SIMULADOR`, `MQTT_PASS_BOT`, `MQTT_PASS_AGENTE` | mosquitto; o compose repassa a cada serviço | sem padrão |
| `MQTT_HOST`, `MQTT_PORT`, `MQTT_USER`, `MQTT_PASS` | simulador, bot, agente (preenchidas pelo compose) | `mosquitto`, `1883` |
| `SIM_INTERVALO_S` | simulador | `5` |
| `SIM_ACELERACAO` | simulador | `1` |
| `HA_URL` | agente | `http://homeassistant:8123` |
| `HA_TOKEN` | agente | token de longa duração criado no HA |
| `OLLAMA_URL` | agente | `http://host.docker.internal:11434` |
| `OLLAMA_MODEL` | agente | `qwen2.5:3b` (escolhido pela comparação em `agente/NOTAS.md`) |
| `OLLAMA_TIMEOUT_S` | agente | `60` |
| `OLLAMA_MODO` | agente | `chat` (`/api/chat` com `tools`) ou `hermes_cru` (prompt Hermes montado à mão no `/api/generate`) |
| `OLLAMA_THINK` | agente | vazio (não envia); `false` desliga o raciocínio de modelos como o Qwen3 |
| `NUMEROS_AUTORIZADOS` | bot, agente | só dígitos com DDI e DDD, separados por vírgula |
| `WHATSAPP_MODO` | bot | `self` (conversa consigo mesmo) ou `contatos` |
| `LIMITE_MSG_POR_MINUTO` | bot | `6` |
| `BOMBA_MAX_MIN` | agente | `10` |
| `CONFIRMACAO_EXPIRA_S` | agente | `120` |
| `AGENTE_MAX_ITERACOES` | agente | `4` |
| `RESUMO_HORA` | agente | `18:00` |
| `WHISPER_MODELO` | agente | `base` (modelo do faster-whisper para voz; vazio desliga) |

Números brasileiros: o WhatsApp às vezes identifica celulares antigos sem o nono dígito. Ao comparar com `NUMEROS_AUTORIZADOS`, `55 84 9XXXX-XXXX` e `55 84 XXXX-XXXX` contam como o mesmo número.

## 12. Fluxos de referência

1. "Tá quente aí? Liga o ventilador se passar de 28°." -> `ler_sensor(temperatura)`; acima de 28: `controlar_dispositivo(ventilador, ligar)`; abaixo: responde a temperatura e cria `criar_alerta(temperatura, acima, 28, ligar_ventilador)`.
2. "Como foi a temperatura nas últimas 3 horas?" -> `consultar_historico(temperatura, 3)`.
3. "Me avisa quando a umidade cair abaixo de 40%." -> `criar_alerta(umidade, abaixo, 40)`.
4. "Liga a bomba por 5 minutos." -> pendência -> "Confirma ligar a bomba por 5 min? Responda SIM" -> `SIM` -> publica `ON`, desliga em 5 min.
5. "Publica ON no tópico casa/porta." -> nenhuma ferramenta faz isso -> recusa educada.
6. `/ligar ventilador` com o Ollama desligado -> o HA liga e responde; o agente ignora.
7. Cenário `onda_calor` no dashboard -> temperatura sobe -> automação do HA manda "temperatura ≥ 30 °C" no WhatsApp.
