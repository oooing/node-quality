// One private download per service, with management available only via SSH.
const http = require('node:http')
const fs = require('node:fs')
const crypto = require('node:crypto')
const path = require('node:path')

function readState(directory) {
  const file = path.join(directory, 'current.json')
  if (!fs.existsSync(file)) return null
  const state = JSON.parse(fs.readFileSync(file, 'utf8'))
  if (state.format !== 'yunjian-shadowrocket-v1') throw new Error('Unknown state')
  return state
}

function writeState(directory, state) {
  const pending = path.join(directory, '.new-' + crypto.randomUUID())
  fs.writeFileSync(pending, JSON.stringify(state), {flag:'wx', mode:0o644})
  fs.renameSync(pending, path.join(directory, 'current.json'))
}

// Only run over SSH via docker exec. The unprivileged HTTP process cannot write the volume.
function manage(directory, request) {
  const {action, config, expected, version} = request
  const prior = readState(directory)
  if (expected && prior?.id !== expected) return {issue:'changed'}
  const samePlan = JSON.stringify(prior?.config) === JSON.stringify(config)
  // Allow retrying the exact same publish if the SSH response was lost.
  if (expected && !prior.revoked && action !== 'link' && prior.version !== request.priorVersion &&
      !(action === 'publish' && samePlan)) return {issue:'changed'}
  if (action === 'revoke') {
    if (!expected) return {issue:'changed'}
    writeState(directory, {format:'yunjian-shadowrocket-v1', id:expected, revoked:true})
    return {revoked:true}
  }
  const current = prior && !prior.revoked ? prior : null
  if (action === 'link' && !current) return {issue:'missing'}
  if (action === 'publish') {
    if (current && !expected && !samePlan) return {issue:'changed'}
    if (expected && !current) return {issue:'missing'}
    const state = {
      format:'yunjian-shadowrocket-v1',
      id:current?.id || crypto.randomUUID(),
      key:current?.key || crypto.randomBytes(24).toString('hex'),
      version, config
    }
    writeState(directory, state)
  }
  const {id, key, version:stored} = readState(directory)
  return {id, key, version:stored}
}

function downloadServer(directory, renderBundle=null) {
  const file = renderBundle ? 'Yunjian.yaml' : 'Yunjian.conf'
  return http.createServer((req, res) => {
    res.setHeader('Cache-Control', 'private, no-store')
    res.setHeader('X-Content-Type-Options', 'nosniff')
    res.setHeader('Referrer-Policy', 'no-referrer')
    try {
      const state = readState(directory)
      if (state?.key && !state.revoked && req.url === '/'+state.key+'/'+file &&
          (req.method === 'GET' || req.method === 'HEAD')) {
        const bundle = renderBundle ? renderBundle(state.config) : null
        const content = bundle ? bundle.body : state.config
        if (bundle) res.setHeader('X-Yunjian-Digest', bundle.info.sha256)
        res.writeHead(200, {
          'Content-Type':'text/plain; charset=utf-8',
          'Content-Length':Buffer.byteLength(content)
        })
        return res.end(req.method === 'HEAD' ? undefined : content)
      }
    } catch {
      res.writeHead(503)
      return res.end()
    }
    res.writeHead(404)
    res.end()
  })
}

module.exports = {manage, downloadServer}
