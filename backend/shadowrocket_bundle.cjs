// Included only in the opt-in, read-only subscription publisher.
// The proxy image already ships this parser. No external feeds, credentials or
// dashboard token are passed to the publisher. Each request reads fresh files.
const YAML = require('/app/server/node_modules/yaml')
const {constants} = require('node:fs')
const {isIP} = require('node:net')
const supportedTypes = new Set(['http', 'ss', 'hysteria2', 'anytls', 'trojan', 'tuic', 'vless'])
const fields = [
  'type','server','port','uuid','password','username','cipher','network','udp',
  'tls','sni','servername','skip-cert-verify','client-fingerprint','fingerprint',
  'flow','ports','mport','hop-interval','up','down','congestion-controller',
  'udp-relay-mode','obfs','obfs-password','tfo','allow-insecure','packet-encoding'
]

function bundleIssue(issue) {
  throw Object.assign(new Error(issue), {issue})
}

function safeString(value) {
  return typeof value === 'string' && value.length <= 4096 && !/[\p{Cc}\p{Zl}\p{Zp}]/u.test(value)
}

function nodeName(value) {
  return safeString(value) && value.length > 0 && value.length <= 320 && value.trim() === value &&
    !/[,=#;"\\]|\/\//.test(value)
}

// Copy just connection fields. A subscription cannot supply rules, script paths,
// another provider, chained dialers, or management settings.
function mobileNode(raw, name) {
  if (!supportedTypes.has(raw.type) || raw['dialer-proxy'] || raw.plugin || raw['smux']?.enabled ||
      !nodeName(name) || !safeString(raw.server) || !raw.server ||
      !(isIP(raw.server) || /^[a-z0-9._-]+$/i.test(raw.server)) ||
      !Number.isInteger(Number(raw.port)) || Number(raw.port)<1 || Number(raw.port)>65535 ||
      !['tcp','ws',undefined,''].includes(raw.network)) return null

  const proxy = {name}
  for (const key of fields) {
    const value = raw[key]
    if (value == null) continue
    if (!safeString(value) && !Number.isFinite(value) && typeof value !== 'boolean') return null
    proxy[key] = value
  }
  proxy.port = Number(raw.port)
  if (raw.type !== 'http' && raw.type !== 'vless' && !raw.password) return null
  if (['tuic','vless'].includes(raw.type) && !raw.uuid) return null
  if (raw.alpn) {
    if (!Array.isArray(raw.alpn) || !raw.alpn.every(safeString)) return null
    proxy.alpn = raw.alpn
  }
  if (raw['reality-opts']) {
    const options = raw['reality-opts']
    if (!safeString(options['public-key']) || !safeString(options['short-id'] ?? '')) return null
    proxy['reality-opts'] = {'public-key':options['public-key'], 'short-id':options['short-id'] ?? ''}
  }
  if (raw.network === 'ws') {
    const ws = raw['ws-opts'] || {}
    const host = ws.headers?.Host ?? ws.headers?.host
    if (!safeString(ws.path ?? '/') || (host != null && !safeString(host)) ||
        Object.keys(ws.headers || {}).some(k=>k.toLowerCase() !== 'host')) return null
    proxy['ws-opts'] = {path:ws.path ?? '/'}
    if (host) proxy['ws-opts'].headers = {Host:host}
  }
  return proxy
}

function readProvider(directory, file) {
  if (!/^yj-nas-[0-9a-f]{20}\.yaml$/.test(file)) bundleIssue('sources')
  const fd = fs.openSync(path.join(directory, file), constants.O_RDONLY | constants.O_NOFOLLOW | constants.O_NONBLOCK)
  try {
    const stat = fs.fstatSync(fd)
    if (!stat.isFile() || !stat.size || stat.size > 2*1024*1024) bundleIssue('cache')
    const contents = fs.readFileSync(fd, 'utf8')
    const after = fs.fstatSync(fd)
    if (stat.size !== after.size || stat.mtimeMs !== after.mtimeMs) bundleIssue('cache')
    const parsed = YAML.parse(contents, {maxAliasCount:100, logLevel:'error'})
    if (!Array.isArray(parsed?.proxies) || !parsed.proxies.length) bundleIssue('cache')
    return parsed.proxies
  } finally {
    fs.closeSync(fd)
  }
}

function buildBundle(plan, directory='/providers') {
  const proxies = []
  const seen = new Set()
  const available = new Set()
  const counts = []
  let skipped = 0
  if (!plan || plan.sources.length < 1 || plan.sources.length > 12 ||
      plan.order.length < 2 || plan.order.length > 12 ||
      !plan.order.every(nodeName) || !plan.domains.length) bundleIssue('sources')
  for (const source of plan.sources) {
    const before = proxies.length
    for (const raw of readProvider(directory, source.file)) {
      if (!raw || !safeString(raw.name) || !raw.name || !raw.server || !raw.port || !raw.type)
        bundleIssue('cache')
      if (/^(剩余流量|套餐到期|距离下次重置|注意[:：])/.test(raw.name)) continue
      const name = raw.name + source.suffix
      const key = name.normalize('NFC').toLowerCase()
      if (seen.has(key)) bundleIssue('duplicate')
      seen.add(key)
      const node = mobileNode(raw, name)
      if (!node) {
        if (plan.order.includes(name)) bundleIssue('unsupported')
        skipped++
        continue
      }
      available.add(name)
      proxies.push(node)
      if (proxies.length > 3000) bundleIssue('cache')
    }
    if (before === proxies.length) bundleIssue('cache')
    counts.push(proxies.length - before)
  }
  const absent = []
  plan.order.forEach((name, index)=>{if (!available.has(name)) absent.push(index)})
  if (absent.length === plan.order.length) bundleIssue('empty')
  // Keep missing names in place: subscription-only refresh on iOS cannot edit
  // the policy group. A returning node must resolve in its original slot.
  const group = {name:'云鉴主备', type:'fallback', proxies:plan.order,
    url:'https://www.gstatic.com/generate_204', interval:600, lazy:false}
  const rules = plan.domains.map(domain=>'DOMAIN-SUFFIX,'+domain+','+group.name)
  rules.push('DOMAIN-SUFFIX,local,DIRECT',
    'IP-CIDR,127.0.0.0/8,DIRECT,no-resolve',
    'IP-CIDR,10.0.0.0/8,DIRECT,no-resolve',
    'IP-CIDR,172.16.0.0/12,DIRECT,no-resolve',
    'IP-CIDR,192.168.0.0/16,DIRECT,no-resolve',
    'IP-CIDR,169.254.0.0/16,DIRECT,no-resolve',
    'IP-CIDR6,::1/128,DIRECT,no-resolve',
    'IP-CIDR6,fc00::/7,DIRECT,no-resolve',
    'IP-CIDR6,fe80::/10,DIRECT,no-resolve',
    'DOMAIN-SUFFIX,cn,DIRECT', 'DOMAIN-SUFFIX,taobao.com,DIRECT',
    'GEOIP,CN,DIRECT', 'MATCH,PROXY')
  const body = YAML.stringify({mode:'rule', proxies, 'proxy-groups':[group], rules}, {lineWidth:0})
  const length = Buffer.byteLength(body)
  if (length > 4*1024*1024) bundleIssue('cache')
  const sha256 = crypto.createHash('sha256').update(body).digest('hex')
  return {body, info:{counts, skipped, absent, sha256, length}}
}

function manageBundle(directory, request) {
  try {
    // Validate every cache before committing. Only a plan, never credentials
    // or the generated YAML, is persisted in this service's volume.
    const info = request.action === 'publish' ? buildBundle(request.config).info : null
    const result = manage(directory, request)
    if (!result.issue && info) result.bundle = info
    return result
  } catch (error) {
    return {issue:error.issue || 'cache'}
  }
}
