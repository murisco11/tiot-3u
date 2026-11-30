export const INVISIBLE_MARKER = '\u2063'

export function normalizeNumber(value) {
  const digits = String(value ?? '').replace(/\D/g, '')
  if (digits.startsWith('55') && (digits.length === 12 || digits.length === 13)) {
    const local = digits.slice(4)
    if (local.length === 8) return `55${digits.slice(2, 4)}9${local}`
    if (local.length === 9 && local[0] === '9') return `55${digits.slice(2, 4)}${local}`
  }
  return digits
}

export function numbersMatch(a, b) {
  return normalizeNumber(a) === normalizeNumber(b)
}

export function parseAuthorizedNumbers(value) {
  return String(value ?? '').split(',').map(part => normalizeNumber(part)).filter(Boolean)
}

export function isAuthorized(number, authorized) {
  return Boolean(number) && authorized.some(item => numbersMatch(number, item))
}

function idUser(id) {
  if (!id) return ''
  if (typeof id === 'string') return id.split('@')[0].split(':')[0]
  return id.user ?? id._serialized?.split('@')[0]?.split(':')[0] ?? ''
}

function sameIdentity(a, b) {
  if (!a || !b) return false
  const sa = typeof a === 'string' ? a : a._serialized
  const sb = typeof b === 'string' ? b : b._serialized
  if (sa && sb && sa === sb) return true
  const aServer = sa?.split('@')[1]
  const bServer = sb?.split('@')[1]
  if (aServer === 'lid' && bServer === 'lid') return idUser(a) === idUser(b)
  if (aServer === 'c.us' && bServer === 'c.us') return numbersMatch(idUser(a), idUser(b))
  return false
}

export function ownIdentities(info) {
  return [info?.wid, info?.lid, info?.me?.lid, info?.me?.id, info?.id].filter(Boolean)
}

export function decideMessage(message, mode, info, resolvedNumber, authorized) {
  if (!message || message.fromMe === undefined) return { accept: false, reason: 'invalid' }
  if (message.body?.includes(INVISIBLE_MARKER)) return { accept: false, reason: 'bot_marker' }
  if (message.fromMe && message.id?._serialized && message.__botSent) return { accept: false, reason: 'bot_sent' }
  if (mode === 'self') {
    if (!message.fromMe) return { accept: false, reason: 'not_from_me' }
    const own = ownIdentities(info)
    const chatId = message.to ?? message.id?.remote ?? message.from
    if (!own.some(id => sameIdentity(id, chatId))) return { accept: false, reason: 'other_chat' }
    const owner = idUser(info?.wid) || idUser(info?.me?.id)
    if (!isAuthorized(owner, authorized)) return { accept: false, reason: 'owner_unauthorized' }
    return { accept: true, number: normalizeNumber(owner) }
  }
  if (mode !== 'contatos' || message.fromMe) return { accept: false, reason: 'not_inbound' }
  const remote = message.from ?? message.id?.remote
  const serialized = typeof remote === 'string' ? remote : remote?._serialized
  if (!serialized || serialized.endsWith('@g.us') || serialized === 'status@broadcast') return { accept: false, reason: 'not_individual' }
  const number = normalizeNumber(resolvedNumber || (serialized.endsWith('@c.us') ? idUser(serialized) : ''))
  if (!isAuthorized(number, authorized)) return { accept: false, reason: 'unauthorized' }
  return { accept: true, number }
}

export function createRateLimiter(limit, now = () => Date.now()) {
  const events = new Map()
  const warned = new Map()
  return number => {
    const key = normalizeNumber(number)
    const cutoff = now() - 60000
    const recent = (events.get(key) ?? []).filter(time => time > cutoff)
    if (recent.length >= limit) {
      events.set(key, recent)
      if (!warned.has(key) || now() - warned.get(key) >= 60000) {
        warned.set(key, now())
        return { allowed: false, warn: true }
      }
      return { allowed: false, warn: false }
    }
    recent.push(now())
    events.set(key, recent)
    return { allowed: true, warn: false }
  }
}

export function buildIncoming({ id, de, texto, ts = new Date().toISOString(), audio = null }) {
  return { id: String(id ?? ''), de: normalizeNumber(de), texto: String(texto ?? ''), ts, audio }
}

export function validateOutgoing(value) {
  try {
    const data = typeof value === 'string' || Buffer.isBuffer(value) ? JSON.parse(String(value)) : value
    if (!data || typeof data !== 'object' || Array.isArray(data) || typeof data.texto !== 'string') return null
    if (data.imagem !== null && data.imagem !== undefined && (typeof data.imagem !== 'object' || typeof data.imagem.base64 !== 'string' || typeof data.imagem.mimetype !== 'string')) return null
    if (data.para !== null && data.para !== undefined && typeof data.para !== 'string') return null
    return { texto: data.texto, imagem: data.imagem ?? null, origem: data.origem, para: data.para ?? null }
  } catch {
    return null
  }
}

export function createSendQueue(max = 20) {
  const queue = []
  let ready = false
  return {
    push(item) {
      if (ready) return { queued: false, item }
      if (queue.length >= max) queue.shift()
      queue.push(item)
      return { queued: true }
    },
    setReady() {
      ready = true
      return queue.splice(0)
    },
    setNotReady() {
      ready = false
    },
    isReady: () => ready
  }
}

export function maskedNumber(number) {
  const digits = normalizeNumber(number)
  return digits.length > 9 ? `${digits.slice(0, 4)}*****${digits.slice(-4)}` : '****'
}
