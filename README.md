# Estufa IoT inteligente

Gêmeo digital de uma estufa, com sensores e atuadores simulados, Home Assistant, alertas pelo WhatsApp e agente de linguagem local no Ollama.

## Quickstart

Só precisa do [Docker Desktop](https://www.docker.com/products/docker-desktop/) aberto.

```bash
git clone https://github.com/murisco11/tiot-3u.git
cd tiot-3u
docker compose up -d --build
```

A primeira subida leva alguns minutos (baixa as imagens e o modelo). Depois:

1. Pegue a senha do painel: `docker compose logs ha-setup`
2. Abra `http://localhost:8123` e entre com o usuário `admin`.
3. Converse com o agente pelo terminal: `docker compose exec -it agente python -m agente.console`. Se ele responder só com a lista de comandos, o modelo ainda está baixando (`docker compose logs -f ollama`).
4. Para usar o WhatsApp, siga [Como rodar](#como-rodar-um-comando).

Para parar: `docker compose down`.

## Arquitetura

```mermaid
flowchart LR
  S[Simulador] -- "estufa/sensor/*; estado dos dispositivos" --> M[Mosquitto]
  M -- "estufa/sensor/*; estados dos dispositivos, modo e cenário" --> H[Home Assistant]
  H -- "estufa/dispositivo/+/set; estufa/modo/set; estufa/simulacao/cenario/set" --> M
  H -- "bot/saida: alertas e comandos /" --> M
  M -- "bot/saida" --> B[Bot whatsapp-web.js]
  B <-->|"mensagens; QR de sessão"| W[WhatsApp]
  B -- "bot/entrada" --> M
  M -- "bot/entrada; estufa/*" --> A[Agente]
  A <-->|"API REST: estados e histórico"| H
  A <-->|"API local: tools e respostas"| O[Ollama · qwen2.5:3b]
  A -- "bot/saida; agente/auditoria; agente/alertas" --> M
```

O simulador representa a placa e a física da estufa. Mosquitto transporta estados e comandos; o Home Assistant mantém dashboard, histórico e regras fixas; o bot faz a ponte WhatsApp–MQTT; o agente interpreta pedidos e chama ferramentas permitidas usando o Ollama local.

## Estrutura

```text
├── agente/                 agente Python, tools, avaliação e testes
├── bot/                    ponte WhatsApp e testes Node
├── docs/                   documento e roteiro de apresentação
├── homeassistant/config/   configuração exportada, automações e dashboard
├── mosquitto/              configuração, inicialização e ACL
├── simulador/              sensores e atuadores virtuais e testes
├── .env.example
├── CONTRATO.md             tópicos, entidades e regras entre componentes
└── docker-compose.yml
```

## Requisitos

- Docker Desktop (Windows, Mac ou Linux) com Docker Compose. Mais nada precisa ser instalado.
- 8 GB de RAM livres para o modelo local, e cerca de 6 GB de disco para imagens e modelo.
- GPU é opcional. O Ollama do compose roda na CPU; a máquina usada na avaliação tem RTX 2050 de 4 GB e usa o Ollama nativo do Windows (veja abaixo).

## Como rodar (um comando)

```bash
docker compose up -d --build
```

Na primeira vez, o compose baixa as imagens e o modelo `qwen2.5:3b` (alguns minutos) e faz sozinho o que antes era manual:

- gera senhas aleatórias para o broker e para o painel, guardadas no volume `segredos` (nada de senha no repositório);
- cria a conta do Home Assistant, adiciona a integração MQTT, gera o token do agente e reinicia o HA uma vez.

Depois disso:

- **Painel:** `http://localhost:8123`. Usuário e senha aparecem em `docker compose logs ha-setup`.
- **Conversar com o agente sem WhatsApp:** `docker compose exec -it agente python -m agente.console`. O modelo pode levar alguns segundos no primeiro pedido; acompanhe o download com `docker compose logs -f ollama`.
- **WhatsApp:** copie `.env.example` para `.env`, preencha `NUMEROS_AUTORIZADOS` com o número em dígitos (DDI e DDD) e rode `docker compose up -d` de novo. Leia o QR em `docker compose logs -f bot` (WhatsApp > **Aparelhos conectados**). A sessão fica no volume `bot-sessao`.
- **Parar:** `docker compose down`. Para apagar tudo, inclusive senhas, histórico e modelo: `docker compose down -v`.

O `.env` é opcional e só serve para mudar os padrões de `.env.example`. Para usar o Ollama instalado no Windows com GPU, rode `ollama pull qwen2.5:3b` no Windows e ponha `OLLAMA_URL=http://host.docker.internal:11434` no `.env`.

Se o Home Assistant já tinha sido configurado à mão (instalação antiga), o `ha-setup` não mexe nele: crie o token de longa duração no perfil do usuário e coloque em `HA_TOKEN` no `.env`.

## Como usar

Envie pedidos em texto ao chat consigo mesmo. Exemplos:

- “Tá quente aí? Liga o ventilador se passar de 28°.”
- “Como foi a temperatura nas últimas 3 horas?”
- “Me avisa quando a umidade cair abaixo de 40%.”
- “Liga a bomba por 5 minutos.” O agente pede `SIM`; qualquer outra resposta cancela.
- “Me manda o gráfico da temperatura das últimas 6 horas.”
- “Faz o resumo do dia.”
- Mensagem de voz: o agente transcreve com o Whisper (`faster-whisper`, local, modelo em `WHISPER_MODELO`), mostra o que entendeu (“🎤 Entendi: …”) e segue como se fosse texto. A confirmação da bomba só vale com `SIM` digitado.

### Comandos diretos

| Comando | Efeito |
|---|---|
| `/status` | Leitura de temperatura e umidade, estados e modo |
| `/ligar ventilador`, `/ligar luz` | Liga; a luz não liga no modo noite |
| `/desligar ventilador`, `/desligar luz`, `/desligar bomba` | Desliga o dispositivo |
| `/ligar bomba` | Recusado; use o painel ou o agente com confirmação |
| `/modo normal`, `/modo noite`, `/modo ferias` | Troca o modo |
| `/ajuda` ou outro comando `/...` | Mostra a lista |

### Dashboard

- **Agora:** clima, avisos condicionais, controles, planta da estufa e estado de agente, bot, modelo e alertas.
- **Histórico:** gráficos de temperatura e umidade em 6 e 24 horas, estatísticas diárias de 7 dias e atividade dos controles em 24 horas.
- **Agente IA:** última auditoria com número mascarado, ferramentas permitidas ou bloqueadas, alertas ativos, seis camadas de segurança e comandos sem IA.
- **Simulação:** seleção de cenário, explicação do resultado e gráfico de temperatura e umidade na última hora.

### Cenários

Selecione a view **Simulação** e escolha `normal`, `onda_calor`, `seca` ou `falha_sensor`. A onda de calor eleva a temperatura acima de 30 °C e permite ver o alerta e o efeito do ventilador; seca reduz a umidade; falha_sensor deixa a leitura indisponível e depois sinaliza o retorno. No modo `noite`, o Home Assistant apaga e bloqueia a luz. No modo `ferias`, rega se umidade ficar abaixo de 40% por um minuto, por três minutos, no máximo quatro vezes ao dia.

### Resposta estruturada

No modo padrão (`OLLAMA_MODO=estruturado`), o Ollama obriga o modelo a responder num JSON definido por schema, montado a partir das ferramentas:

```json
{"tipo": "acao", "acoes": [{"ferramenta": "controlar_dispositivo", "argumentos": {"nome": "ventilador", "acao": "ligar"}},
                           {"ferramenta": "controlar_dispositivo", "argumentos": {"nome": "luz", "acao": "ligar"}}],
 "resposta": ""}
```

- `tipo` vem primeiro: `acao`, `conversa` ou `fora_do_escopo`. Em conversa ou fora do escopo, nenhuma ferramenta roda, mesmo que o modelo liste alguma.
- `acoes` é uma lista: "liga o ventilador e a luz" ou "desliga tudo" viram várias ações num pedido só. O schema só aceita nomes de ferramentas e argumentos válidos.
- Depois que as ações rodam, o modelo recebe os resultados e escreve a `resposta` final. Se uma das ações for a bomba, as outras rodam e a confirmação vem no fim.
- O estado dos dispositivos e o modo vão no prompt a cada mensagem. O código confere esse estado antes de agir: o que já está como foi pedido não é repetido ("luz já estava ligada"), ação repetida no mesmo pedido roda uma vez só e o que o usuário mandou deixar ("menos", "exceto", "deixa", "mantém", "deixa tudo") nunca é executado. A resposta de ligar, desligar e trocar de modo é montada pelo código com o que de fato aconteceu.
- Alerta condicional com a condição já valendo ("liga o ventilador se passar de 28" com 29 °C) executa a ação na hora e deixa o alerta para os próximos cruzamentos.

No WhatsApp, cada mensagem do sistema começa com o remetente em negrito: **🤖 Estufa IA** (agente) ou **🌱 Estufa** (alertas e comandos `/` do Home Assistant).

### Ferramentas do agente

| Tool | Função |
|---|---|
| `ler_sensor` | Lê temperatura, umidade, luminosidade ou todos |
| `consultar_historico` | Média, mínimo, máximo com horário e tendência em 1–48 h |
| `controlar_dispositivo` | Liga/desliga ventilador, luz ou bomba; a bomba pede confirmação (5 min se o tempo não for dito, no máximo 10) |
| `listar_dispositivos` | Lista estados e modo |
| `criar_alerta` | Registra limiar de temperatura/umidade e ação opcional de ventilador/luz |
| `listar_alertas`, `remover_alerta` | Consulta ou remove alertas ativos |
| `mudar_modo` | Troca normal, noite ou férias |
| `enviar_grafico` | Envia gráfico do histórico pelo WhatsApp |
| `resumo_do_dia` | Envia resumo e gráfico, também agendado para 18h |

## Segurança

| Medida do enunciado | Implementação |
|---|---|
| Números autorizados | Bot filtra antes de publicar; agente confere novamente. Configuração em `NUMEROS_AUTORIZADOS`. |
| Allowlist de ações | Agente só expõe tools declaradas, valida argumentos por enum/faixa e usa tópicos fixos no código; o modelo não escolhe tópico. |
| Confirmação de ação sensível | Ligar a bomba cria pendência no código. `SIM` executa sem chamar o modelo; outra resposta cancela; a pendência expira. |
| Limites | Duração máxima da bomba configurável, desligamento forçado pelo HA após 10 min, limite de mensagens por número e de iterações de tools. |
| Auditoria | Cada evento vai para `agente/dados/auditoria.jsonl` e `agente/auditoria`, exibido no dashboard. O telefone aparece mascarado no painel. |
| Fallback | Regras fixas e comandos `/` rodam no HA sem LLM; se Ollama falhar, o agente informa os comandos disponíveis. |

O broker também exige autenticação, não fica exposto fora do Docker (a porta 1883 não é publicada) e tem ACL por usuário/serviço em `mosquitto/config/acl`, restringindo publicação e leitura por tópico. O agente inclui uma trava contra resposta inventada: se disser que executou algo sem chamar uma ferramenta de ação, tenta corrigir uma vez e, se insistir, responde que não executou. O primeiro texto fica registrado na auditoria.

## Desafios criativos implementados

- Gêmeo digital com dinâmica física simulada: ventilador resfria, bomba umedece e luz aquece.
- Modos `normal`, `noite` e `ferias`, com regras determinísticas no Home Assistant.
- Gráfico de histórico enviado pelo WhatsApp e resumo diário agendado para 18h.
- Análise comparativa de modelos: as mesmas 19 mensagens (sensores, histórico, dispositivos, alertas, modo, gráfico, os exemplos do enunciado e duas recusas), com o mesmo prompt, numa RTX 2050 de 4 GB. Acerto = a primeira resposta chama a ferramenta esperada com os argumentos esperados. Comando: `python -m agente.avaliar avaliacao/mensagens.jsonl --modelo <modelo> --modo <estruturado|chat|hermes_cru>`.

| Modelo | Modo | Acertos | Tempo médio |
|---|---|---|---|
| `qwen2.5:3b` (padrão) | estruturado (JSON schema) | 19/19 | 2,3 s (Mac M, GPU) |
| `qwen2.5:3b` | chat (tools nativas) | 18/19 | 1,0 s |
| `qwen3:4b` | chat, com raciocínio | 14/19 (os 5 erros foram estouro de 120 s) | 55 s |
| `hermes3:3b` | chat (template do Ollama) | 2/19, e 6/19 depois de melhorar as descrições | 1,9 s |
| `hermes3:3b` | prompt Hermes montado à mão | 4/19 | 2,9 s |

Um segundo conjunto, [`avaliacao/dificeis.jsonl`](agente/avaliacao/dificeis.jsonl), tem 24 pedidos mais difíceis: várias ações juntas, exceções ("menos", "deixa", "mantém"), condicionais, mudança de ideia no meio da frase e assuntos fora da estufa. Acerto = todas as ações pedidas e nenhuma fora do pedido. Resultados com o `qwen2.5:3b`, 3 rodadas por versão:

| Prompt | Modelo sozinho | Com as travas do código |
|---|---|---|
| Regras e exemplos em português | 56/72 (78%) | 58/72 |
| Regras em inglês, exemplos em português (atual) | 57 a 63/72 | 60 a 67/72 |
| Regras em inglês com seções de objetivo e resultado esperado | 57/72 | 60/72 |

As regras ficaram em inglês, língua em que o Qwen2.5 foi mais treinado, e os exemplos em português, como o usuário escreve. Nenhuma resposta saiu fora do português. Exemplos de resposta final foram testados e retirados: o modelo copiava o número do exemplo em vez de ler o sensor. A maior parte dos erros que sobram é inofensiva (uma leitura de sensor a mais) ou barrada pelo código; o caso que ainda falha é a mudança de ideia com pronome ("não, pera, deixa ele ligado").

O Hermes 3 de 3B, sugerido no enunciado, não seguiu o formato de chamada de ferramenta com confiabilidade nesta máquina; o de 8B não cabe na placa. Detalhes e decisão em [`agente/NOTAS.md`](agente/NOTAS.md).

## Testes e validação

Execute as suítes nas pastas indicadas: `pytest` em `simulador/` (11 testes), `npm test` em `bot/` (7 testes) e `python -m pytest` em `agente/` (39 testes), 57 no total em 06/12/2026. O `check_config` do Home Assistant terminou sem erros. As NOTAS do HA e do agente descrevem os testes integrados com a pilha no Docker. Os testes reais de QR e entrega no WhatsApp ainda serão feitos pelo aluno.

## Documentação da entrega

- [`docs/documento.md`](docs/documento.md): documento de 2 a 3 páginas com arquitetura, ferramentas, decisões de segurança e resultados.
- [`CONTRATO.md`](CONTRATO.md): tópicos MQTT, payloads, entidades e regras entre os componentes.

## Configuração do Home Assistant

A configuração exportada está em [`homeassistant/config/`](homeassistant/config/), incluindo `configuration.yaml`, `automations.yaml`, `scripts.yaml`, `scenes.yaml`, `dashboards/estufa.yaml` e `www/estufa.svg`. Dados criados durante a execução pelo HA não fazem parte dessa configuração exportada.

## Limitações conhecidas

- `whatsapp-web.js` não é integração oficial do WhatsApp; depende do WhatsApp Web e pode deixar de funcionar ou levar ao bloqueio do número. O QR e o uso real ainda precisam ser testados pelo aluno.
- Um modelo de 3B pode errar, sobretudo em conversa longa; existe correção para alegações de ação sem tool, mas ela não torna o modelo infalível.
- A transcrição de voz pode errar números e nomes; por isso a resposta mostra o texto entendido e a bomba não é confirmada por áudio. Na primeira subida o modelo do Whisper é baixado para `agente/dados/whisper`.
- Temporizadores iniciados pelo agente se perdem se ele reiniciar. Como proteção adicional, o Home Assistant desliga a bomba após 10 minutos.
- Minutos acima de 30 °C são estimados pelos intervalos entre amostras.
- Resumo diário depende de histórico do HA desde 00:00. Regas de férias, limite de bomba, aviso de agente offline e aparência final no navegador constam como não testados nas NOTAS do HA.

## Uso responsável de IA

Este trabalho usou assistentes de código. O tema, os requisitos e as decisões principais (WhatsApp num número próprio e modelo local no Ollama) foram definidos sem IA, assim como os testes com o WhatsApp e a gravação do vídeo. A partir dessas definições, o Claude Code (Anthropic) e o Codex (OpenAI) geraram o contrato entre os componentes, o `docker-compose`, a configuração do broker, o simulador, a configuração e o dashboard do Home Assistant, o bot, o agente e a documentação, e apoiaram a revisão do código, a correção dos bugs encontrados nos testes integrados, a avaliação dos modelos e as melhorias posteriores. Todo o código foi revisado e testado antes da entrega.
