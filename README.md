# Estufa IoT inteligente

Gêmeo digital de uma estufa, com sensores e atuadores simulados, Home Assistant, alertas pelo WhatsApp e agente de linguagem local no Ollama.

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

- Windows 11 com Docker Desktop e Docker Compose.
- Ollama instalado no Windows e modelo `qwen2.5:3b` baixado, ou o Ollama opcional do compose (passo 3 da instalação).
- 16 GB de RAM recomendados para o ambiente usado na avaliação. A máquina avaliada tem RTX 2050 de 4 GB; GPU é opcional, mas a resposta pode ficar mais lenta sem aceleração.
- Espaço para imagens dos containers, dados do Home Assistant e modelo local.

## Instalação

1. Clone o repositório e entre na pasta `tiot`.
2. Copie `.env.example` para `.env`. Troque as quatro senhas MQTT por valores fortes e preencha `NUMEROS_AUTORIZADOS` com o número em dígitos, incluindo DDI e DDD. Para o modo de conversa consigo mesmo, use o próprio número autorizado.
3. No terminal do Windows, execute `ollama pull qwen2.5:3b`. Sem Ollama instalado (por exemplo, no Mac ou no Linux), dá para rodar o Ollama num container: coloque `OLLAMA_URL=http://ollama:11434` no `.env` e use `docker compose --profile ollama up -d --build` no passo 4. Na primeira subida o container baixa o modelo sozinho (acompanhe com `docker compose logs -f ollama`). Ele roda na CPU, então responde mais devagar que o Ollama nativo com GPU.
4. Inicie broker, Home Assistant, simulador, agente e bot: `docker compose up -d --build`.
5. Abra `http://localhost:8123`, conclua o onboarding e crie a conta administradora.
6. Em **Configurações > Dispositivos e serviços**, adicione a integração **MQTT** com host `mosquitto`, porta `1883`, usuário `ha` e a senha definida em `MQTT_PASS_HA` no `.env`.
7. Reinicie o Home Assistant uma vez (**Configurações > Sistema > Reiniciar** ou `docker compose restart homeassistant`). Essa reinicialização é necessária para carregar a assinatura MQTT dos comandos com `/`.
8. No perfil do usuário do Home Assistant, crie um token de acesso de longa duração, coloque-o em `HA_TOKEN` no `.env` e suba o agente: `docker compose up -d agente`.
9. Veja o QR executando `docker compose logs -f bot`. No WhatsApp do número autorizado, abra **Aparelhos conectados** e leia o QR. A sessão fica no volume persistente `bot-sessao`. O teste com WhatsApp real e a leitura do QR serão feitos pelo aluno.

## Como usar

Envie pedidos em texto ao chat consigo mesmo. Exemplos:

- “Tá quente aí? Liga o ventilador se passar de 28°.”
- “Como foi a temperatura nas últimas 3 horas?”
- “Me avisa quando a umidade cair abaixo de 40%.”
- “Liga a bomba por 5 minutos.” O agente pede `SIM`; qualquer outra resposta cancela.
- “Me manda o gráfico da temperatura das últimas 6 horas.”
- “Faz o resumo do dia.”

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

O broker também exige autenticação, só aceita conexões vindas desta máquina (a porta 1883 fica em `127.0.0.1`) e tem ACL por usuário/serviço em `mosquitto/config/acl`, restringindo publicação e leitura por tópico. O agente inclui uma trava contra resposta inventada: se disser que executou algo sem chamar uma ferramenta de ação, tenta corrigir uma vez e, se insistir, responde que não executou. O primeiro texto fica registrado na auditoria.

## Desafios criativos implementados

- Gêmeo digital com dinâmica física simulada: ventilador resfria, bomba umedece e luz aquece.
- Modos `normal`, `noite` e `ferias`, com regras determinísticas no Home Assistant.
- Gráfico de histórico enviado pelo WhatsApp e resumo diário agendado para 18h.
- Análise comparativa de modelos: as mesmas 19 mensagens (sensores, histórico, dispositivos, alertas, modo, gráfico, os exemplos do enunciado e duas recusas), com o mesmo prompt, numa RTX 2050 de 4 GB. Acerto = a primeira resposta chama a ferramenta esperada com os argumentos esperados. Comando: `python -m agente.avaliar avaliacao/mensagens.jsonl --modelo <modelo> --modo <chat|hermes_cru>`.

| Modelo | Modo | Acertos | Tempo médio |
|---|---|---|---|
| `qwen2.5:3b` (padrão) | chat | 18/19 | 1,0 s |
| `qwen3:4b` | chat, com raciocínio | 14/19 (os 5 erros foram estouro de 120 s) | 55 s |
| `hermes3:3b` | chat (template do Ollama) | 2/19, e 6/19 depois de melhorar as descrições | 1,9 s |
| `hermes3:3b` | prompt Hermes montado à mão | 4/19 | 2,9 s |

O Hermes 3 de 3B, sugerido no enunciado, não seguiu o formato de chamada de ferramenta com confiabilidade nesta máquina; o de 8B não cabe na placa. Detalhes e decisão em [`agente/NOTAS.md`](agente/NOTAS.md).

## Testes e validação

Execute as suítes nas pastas indicadas: `pytest` em `simulador/` (11 testes), `npm test` em `bot/` (7 testes) e `python -m pytest` em `agente/` (27 testes), 45 no total em 30/11/2026. O `check_config` do Home Assistant terminou sem erros. As NOTAS do HA e do agente descrevem os testes integrados com a pilha no Docker. Os testes reais de QR e entrega no WhatsApp ainda serão feitos pelo aluno.

## Documentação da entrega

- [`docs/documento.md`](docs/documento.md): documento de 2 a 3 páginas com arquitetura, ferramentas, decisões de segurança e resultados.
- [`docs/roteiro-video.md`](docs/roteiro-video.md): roteiro do vídeo de 10 minutos, com a preparação e as mensagens de cada bloco.
- [`CONTRATO.md`](CONTRATO.md): tópicos MQTT, payloads, entidades e regras entre os componentes.

## Configuração do Home Assistant

A configuração exportada está em [`homeassistant/config/`](homeassistant/config/), incluindo `configuration.yaml`, `automations.yaml`, `scripts.yaml`, `scenes.yaml`, `dashboards/estufa.yaml` e `www/estufa.svg`. Dados criados durante a execução pelo HA não fazem parte dessa configuração exportada.

## Limitações conhecidas

- `whatsapp-web.js` não é integração oficial do WhatsApp; depende do WhatsApp Web e pode deixar de funcionar ou levar ao bloqueio do número. O QR e o uso real ainda precisam ser testados pelo aluno.
- Um modelo de 3B pode errar, sobretudo em conversa longa; existe correção para alegações de ação sem tool, mas ela não torna o modelo infalível.
- Temporizadores iniciados pelo agente se perdem se ele reiniciar. Como proteção adicional, o Home Assistant desliga a bomba após 10 minutos.
- Minutos acima de 30 °C são estimados pelos intervalos entre amostras.
- Resumo diário depende de histórico do HA desde 00:00. Regas de férias, limite de bomba, aviso de agente offline e aparência final no navegador constam como não testados nas NOTAS do HA.

## Uso responsável de IA

Este trabalho usou assistentes de código. O tema, os requisitos e as decisões principais (WhatsApp num número próprio e modelo local no Ollama) foram definidos sem IA, assim como os testes com o WhatsApp e a gravação do vídeo. A partir dessas definições, o Claude Code (Anthropic) e o Codex (OpenAI) geraram o contrato entre os componentes, o `docker-compose`, a configuração do broker, o simulador, a configuração e o dashboard do Home Assistant, o bot, o agente e a documentação, e apoiaram a revisão do código, a correção dos bugs encontrados nos testes integrados e a avaliação dos modelos. Numa segunda etapa, o Claude Code também apoiou melhorias de execução e segurança: o Ollama opcional no compose, a versão fixa do Home Assistant, a porta do broker restrita à máquina local e o registro de mensagens descartadas pelo agente. Todo o código foi revisado e testado antes da entrega.
