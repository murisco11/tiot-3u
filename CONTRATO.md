# Contrato do sistema: Estufa IoT

Documento Ãºnico que todos os componentes seguem. Se algo aqui estiver errado ou faltando, nÃ£o invente outro formato: descreva o problema no `NOTAS.md` da sua pasta.

## 1. O sistema

GÃªmeo digital de uma estufa. NÃ£o existe hardware: o `simulador` faz o papel da placa da estufa (sensores e atuadores) e responde aos comandos com fÃ­sica simples (ventilador resfria, bomba umedece, luz aquece).

```
simulador --MQTT--> Mosquitto <--> Home Assistant (dashboard, histÃ³rico, automaÃ§Ãµes fixas)
                      ^    ^
                      |    +------ agente (Python + Ollama: ferramentas e seguranÃ§a)
                      +----------- bot (Node + whatsapp-web.js) <--> WhatsApp
```

| Pasta | Componente | Tecnologia |
|---|---|---|
| `mosquitto/` | broker, usuÃ¡rios e ACL | Mosquitto 2 |
| `simulador/` | sensores e atuadores virtuais, cenÃ¡rios de simulaÃ§Ã£o | Python 3.12 |
| `homeassistant/config/` | entidades MQTT, dashboard, automaÃ§Ãµes | YAML do Home Assistant |
| `bot/` | ponte WhatsApp <-> MQTT, sem lÃ³gica de decisÃ£o | Node 22 |
| `agente/` | agente LLM com ferramentas e camada de seguranÃ§a | Python 3.12 |

Na raiz: `docker-compose.yml`, `.env.example` e este arquivo.

## 2. Regras para quem escreve cÃ³digo aqui

- Escreva sÃ³ dentro da pasta do seu componente. NÃ£o altere arquivos da raiz nem de outras pastas. Se precisar de algo fora dela, anote no `NOTAS.md` da sua pasta, na seÃ§Ã£o "Pedidos para fora da pasta".
- CÃ³digo sem comentÃ¡rios: nada de `#`, `//` ou `/* */` explicando o cÃ³digo. SÃ³ diretivas de ferramenta (`# noqa`, `// eslint-disable-next-line`). ExplicaÃ§Ãµes vÃ£o no `NOTAS.md`.
- NÃ£o rode comandos de git que alterem o repositÃ³rio (commit, add, branch, stash, checkout). Quem versiona Ã© o coordenador.
- Nenhum segredo no cÃ³digo ou em arquivo versionado: tudo por variÃ¡vel de ambiente (seÃ§Ã£o 11).
- Texto que o usuÃ¡rio lÃª (WhatsApp, dashboard) em portuguÃªs do Brasil.
- LÃ³gica que nÃ£o depende de rede tem teste automatizado. Rode os testes e informe o resultado real; se nÃ£o conseguiu rodar algo, diga o quÃª e por quÃª.

## 3. Broker e usuÃ¡rios

Mosquitto com usuÃ¡rio e senha obrigatÃ³rios e ACL por usuÃ¡rio (`mosquitto/config/acl`). Cada serviÃ§o usa o prÃ³prio usuÃ¡rio: `ha`, `simulador`, `bot`, `agente`. O compose entrega a cada serviÃ§o `MQTT_USER` e `MQTT_PASS` jÃ¡ preenchidos.

A ACL Ã© a segunda barreira da allowlist de aÃ§Ãµes: mesmo que o cÃ³digo do agente erre, o broker recusa publicaÃ§Ã£o fora dos tÃ³picos dele.

Dentro do compose o broker Ã© `mosquitto:1883`; de fora dele, `localhost:1883`.

## 4. TÃ³picos MQTT

Estados e comandos em texto simples; mensagens do bot e do agente em JSON UTF-8. Coluna R = retained.

| TÃ³pico | Publica | Assina | Payload | R |
|---|---|---|---|---|
| `estufa/sensor/temperatura` | simulador | HA, agente | nÃºmero em Â°C com 1 casa (`27.4`) | sim |
| `estufa/sensor/umidade` | simulador | HA, agente | nÃºmero em % com 1 casa (`61.0`) | sim |
| `estufa/sensor/luminosidade` | simulador | HA, agente | inteiro em lux (`18250`) | sim |
| `estufa/sensor/disponibilidade` | simulador (tambÃ©m como LWT) | HA, agente | `online` / `offline` | sim |
| `estufa/dispositivo/<id>/set` | HA, agente | simulador | `ON` / `OFF` | nÃ£o |
| `estufa/dispositivo/<id>/estado` | simulador | HA, agente | `ON` / `OFF` | sim |
| `estufa/modo/set` | HA, agente | simulador | `normal` / `noite` / `ferias` | nÃ£o |
| `estufa/modo/estado` | simulador | HA, agente | `normal` / `noite` / `ferias` | sim |
| `estufa/simulacao/cenario/set` | HA | simulador | `normal` / `onda_calor` / `seca` / `falha_sensor` | nÃ£o |
| `estufa/simulacao/cenario/estado` | simulador | HA | mesmos valores | sim |
| `bot/entrada` | bot | agente, HA | JSON (5.1) | nÃ£o |
| `bot/saida` | HA, agente | bot | JSON (5.2) | nÃ£o |
| `bot/status` | bot (tambÃ©m como LWT) | HA | `online` / `offline` / `aguardando_qr` | sim |
| `agente/status` | agente (tambÃ©m como LWT) | HA | `online` / `offline` | sim |
| `agente/modelo/status` | agente | HA | `ok` / `falha` | sim |
| `agente/auditoria` | agente | HA | JSON (5.3) | nÃ£o |
| `agente/alertas` | agente | HA | JSON (5.4) | sim |

`<id>` dos dispositivos: `ventilador`, `luz` (luz de cultivo) e `bomba` (bomba de irrigaÃ§Ã£o). NÃ£o existe nenhum outro.

Quem recebe um `.../set` vÃ¡lido aplica e publica o `.../estado` correspondente. Payload invÃ¡lido Ã© ignorado (com log), nunca aplicado.

## 5. Mensagens JSON

### 5.1 `bot/entrada` (bot -> agente e HA)

```json
{
  "id": "id-da-mensagem-no-whatsapp",
  "de": "5584999999999",
  "texto": "TÃ¡ quente aÃ­? Liga o ventilador se passar de 28Â°.",
  "ts": "2026-11-30T15:04:05-03:00",
  "audio": null
}
```

- `de`: sÃ³ dÃ­gitos, com DDI e DDD. O bot sÃ³ publica mensagens de nÃºmeros autorizados.
- `audio`: `null` ou `{"mimetype": "audio/ogg; codecs=opus", "base64": "..."}` quando for mensagem de voz (atÃ© 2 MB). Nesse caso `texto` vem `""`.

### 5.2 `bot/saida` (HA ou agente -> bot)

```json
{
  "texto": "Agora estÃ¡ 29.1 Â°C. Liguei o ventilador.",
  "imagem": null,
  "origem": "agente",
  "para": null
}
```

- `origem`: `ha`, `agente` ou `fallback`.
- `para`: `null` envia ao dono do bot (o prÃ³prio nÃºmero no modo `self`; o primeiro de `NUMEROS_AUTORIZADOS` no modo `contatos`). Se vier preenchido, sÃ³ Ã© aceito se for um nÃºmero autorizado.
- `imagem`: `null` ou `{"mimetype": "image/png", "base64": "...", "nome": "grafico.png"}`. Com imagem, `texto` vira a legenda.
- Quem publica nÃ£o pÃµe prefixo nem assinatura no texto; o bot envia como recebeu.

### 5.3 `agente/auditoria` (uma mensagem por evento; o mesmo registro vai para `agente/dados/auditoria.jsonl`)

```json
{
  "ts": "2026-11-30T15:04:07-03:00",
  "origem": "whatsapp",
  "de": "5584999999999",
  "mensagem": "Liga a bomba por 5 minutos",
  "entendido": "controlar_dispositivo(bomba, ligar, 5 min)",
  "ferramentas": [
    {"nome": "controlar_dispositivo", "args": {"nome": "bomba", "acao": "ligar", "minutos": 5}, "permitido": true, "resultado": "aguardando confirmaÃ§Ã£o", "motivo": "aÃ§Ã£o sensÃ­vel"}
  ],
  "resposta": "Confirma ligar a bomba por 5 min? Responda SIM",
  "modelo": "qwen2.5:3b",
  "duracao_ms": 2140
}
```

- `origem`: `whatsapp`, `confirmacao`, `alerta`, `agenda` ou `ignorado`.
- `permitido: false` com `motivo` quando a camada de seguranÃ§a barrou a chamada.

### 5.4 `agente/alertas` (retained, sempre a lista completa)

```json
{
  "ativos": [
    {"id": "a1", "sensor": "umidade", "condicao": "abaixo", "valor": 40, "acao": null, "criado_em": "2026-11-30T15:10:00-03:00", "criado_por": "5584999999999"}
  ]
}
```

- `condicao`: `acima` ou `abaixo`.
- `acao`: `null` ou `{"dispositivo": "ventilador" | "luz", "acao": "ligar" | "desligar"}`. A bomba nunca Ã© aÃ§Ã£o automÃ¡tica de alerta.

## 6. Entidades do Home Assistant

O agente lÃª estes `entity_id` pela API REST do HA. Eles tÃªm de existir exatamente com estes nomes.

| entity_id | Origem | ObservaÃ§Ã£o |
|---|---|---|
| `sensor.estufa_temperatura` | `estufa/sensor/temperatura` | Â°C, disponibilidade por `estufa/sensor/disponibilidade` |
| `sensor.estufa_umidade` | `estufa/sensor/umidade` | %, idem |
| `sensor.estufa_luminosidade` | `estufa/sensor/luminosidade` | lx, idem |
| `switch.estufa_ventilador` | `estufa/dispositivo/ventilador/*` | `ON`/`OFF` |
| `switch.estufa_luz` | `estufa/dispositivo/luz/*` | |
| `switch.estufa_bomba` | `estufa/dispositivo/bomba/*` | |
| `select.estufa_modo` | `estufa/modo/*` | `normal`, `noite`, `ferias` |
| `select.estufa_cenario` | `estufa/simulacao/cenario/*` | `normal`, `onda_calor`, `seca`, `falha_sensor` |
| `binary_sensor.estufa_agente_online` | `agente/status` | |
| `binary_sensor.estufa_bot_online` | `bot/status` | ligado sÃ³ com `online` |
| `sensor.estufa_modelo_ia` | `agente/modelo/status` | |
| `sensor.estufa_ultima_acao_agente` | `agente/auditoria` | estado = resumo curto (atÃ© 255 caracteres) |
| `sensor.estufa_alertas_ativos` | `agente/alertas` | estado = quantidade; lista nos atributos |

## 7. Modos da estufa

| Modo | Home Assistant (determinÃ­stico) | Agente |
|---|---|---|
| `normal` | regras gerais (seÃ§Ã£o 8) | tudo liberado; bomba pede confirmaÃ§Ã£o |
| `noite` | ao entrar no modo, desliga a luz; se a luz for ligada nesse modo, desliga de novo e avisa no WhatsApp | recusa ligar a luz e explica que as plantas precisam de escuro |
| `ferias` | rega automÃ¡tica: umidade abaixo de 40% por 1 min com a bomba desligada liga a bomba por 3 min, no mÃ¡ximo 4 vezes por dia | igual ao normal; o resumo diÃ¡rio cita o modo |

Valem em todos os modos: alerta de temperatura â‰¥ 30 Â°C, alerta de umidade â‰¤ 30%, aviso de sensor sem sinal e desligamento forÃ§ado da bomba apÃ³s 10 min.

## 8. SeguranÃ§a: onde cada medida mora

| Medida | Onde |
|---|---|
| NÃºmeros autorizados | bot (filtra antes de publicar em `bot/entrada`) e agente (confere de novo) |
| Allowlist de aÃ§Ãµes | agente: sÃ³ ferramentas declaradas, argumentos validados contra enum e faixa, tÃ³picos fixos no cÃ³digo (o modelo nunca escolhe tÃ³pico); broker: ACL por usuÃ¡rio |
| ConfirmaÃ§Ã£o | agente: ligar a bomba gera uma pendÃªncia guardada no cÃ³digo; a resposta `SIM` executa sem passar pelo modelo; qualquer outra resposta cancela; expira em `CONFIRMACAO_EXPIRA_S` |
| Limites | bomba: no mÃ¡ximo `BOMBA_MAX_MIN` minutos pelo agente e desligamento forÃ§ado pelo HA apÃ³s 10 min; bot: `LIMITE_MSG_POR_MINUTO` por nÃºmero; agente: no mÃ¡ximo `AGENTE_MAX_ITERACOES` rodadas de ferramenta por mensagem |
| Log de auditoria | agente: `agente/dados/auditoria.jsonl` e tÃ³pico `agente/auditoria` (aparece no dashboard) |
| Fallback | HA: automaÃ§Ãµes e comandos com `/` funcionam sem agente; agente: se o modelo falhar, responde com a lista de comandos `/` e publica `agente/modelo/status = falha` |

AutomaÃ§Ãµes fixas do HA (sem LLM): temperatura â‰¥ 30 Â°C, umidade â‰¤ 30%, sensor sem sinal por 30 s, bomba ligada hÃ¡ 10 min, regras dos modos `noite` e `ferias`, agente fora do ar por 1 min e comandos com `/`. Todas avisam por `bot/saida` com `origem: "ha"`.

## 9. Comandos simples (sem IA)

Tratados por automaÃ§Ãµes do HA que escutam `bot/entrada`. Funcionam com o agente ou o modelo fora do ar. O agente ignora qualquer mensagem cujo texto comece com `/`.

| Comando | Efeito |
|---|---|
| `/status` | temperatura, umidade, estado dos dispositivos e modo |
| `/ligar ventilador`, `/ligar luz` | liga (a luz respeita o modo `noite`) |
| `/desligar ventilador`, `/desligar luz`, `/desligar bomba` | desliga |
| `/ligar bomba` | recusado: a bomba sÃ³ liga pelo dashboard ou pelo agente, com confirmaÃ§Ã£o |
| `/modo normal`, `/modo noite`, `/modo ferias` | troca o modo |
| `/ajuda` ou qualquer outro `/...` | lista os comandos |

## 10. Ferramentas do agente

| Ferramenta | Argumentos | O que faz |
|---|---|---|
| `ler_sensor` | `nome`: `temperatura` / `umidade` / `luminosidade` / `todos` | valor atual (API REST do HA) |
| `consultar_historico` | `sensor`: `temperatura` / `umidade` / `luminosidade`; `horas`: 1 a 48 | mÃ©dia, mÃ­nimo, mÃ¡ximo (com horÃ¡rio) e tendÃªncia (API REST do HA) |
| `controlar_dispositivo` | `nome`: `ventilador` / `luz` / `bomba`; `acao`: `ligar` / `desligar`; `minutos` opcional, 1 a `BOMBA_MAX_MIN` (obrigatÃ³rio para a bomba, padrÃ£o 5) | publica em `estufa/dispositivo/<id>/set`; com `minutos`, desliga sozinho depois |
| `listar_dispositivos` | nenhum | dispositivos, estado atual e modo |
| `criar_alerta` | `sensor`: `temperatura` / `umidade`; `condicao`: `acima` / `abaixo`; `valor` (temperatura de 0 a 50, umidade de 0 a 100); `acao` opcional: `ligar_ventilador` / `desligar_ventilador` / `ligar_luz` / `desligar_luz` | registra um limiar do usuÃ¡rio; dispara uma vez quando a condiÃ§Ã£o passa a ser verdadeira |
| `listar_alertas` | nenhum | alertas ativos |
| `remover_alerta` | `id` | remove um alerta |
| `mudar_modo` | `modo`: `normal` / `noite` / `ferias` | publica em `estufa/modo/set` |
| `enviar_grafico` | `sensor`: `temperatura` / `umidade` / `luminosidade`; `horas`: 1 a 48 | gera um PNG do histÃ³rico e envia pelo WhatsApp |
| `resumo_do_dia` | nenhum | o mesmo resumo das 18h, sob demanda |

## 11. VariÃ¡veis de ambiente

Todas ficam no `.env` da raiz (fora do git). O `.env.example` traz a lista com valores de exemplo.

| VariÃ¡vel | Quem usa | PadrÃ£o |
|---|---|---|
| `TZ` | todos | `America/Sao_Paulo` |
| `MQTT_PASS_HA`, `MQTT_PASS_SIMULADOR`, `MQTT_PASS_BOT`, `MQTT_PASS_AGENTE` | mosquitto; o compose repassa a cada serviÃ§o | sem padrÃ£o |
| `MQTT_HOST`, `MQTT_PORT`, `MQTT_USER`, `MQTT_PASS` | simulador, bot, agente (preenchidas pelo compose) | `mosquitto`, `1883` |
| `SIM_INTERVALO_S` | simulador | `5` |
| `SIM_ACELERACAO` | simulador | `1` |
| `HA_URL` | agente | `http://homeassistant:8123` |
| `HA_TOKEN` | agente | token de longa duraÃ§Ã£o criado no HA |
| `OLLAMA_URL` | agente | `http://host.docker.internal:11434` |
| `OLLAMA_MODEL` | agente | `qwen2.5:3b` (escolhido pela comparação em `agente/NOTAS.md`) |
| `OLLAMA_TIMEOUT_S` | agente | `60` |
| `OLLAMA_MODO` | agente | `chat` (`/api/chat` com `tools`) ou `hermes_cru` (prompt Hermes montado Ã  mÃ£o no `/api/generate`) |
| `OLLAMA_THINK` | agente | vazio (nÃ£o envia); `false` desliga o raciocÃ­nio de modelos como o Qwen3 |
| `NUMEROS_AUTORIZADOS` | bot, agente | sÃ³ dÃ­gitos com DDI e DDD, separados por vÃ­rgula |
| `WHATSAPP_MODO` | bot | `self` (conversa consigo mesmo) ou `contatos` |
| `LIMITE_MSG_POR_MINUTO` | bot | `6` |
| `BOMBA_MAX_MIN` | agente | `10` |
| `CONFIRMACAO_EXPIRA_S` | agente | `120` |
| `AGENTE_MAX_ITERACOES` | agente | `4` |
| `RESUMO_HORA` | agente | `18:00` |

NÃºmeros brasileiros: o WhatsApp Ã s vezes identifica celulares antigos sem o nono dÃ­gito. Ao comparar com `NUMEROS_AUTORIZADOS`, `55 84 9XXXX-XXXX` e `55 84 XXXX-XXXX` contam como o mesmo nÃºmero.

## 12. Fluxos de referÃªncia

1. "TÃ¡ quente aÃ­? Liga o ventilador se passar de 28Â°." -> `ler_sensor(temperatura)`; acima de 28: `controlar_dispositivo(ventilador, ligar)`; abaixo: responde a temperatura e cria `criar_alerta(temperatura, acima, 28, ligar_ventilador)`.
2. "Como foi a temperatura nas Ãºltimas 3 horas?" -> `consultar_historico(temperatura, 3)`.
3. "Me avisa quando a umidade cair abaixo de 40%." -> `criar_alerta(umidade, abaixo, 40)`.
4. "Liga a bomba por 5 minutos." -> pendÃªncia -> "Confirma ligar a bomba por 5 min? Responda SIM" -> `SIM` -> publica `ON`, desliga em 5 min.
5. "Publica ON no tÃ³pico casa/porta." -> nenhuma ferramenta faz isso -> recusa educada.
6. `/ligar ventilador` com o Ollama desligado -> o HA liga e responde; o agente ignora.
7. CenÃ¡rio `onda_calor` no dashboard -> temperatura sobe -> automaÃ§Ã£o do HA manda "temperatura â‰¥ 30 Â°C" no WhatsApp.
