import 'dotenv/config'
import whatsapp from 'whatsapp-web.js' // CommonJS: não aceita import nomeado no Node
import mqtt from 'mqtt'
import qrcode from 'qrcode-terminal'
import { ownIdentities, buildIncoming, createRateLimiter, createSendQueue, decideMessage, INVISIBLE_MARKER, isAuthorized, maskedNumber, normalizeNumber, parseAuthorizedNumbers, validateOutgoing } from './core.js'
const { Client, LocalAuth, MessageMedia } = whatsapp

const mode = process.env.WHATSAPP_MODO || 'self'
const authorized = parseAuthorizedNumbers(process.env.NUMEROS_AUTORIZADOS)
const debug = process.env.BOT_DEBUG === '1'
const limit = Math.max(1, Number.parseInt(process.env.LIMITE_MSG_POR_MINUTO || '6', 10))
const allowOwner = mode === 'self' && authorized.length > 0
const limiter = createRateLimiter(limit)
const queue = createSendQueue(20)
const sentIds = new Set()
let client
let mqttClient
let ownerChat
let ownLid
let restartTimer
let stopped = false
let waStatus = 'offline'

function setStatus(status) {
  waStatus = status
  publish('bot/status', status, { qos: 1, retain: true })
}

function log(type, number, size = 0) {
  console.log(JSON.stringify({ evento: type, numero: number ? maskedNumber(number) : undefined, tamanho: size }))
}

function publish(topic, payload, options = {}) {
  if (mqttClient?.connected) mqttClient.publish(topic, typeof payload === 'string' ? payload : JSON.stringify(payload), options)
}

function startMqtt() {
  mqttClient = mqtt.connect(`mqtt://${process.env.MQTT_HOST || 'mosquitto'}:${process.env.MQTT_PORT || '1883'}`, {
    username: process.env.MQTT_USER || 'bot',
    password: process.env.MQTT_PASS,
    reconnectPeriod: 2000,
    will: { topic: 'bot/status', payload: 'offline', qos: 1, retain: true }
  })
  mqttClient.on('connect', () => {
    publish('bot/status', waStatus, { qos: 1, retain: true })
    mqttClient.subscribe('bot/saida')
  })
  mqttClient.on('message', (topic, payload) => {
    if (topic !== 'bot/saida') return
    const data = validateOutgoing(payload)
    if (!data) {
      console.error('Saída MQTT inválida descartada')
      return
    }
    if (data.para && !isAuthorized(data.para, authorized)) {
      console.error('Saída MQTT com destinatário não autorizado descartada')
      return
    }
    const targetNumber = data.para ? normalizeNumber(data.para) : null
    const item = { ...data, targetNumber }
    const result = queue.push(item)
    if (!result.queued) deliver(item).catch(() => {})
  })
}

async function resolveNumber(message, chat) {
  const remote = message.from ?? message.id?.remote
  const serialized = typeof remote === 'string' ? remote : remote?._serialized
  if (serialized?.endsWith('@c.us')) return serialized.split('@')[0]
  try {
    const contact = await message.getContact()
    const candidate = contact?.number || contact?.id?.user || contact?.id?._serialized?.split('@')[0]
    if (candidate && !String(candidate).includes('@lid')) return candidate
  } catch {}
  try {
    const result = await client.getContactLidAndPhone([serialized])
    return result?.[0]?.pn?.split('@')[0] || result?.[0]?.phone?.split('@')[0] || chat?.contact?.number || ''
  } catch {
    return ''
  }
}

async function reply(message, text) {
  const chatId = message.fromMe ? (message.to ?? message.id?.remote) : message.from
  if (chatId) await sendText(chatId, text)
}

function cacheSend(result) {
  const id = result?.id?._serialized
  if (id) {
    sentIds.add(id)
    setTimeout(() => sentIds.delete(id), 120000).unref?.()
  }
}

// nome em negrito no começo de cada mensagem do bot, para o humano saber quem está falando
function assinar(texto, origem) {
  return `${origem === 'agente' ? '*🤖 Estufa IA*' : '*🌱 Estufa*'}\n${texto}${INVISIBLE_MARKER}`
}

async function sendText(chatId, text) {
  const result = await client.sendMessage(chatId, assinar(text))
  cacheSend(result)
}

async function deliver(item) {
  if (!client || !queue.isReady()) {
    queue.push(item)
    return
  }
  let chatId
  // resposta para o próprio dono vai para o chat consigo mesmo
  if (item.targetNumber && mode === 'self' && isAuthorized(item.targetNumber, [String(ownerChat).split('@')[0]])) chatId = ownerChat
  else if (item.targetNumber) chatId = `${item.targetNumber}@c.us`
  else if (mode === 'self') chatId = ownerChat
  else chatId = `${authorized[0]}@c.us`
  if (!chatId) return
  const caption = assinar(item.texto, item.origem)
  if (item.imagem) {
    const media = new MessageMedia(item.imagem.mimetype, item.imagem.base64, item.imagem.nome || 'imagem')
    cacheSend(await client.sendMessage(chatId, media, { caption }))
  } else {
    cacheSend(await client.sendMessage(chatId, caption))
  }
}

async function handleMessage(message, eventMode) {
  if (message.id?._serialized && sentIds.has(message.id._serialized)) return
  if (mode === 'self' && eventMode !== 'message_create') return
  if (mode === 'contatos' && eventMode !== 'message') return
  let chat = null
  try { chat = await message.getChat() } catch {}
  const resolved = mode === 'contatos' ? await resolveNumber(message, chat) : ''
  const decision = decideMessage(message, mode, { ...client.info, lid: client.info?.lid ?? ownLid }, resolved, authorized)
  // BOT_DEBUG=1: mostra por que cada mensagem foi aceita ou recusada, sem o texto
  if (debug) console.log(JSON.stringify({ debug: eventMode, aceita: decision.accept, motivo: decision.reason, fromMe: message.fromMe, from: message.from, to: message.to, remote: message.id?.remote, meus: ownIdentities({ ...client.info, lid: client.info?.lid ?? ownLid }).map(id => id?._serialized ?? id) }))
  if (!decision.accept) {
    if (decision.reason === 'owner_unauthorized') console.error('O número do dono não está em NUMEROS_AUTORIZADOS; mensagens não serão encaminhadas')
    return
  }
  const number = decision.number
  const body = message.body || ''
  if (body.includes(INVISIBLE_MARKER)) return
  const media = Boolean(message.hasMedia)
  const type = message.type || (media ? 'media' : 'text')
  log(type, number, body.length)
  const rate = limiter(number)
  if (!rate.allowed) {
    if (rate.warn) await reply(message, 'Muitas mensagens em pouco tempo. Espere um minuto.')
    return
  }
  if (media) {
    if (!['ptt', 'audio'].includes(type)) {
      await reply(message, 'Por enquanto entendo texto e áudio.')
      return
    }
    let downloaded
    try { downloaded = await message.downloadMedia() } catch { downloaded = null }
    if (!downloaded || Buffer.from(downloaded.data, 'base64').byteLength > 2 * 1024 * 1024) {
      await reply(message, 'Por enquanto entendo texto e áudio.')
      return
    }
    const entry = buildIncoming({ id: message.id?._serialized, de: number, texto: '', audio: { mimetype: downloaded.mimetype, base64: downloaded.data } })
    publish('bot/entrada', entry)
    log('audio', number, Buffer.from(downloaded.data, 'base64').byteLength)
    return
  }
  if (!body.trim()) return
  publish('bot/entrada', buildIncoming({ id: message.id?._serialized, de: number, texto: body }))
}

function startWhatsApp() {
  client = new Client({
    authStrategy: new LocalAuth({ dataPath: process.env.WWEBJS_DATA_PATH || '.wwebjs_auth' }),
    puppeteer: { executablePath: process.env.PUPPETEER_EXECUTABLE_PATH || undefined, headless: true, args: ['--no-sandbox', '--disable-setuid-sandbox'] }
  })
  client.on('qr', qr => {
    qrcode.generate(qr, { small: true })
    setStatus('aguardando_qr')
  })
  client.on('ready', async () => {
    ownerChat = client.info?.wid?._serialized || client.info?.wid
    // o WhatsApp endereça o chat consigo mesmo pelo @lid, que client.info nem sempre traz
    try { ownLid = (await client.getContactLidAndPhone([ownerChat]))?.[0]?.lid } catch { ownLid = undefined }
    setStatus('online')
    const pending = queue.setReady()
    for (const item of pending) await deliver(item)
  })
  client.on('message_create', message => handleMessage(message, 'message_create').catch(() => {}))
  client.on('message', message => handleMessage(message, 'message').catch(() => {}))
  client.on('disconnected', () => {
    setStatus('offline')
    queue.setNotReady()
    if (!stopped) {
      queue.reset?.()
      restartTimer = setTimeout(() => { client.destroy().catch(() => {}); startWhatsApp() }, 3000)
    }
  })
  client.initialize().catch(error => console.error(`Falha ao iniciar WhatsApp: ${error.message}`))
}

if (!['self', 'contatos'].includes(mode)) throw new Error('WHATSAPP_MODO deve ser self ou contatos')
if (mode === 'self' && !allowOwner) console.error('NUMEROS_AUTORIZADOS vazio; o modo self não encaminhará mensagens')
if (mode === 'contatos' && authorized.length === 0) console.error('NUMEROS_AUTORIZADOS vazio; nenhuma mensagem será encaminhada')
startMqtt()
startWhatsApp()
process.on('SIGTERM', () => { stopped = true; clearTimeout(restartTimer); setStatus('offline'); client?.destroy().finally(() => process.exit(0)) })
