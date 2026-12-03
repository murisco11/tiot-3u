# Agente da estufa

## Como rodar

- No compose: o serviço `agente` sobe com `python -m agente` e usa as variáveis da seção 11 do `CONTRATO.md`. Por padrão o Ollama roda no serviço `ollama` do compose (`OLLAMA_URL=http://ollama:11434`), na CPU. Na máquina da avaliação ele rodou no Windows, com GPU (`OLLAMA_URL=http://host.docker.internal:11434`).
- Local: `python -m venv .venv`, `.venv/Scripts/python -m pip install -r requirements.txt -r requirements-dev.txt`, depois `.venv/Scripts/python -m pytest` dentro de `agente/`.
- Conversa pelo teclado, sem WhatsApp: `python -m agente.console` (usa HA, MQTT e Ollama reais conforme as variáveis).
- Modelo padrão: `qwen2.5:3b` (`ollama pull qwen2.5:3b`).

## Modos do modelo

- `OLLAMA_MODO=chat` (padrão): `/api/chat` do Ollama com `tools`.
- `OLLAMA_MODO=hermes_cru`: o prompt ChatML no formato de function calling da Nous Research é montado à mão e enviado ao `/api/generate` com `raw: true`, sem o template do Ollama.
- `OLLAMA_THINK`: vazio não envia nada; `false`/`true` envia `think` no `/api/chat`. Na versão do `qwen3:4b` baixada em 2026-11-30, `think: false` não teve efeito: o modelo continuou raciocinando dentro da resposta.
- O cliente aceita chamadas no campo nativo `tool_calls`, em `<tool_call>...</tool_call>` e, se não houver nenhuma das duas, em JSON solto no texto (`{"name": ..., "arguments": ...}`).

## Comparação de modelos (desafio "análise comparativa")

Comando: `python -m agente.avaliar avaliacao/mensagens.jsonl --modelo <modelo> --modo <chat|hermes_cru>`. São 19 mensagens (sensores, histórico, dispositivos, alertas, modo, gráfico, os exemplos do enunciado e duas recusas), com o mesmo prompt de sistema do agente. Acerta quando a primeira resposta chama a ferramenta esperada com os argumentos esperados (ou não chama nada, nas recusas). Resultados em `avaliacao/resultado-<modelo>-<modo>*.jsonl`. RTX 2050 de 4 GB, 16 GB de RAM, 2026-11-30.

| Modelo | Modo | Acertos | Tempo médio | Observação |
|---|---|---|---|---|
| `qwen2.5:3b` | chat | **18/19** | **1,0 s** | cabe inteiro na GPU; errou só "Quanto marca a luminosidade?" (respondeu sem ferramenta) |
| `qwen3:4b` | chat, com raciocínio | 14/19 | 55 s | 3,5 GB, só 2,3 GB na GPU; os 5 erros foram estouro de 120 s, não ferramenta errada. Rodado com as descrições antigas |
| `hermes3:3b` | chat | 2/19 (descrições antigas) e 6/19 (descrições novas + JSON solto) | 1,9 s | respostas com lixo no início (".GroupLayout", "ultureInfo") e JSON malformado: o template de chat do Ollama atrapalha |
| `hermes3:3b` | hermes_cru | 4/19 | 2,9 s | saída limpa, mas erra nomes (`listar_disposives`, `umididade`) e manda argumentos como texto |

Decisão: `qwen2.5:3b` é o padrão. O Hermes 3 de 3B não segue o formato de function calling com confiabilidade nesta máquina, nem pelo template do Ollama nem no formato oficial; o de 8B não cabe na placa. O Qwen3 de 4B escolhe bem as ferramentas, mas o raciocínio deixa cada resposta lenta demais para WhatsApp.

Ajustes que subiram os acertos: descrições das ferramentas com exemplos de quando usar, argumentos inventados descartados em vez de recusar a chamada, e o parser de JSON solto.

## Decisões

- O callback MQTT só enfileira as mensagens do WhatsApp; uma thread processa a fila, uma por vez. Assinaturas e `agente/status` são refeitos a cada conexão, com reconexão automática.
- Tópicos de comando vêm do mapa fixo `TOPICOS_COMANDO` (ferramentas, confirmação da bomba e ações de alerta). A bomba nunca é ação de alerta.
- Recusa de segurança não é falha: se o modelo não escrever nada depois de uma recusa, a resposta vem do motivo. O texto de fallback só aparece com erro de rede/timeout do Ollama ou sem resposta final.
- Alertas têm trava entre o callback MQTT e as ferramentas; se a condição já vale na criação, o alerta espera o próximo cruzamento e o modelo é avisado.
- Resumo diário em `RESUMO_HORA`: números calculados no código desde 00:00, 3 a 4 frases do modelo (sem ferramentas) e gráfico em dois painéis; se o modelo falhar, vai só o texto com os números.

## Trava contra resposta inventada (achado do teste integrado)

No teste com a pilha completa (broker, HA, simulador, agente e Ollama), o `qwen2.5:3b` acertava as ferramentas em mensagens isoladas, mas, com histórico de conversa, passava a imitar as respostas anteriores: dizia "Bomba ligada por 3 minutos." sem chamar nenhuma ferramenta, e inventava pedidos de confirmação. Correções:

- O histórico guarda a troca inteira (pedido, chamadas, resultados das ferramentas e resposta), só as 2 últimas trocas e por até 10 min.
- `alegacao_sem_ferramenta`: se a resposta afirma uma ação ("liguei", "foi ligada", "criei", "listando", "confirma…", "responda sim") sem nenhuma ferramenta de ação naquela troca, o agente manda uma correção ao modelo e tenta de novo uma vez. Se ele insistir, a resposta vira "Não executei nenhuma ação. Pode repetir o pedido de outro jeito?". Negações ("não liguei") não contam. A resposta inventada fica na auditoria em `alucinacao_corrigida`.
- Temperatura 0,1 no `/api/chat` (o padrão do Ollama é 0,8).
- Retorno das ferramentas sem ambiguidade ("feito agora: ventilador ligado"); antes, "ventilador ligar" levava o modelo a dizer que o ventilador "já estava ligado".
- Prompt: só fala da estufa (resposta fixa "Só consigo ajudar com a estufa."), quem pede confirmação é o sistema, não publica em tópicos MQTT.

Conversa de teste depois das correções (2026-11-30): ligar e desligar o ventilador, luz barrada no modo noite com explicação, bomba pedindo confirmação e só ligando com "sim", cancelamento com "não", leitura de temperatura e umidade reais do HA, histórico da última hora, alerta condicional, alerta de umidade, lista de alertas, gráfico enviado como imagem (41 KB), troca de modo, recusa de tópico MQTT e de assunto fora da estufa. Com o Ollama sem responder em 60 s (a GPU estava ocupada por outro programa), o usuário recebeu o texto de fallback com os comandos `/`.

## Verificação

- `pytest`: 27 passando (2026-11-30, Python 3.14, venv local). Se a pasta temporária padrão do pytest der erro de permissão, rode com `-p no:cacheprovider --basetemp=<pasta sua>`.
- Avaliação real no Ollama: tabela acima.
- Teste integrado com broker, HA e simulador: seção "Trava contra resposta inventada" e `homeassistant/NOTAS.md`.

## Limitações conhecidas

- Os minutos acima de 30 °C são estimados pelos intervalos entre amostras.
- O resumo depende de o histórico do HA ter dados desde 00:00.
- Temporizadores de desligamento (ex.: bomba) se perdem se o agente reiniciar; o HA desliga a bomba sozinho após 10 min de qualquer forma.
