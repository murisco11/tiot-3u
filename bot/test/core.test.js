import test from 'node:test'
import assert from 'node:assert/strict'
import { buildIncoming, createRateLimiter, createSendQueue, decideMessage, isAuthorized, normalizeNumber, validateOutgoing } from '../src/core.js'

test('normaliza e autoriza celulares brasileiros com ou sem nono dígito', () => {
  assert.equal(normalizeNumber('55 84 1234-5678'), '5584912345678')
  assert.equal(normalizeNumber('5584912345678'), '5584912345678')
  assert.equal(isAuthorized('558412345678', ['5584912345678']), true)
})

test('modo self aceita só mensagem própria no chat do dono autorizado', () => {
  const info = { wid: { _serialized: '5584912345678@c.us' }, lid: { _serialized: '123456@lid' } }
  assert.equal(decideMessage({ fromMe: true, to: '5584912345678@c.us' }, 'self', info, '', ['5584912345678']).accept, true)
  assert.equal(decideMessage({ fromMe: true, to: '123456@lid' }, 'self', info, '', ['5584912345678']).accept, true)
  assert.equal(decideMessage({ fromMe: true, to: '999@c.us' }, 'self', info, '', ['5584912345678']).accept, false)
  assert.equal(decideMessage({ fromMe: false, from: '5584912345678@c.us' }, 'self', info, '', ['5584912345678']).accept, false)
  assert.equal(decideMessage({ fromMe: true, to: '5584912345678@c.us' }, 'self', info, '', []).reason, 'owner_unauthorized')
})

test('modo contatos aceita autorizado resolvido via LID e ignora grupos e o próprio bot', () => {
  const auth = ['5584912345678']
  assert.equal(decideMessage({ fromMe: false, from: '123@lid' }, 'contatos', {}, '558412345678', auth).accept, true)
  assert.equal(decideMessage({ fromMe: false, from: '1@g.us' }, 'contatos', {}, '', auth).accept, false)
  assert.equal(decideMessage({ fromMe: true, from: '5584912345678@c.us' }, 'contatos', {}, '', auth).accept, false)
  assert.equal(decideMessage({ fromMe: false, from: '123@lid', body: 'x\u2063' }, 'contatos', {}, '5584912345678', auth).accept, false)
})

test('limitador aplica janela deslizante e avisa apenas uma vez por minuto', () => {
  let now = 100000
  const check = createRateLimiter(2, () => now)
  assert.equal(check('5584912345678').allowed, true)
  now += 1000
  assert.equal(check('5584912345678').allowed, true)
  now += 1000
  assert.equal(check('5584912345678').warn, true)
  assert.equal(check('5584912345678').warn, false)
  now += 60000
  assert.equal(check('5584912345678').allowed, true)
})

test('monta JSON de entrada conforme contrato', () => {
  assert.deepEqual(buildIncoming({ id: 'abc', de: '55 84 1234-5678', texto: 'oi', ts: '2026-01-01T00:00:00Z' }), { id: 'abc', de: '5584912345678', texto: 'oi', ts: '2026-01-01T00:00:00Z', audio: null })
})

test('valida JSON de saída e descarta conteúdo inválido', () => {
  assert.deepEqual(validateOutgoing('{"texto":"Oi","imagem":null,"para":null}'), { texto: 'Oi', imagem: null, origem: undefined, para: null })
  assert.equal(validateOutgoing('{'), null)
  assert.equal(validateOutgoing({ texto: 3 }), null)
  assert.equal(validateOutgoing({ texto: 'x', imagem: { mimetype: 'image/png' } }), null)
})

test('fila mantém no máximo vinte mensagens até ficar pronto', () => {
  const queue = createSendQueue(20)
  for (let i = 0; i < 21; i++) queue.push(i)
  const pending = queue.setReady()
  assert.equal(pending.length, 20)
  assert.equal(pending[0], 1)
  assert.equal(queue.isReady(), true)
})
