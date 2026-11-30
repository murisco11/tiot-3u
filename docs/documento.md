# Sistema IoT inteligente para estufa simulada

## Objetivo

O projeto implementa um gêmeo digital de uma estufa para demonstrar integração entre sensores, automação residencial, mensageria e inteligência artificial local. Não há hardware físico: o simulador publica leituras de temperatura, umidade e luminosidade e aplica comandos a dispositivos virtuais. O Home Assistant oferece dashboard, histórico e automações determinísticas; um bot conecta o WhatsApp ao broker MQTT; e um agente Python usa um modelo executado localmente pelo Ollama para interpretar pedidos em linguagem natural e acionar ferramentas delimitadas.

O trabalho combina dois caminhos de interação. O dashboard do HA serve para acompanhar os valores e operar controles diretamente. No WhatsApp, comandos com `/` também são executados pelo HA sem IA, enquanto perguntas em linguagem natural passam pelo agente. Essa separação permite demonstrar a utilidade do modelo sem entregar a ele as regras críticas ou o acesso irrestrito aos dispositivos.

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

Uma mensagem autorizada chega pelo WhatsApp, é publicada pelo bot em `bot/entrada` e consumida pelo agente e pelo Home Assistant. As mensagens iniciadas por `/` são tratadas diretamente pelo HA, que responde por `bot/saida`. Nas demais, o agente consulta o HA pela API REST e, quando apropriado, chama uma ferramenta com argumentos validados. Ele publica a resposta em `bot/saida`, que o bot entrega ao WhatsApp. Leituras e comandos dos dispositivos seguem tópicos `estufa/...`; as regras fixas do HA não dependem do LLM.

O simulador publica leituras retained, estados dos dispositivos e disponibilidade. Quando recebe comandos em `estufa/dispositivo/<id>/set`, atualiza a física e publica o novo estado. O modo e o cenário também têm tópicos próprios. O HA consome esses estados para atualizar entidades, gráficos e automações. A integração do agente com o HA usa a API REST para leituras e histórico; o MQTT fica para eventos, comandos e respostas. O Ollama roda na máquina Windows, enquanto os componentes de aplicação e o broker são organizados pelo Docker Compose.

## Ferramentas disponíveis

| Ferramenta | Uso |
|---|---|
| `ler_sensor` | Leitura atual de temperatura, umidade, luminosidade ou todas |
| `consultar_historico` | Estatísticas e tendência de um sensor em 1 a 48 horas |
| `controlar_dispositivo` | Controle de ventilador, luz e bomba; a bomba pede confirmação (5 min se o usuário não disser o tempo, no máximo 10) |
| `listar_dispositivos` | Estado dos dispositivos e modo atual |
| `criar_alerta` | Limiar de temperatura/umidade e ação opcional para luz ou ventilador |
| `listar_alertas` / `remover_alerta` | Consulta e remoção de alertas do usuário |
| `mudar_modo` | Seleção entre normal, noite e férias |
| `enviar_grafico` | Gera e envia imagem de histórico pelo WhatsApp |
| `resumo_do_dia` | Resumo e gráfico do dia, também previsto para as 18h |

Os valores aceitos são enumerados ou limitados por faixa. O código mapeia os dispositivos para tópicos MQTT fixos; o modelo não recebe uma ferramenta genérica de publicação.

## Decisões de segurança

1. **Números autorizados:** o bot só publica mensagens recebidas de números listados em `NUMEROS_AUTORIZADOS`. O agente verifica o número novamente, criando uma segunda checagem antes de processar a mensagem.
2. **Allowlist e validação:** somente ferramentas conhecidas podem ser chamadas. Enumerações, argumentos extras e faixas numéricas são validados no código. Os tópicos vêm de um mapa fixo, não do texto gerado pelo modelo.
3. **Confirmação no código:** ligar a bomba gera uma pendência associada ao número e pede `SIM`. A confirmação é reconhecida pela lógica do agente e executa sem passar de novo pelo LLM; qualquer outra mensagem cancela a pendência, que também expira. Assim, a decisão de confirmação não depende de interpretação probabilística do modelo.
4. **Regras críticas no Home Assistant:** temperatura alta, umidade baixa, sensor sem sinal, desligamento da bomba após 10 minutos e modos noite/férias são automações do HA. Continuam ativas mesmo com Ollama ou agente indisponível. O modo noite bloqueia a luz; o modo férias limita a rega a quatro ciclos diários de três minutos.
5. **Limites e disponibilidade:** há limite para a duração da bomba, mensagens por minuto por número e rodadas de ferramenta por mensagem. Os comandos `/` são processados pelo HA e seguem funcionando sem o agente. Em falha do Ollama, o agente apresenta o fallback com a lista de comandos diretos.
6. **ACL por serviço:** Mosquitto exige autenticação e cada serviço usa usuário próprio (`ha`, `simulador`, `bot`, `agente`). A ACL limita cada usuário aos tópicos de que precisa. É uma segunda barreira caso uma validação do agente falhe.
7. **Auditoria e resposta inventada:** eventos são registrados em `agente/dados/auditoria.jsonl` e em `agente/auditoria`, visualizado no dashboard. O telefone é mascarado na view. Se o modelo afirmar que executou uma ação sem chamar ferramenta de ação, o agente envia uma correção e tenta novamente uma vez; se persistir, responde que não executou. A alegação original fica auditada.

## Resultados

Em 30/11/2026 passaram 45 testes automatizados: 11 no simulador, 7 no bot e 27 no agente. O `check_config` do Home Assistant terminou sem erros. QR, envio e recepção reais pelo WhatsApp ainda serão testados pelo aluno.

A avaliação comparativa usou 19 mensagens e mediu se a primeira resposta escolhia a ferramenta e os argumentos esperados. Na RTX 2050 de 4 GB e 16 GB de RAM, `qwen2.5:3b` no modo chat obteve 18/19 acertos, com média de 1,0 s, cabendo inteiro na GPU. `qwen3:4b` acertou 14/19 e teve média de 55 s; os cinco erros foram estouros de 120 s. `hermes3:3b` obteve 2/19 ou 6/19 no chat, conforme a versão das descrições, e 4/19 no modo Hermes cru. O template de chat do Ollama gerou conteúdo contaminado e JSON malformado para Hermes. O padrão escolhido foi `qwen2.5:3b`, por combinar maior acerto e menor latência nessa máquina, apesar de um erro em pedido de luminosidade.

O teste integrado do HA com broker e simulador, no Docker, confirmou as 13 entidades com os identificadores definidos no contrato. Também exercitou `/status`, a recusa de `/ligar bomba`, acionamento com variação de caixa e espaços, onda de calor com alerta e resfriamento pelo ventilador, modo noite e falha/retorno do sensor. No teste integrado do agente foram exercitados ligar e desligar o ventilador, confirmação e cancelamento da bomba, bloqueio da luz à noite, leitura e histórico com dados reais do HA, criação e lista de alertas, gráfico enviado como imagem, mudança de modo, recusa de tópico MQTT e de assunto fora da estufa, e fallback com o Ollama sem resposta. Esse teste revelou que o modelo, com histórico de conversa, chegava a dizer "Bomba ligada" sem chamar a ferramenta; a trava contra resposta inventada foi criada a partir disso.

O número de acertos da avaliação mede seleção inicial da ferramenta, não a qualidade de toda conversa nem uma garantia de comportamento correto. A escolha do modelo considera o computador disponível e o tempo de resposta observado. A falha específica do Qwen em uma pergunta sobre luminosidade também orienta a demonstração: o modelo é uma interface experimental e o projeto deve comunicar seus limites.

## Aprendizados

- O template do Ollama atrapalhou o formato de ferramentas do Hermes 3B; enviar Hermes cru limpou a saída, mas não resolveu erros de nomes e argumentos.
- Um modelo pequeno pode imitar o histórico e alegar ações que não executou; a checagem pós-resposta e a auditoria foram necessárias.
- A ordem de cálculo da física importa: o cenário precisa ser aplicado antes dos efeitos dos dispositivos para que o ventilador resfrie durante a onda de calor.
- A integração MQTT precisa estar configurada antes de reiniciar o Home Assistant, para que a automação dos comandos `/` assine o tópico de entrada.
- O modelo local torna o fluxo demonstrável sem serviço externo de IA, mas o desempenho depende dos recursos livres da máquina.
- Regras com efeito físico potencial precisam de um limite independente do agente; por isso a duração temporizada e o corte da bomba pelo HA têm papéis complementares.
- Uma integração declarada não equivale a uma validação completa: o estado do broker e do HA pode ser testado em Docker, enquanto o QR, a sessão e a entrega pelo WhatsApp exigem uma etapa manual separada.
