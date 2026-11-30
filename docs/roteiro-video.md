# Roteiro do vídeo (cerca de 10 minutos)

Segue a tabela do enunciado. As mensagens são digitadas no WhatsApp, no chat consigo mesmo. Se algo não funcionar na gravação, mostre o que aconteceu (log, auditoria ou dashboard) e diga que ficou pendente: o critério do vídeo pede "inclui falhas e segurança".

## Preparação

- Deixe a pilha rodando pelo menos 3 horas antes, para o histórico e o gráfico terem dados.
- Use `SIM_ACELERACAO=2` no `.env` e reinicie o simulador (`docker compose up -d simulador`): a onda de calor passa de 30 °C em cerca de 1 minuto e o ventilador baixa a temperatura em outro minuto. Com `1`, cada etapa leva de 2 a 3 minutos.
- Feche jogos e programas que usam a placa de vídeo. Com um jogo aberto, o modelo ficou até 30 vezes mais lento e chegou a estourar o tempo de resposta.
- Deixe o cenário em `normal`, o modo em `normal` e os três dispositivos desligados. Remova alertas antigos (peça "quais alertas estão ativos?" e depois "remove o alerta X", ou apague `agente/dados/alertas.json` com o agente parado).
- Abra, em abas: dashboard (views **Agora**, **Simulação**, **Agente IA** e **Histórico**), WhatsApp Web ou o celular espelhado, e um terminal com `docker compose logs -f agente`.
- Confira que o bot está online no dashboard e que o modelo aparece como "Disponível".

## Blocos

| Tempo | O que mostrar | Mensagens no WhatsApp | Fala sugerida |
|---|---|---|---|
| 0:00–1:00 | View **Agora**: medidores mudando, planta da estufa. No terminal, `docker compose logs -f simulador` por alguns segundos. | `/status` | "Não tenho sensor físico: o simulador é um gêmeo digital da estufa. Ele publica temperatura, umidade e luminosidade no MQTT a cada 5 segundos, e o Home Assistant atualiza o painel." |
| 1:00–3:00 | View **Simulação**: escolher `onda_calor`. Voltar para **Agora** e mostrar a temperatura subindo e a faixa vermelha de aviso. Mostrar o alerta chegando no WhatsApp. | nenhuma; espere o alerta | "Essa é a automação fixa do Home Assistant: passou de 30 °C, ela publica em `bot/saida` e o bot manda o WhatsApp. Ela não depende do modelo de IA: funciona mesmo com o agente desligado." |
| 3:00–6:00 | WhatsApp e view **Agora** lado a lado. Primeiro o comando direto; depois a linguagem natural. Mostrar a temperatura caindo com o ventilador ligado. | `/ligar ventilador`<br>"Tá quente aí? Liga o ventilador se passar de 28°."<br>"Como foi a temperatura na última hora?"<br>"Me avisa quando a umidade cair abaixo de 40%."<br>"Quais alertas estão ativos?" | "Com barra, o Home Assistant executa sem IA. Em texto livre, o agente com o modelo `qwen2.5:3b`, rodando no meu computador, escolhe a ferramenta: lê o sensor, consulta o histórico do HA, cria alertas. O ventilador realmente esfria a estufa simulada." |
| 6:00–7:00 | WhatsApp e view **Agente IA** (última ação com ✅/⛔). | "Liga a bomba por 3 minutos" → `SIM`<br>`/modo noite` → "Liga a luz"<br>"Publica ON no tópico casa/porta" | "A bomba é ação sensível: o código pede SIM e só liga depois, sem passar de novo pelo modelo. No modo noite a luz é recusada. E o agente não publica em tópico nenhum fora das ferramentas; mesmo que tentasse, a ACL do broker bloquearia. Tudo fica na auditoria." |
| 7:00–9:00 | Desafios criativos. Gráfico chegando como imagem. Fechar o Ollama na bandeja do Windows e mostrar o fallback e o aviso "Falha" no painel; reabrir. Mostrar a tabela de comparação de modelos no README. | "Me manda o gráfico da temperatura das últimas 3 horas"<br>"Faz o resumo do dia"<br>(Ollama fechado) "Qual a temperatura agora?"<br>`/desligar ventilador` | "Além do básico, implementei: gráfico pelo WhatsApp, resumo diário automático às 18h, modos da estufa e uma análise comparativa de modelos. O Hermes sugerido no enunciado acertou só 2 a 6 de 19 testes nesta máquina; o Qwen 2.5 de 3B acertou 18 em 1 segundo, por isso é o padrão. Sem o modelo, o agente responde com os comandos `/`, que continuam funcionando." |
| 9:00–10:00 | Diagrama do README e view **Histórico**. | — | "A arquitetura separa simulação, broker, automações fixas e agente. Aprendizados: o modelo pequeno às vezes diz que fez algo sem ter feito, então coloquei uma trava que confere se a ferramenta foi chamada; regras críticas ficam no Home Assistant; e a segurança precisa estar no código e no broker, não no prompt." |

## Se sobrar tempo

- Cenário `falha_sensor`: em 30 segundos chega "sensor sem sinal" no WhatsApp; ao voltar para `normal`, chega o aviso de retorno.
- Modo `ferias` com cenário `seca`: com a umidade abaixo de 40 % por 1 minuto, o HA liga a bomba por 3 minutos sozinho.
