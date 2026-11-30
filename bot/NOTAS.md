# Bot WhatsApp e MQTT

## Como executar

No compose, configure no `.env` da raiz `NUMEROS_AUTORIZADOS`, as senhas MQTT exigidas e, se necessário, `WHATSAPP_MODO` e `LIMITE_MSG_POR_MINUTO`. Inicie o serviço com `docker compose up -d --build bot` e acompanhe o QR com `docker compose logs -f bot`. No WhatsApp do número autorizado, abra **Aparelhos conectados** e leia o QR. A sessão fica no volume `bot-sessao`.

Fora do compose, use Node 22, rode `npm install` e `npm start` nesta pasta. O `dotenv` carrega `.env` local se existir. Defina `MQTT_HOST=localhost`, `MQTT_PORT=1883`, `MQTT_USER=bot`, `MQTT_PASS`, `NUMEROS_AUTORIZADOS`, `WHATSAPP_MODO=self` e `LIMITE_MSG_POR_MINUTO=6`. Para Chromium local, defina `PUPPETEER_EXECUTABLE_PATH` para o executável instalado. A sessão fica em `.wwebjs_auth` local.

Rode os testes com `npm test`.

## Decisões e limites

- O modo padrão é `self`: somente `message_create` de mensagem própria no identificador do próprio usuário é considerado. O identificador é comparado em formato `@c.us` e `@lid` quando a biblioteca o fornece. O dono também precisa estar autorizado.
- `contatos` usa `message`, ignora grupos/status e exige número autorizado. Para `@lid`, tenta obter o telefone via contato e `getContactLidAndPhone`; falha de resolução resulta em descarte.
- Números brasileiros com e sem nono dígito são normalizados segundo a seção 11 do contrato.
- Mensagens enviadas pelo bot levam marcador invisível e ids conhecidos ficam em cache para evitar realimentação.
- A saída MQTT conserva até 20 mensagens antes do evento `ready`; se exceder, descarta a mais antiga.
- Voz de até 2 MiB é publicada como base64. Outros tipos de mídia e voz acima do limite recebem a resposta definida na tarefa.
- `whatsapp-web.js` controla uma sessão pessoal por automação de navegador, depende do WhatsApp Web e pode quebrar após mudanças do serviço; use um número dedicado quando disponível e proteja o volume persistente de sessão. O uso pode estar sujeito às regras e limitações do WhatsApp.

## Desvios do contrato

Nenhum desvio intencional nos tópicos ou formatos JSON. O campo `ts` usa ISO UTC (`toISOString`), formato ISO válido, em vez do exemplo com offset local.

## O que ficou sem testar

O vínculo real com WhatsApp, leitura de QR, envio/recepção em chat consigo mesmo, mídia de voz, resolução real de `@lid`, MQTT autenticado e reinício após desconexão dependem de serviços externos e leitura interativa do QR. `npm test` foi tentado com Node 24.18.0 e falhou antes de carregar os testes porque a sandbox negou `lstat` em `C:\Users\mauricio_dev\Desktop` (EPERM). Os testes permanecem escritos para execução pelo coordenador após `npm install`.

## Pedidos para fora da pasta

Nenhum pedido obrigatório. O serviço `bot` do compose já monta `bot-sessao` em `/app/.wwebjs_auth` e fornece as variáveis do contrato.

## Ajustes do coordenador (2026-11-30)

- Ao reconectar no MQTT, o bot republica o estado real do WhatsApp (`online`, `aguardando_qr` ou `offline`); antes publicava sempre `offline`.
- A sessão usa `.wwebjs_auth` relativo à pasta de execução (ou `WWEBJS_DATA_PATH`), que no container vira `/app/.wwebjs_auth`.
- O Dockerfile instala com `npm ci`, roda como usuário `node` e inicia com `node src/index.js` (sinais chegam direto ao processo).
- Testes rodados pelo coordenador: `npm test` com 7 de 7 passando (Node 24.18.0).
