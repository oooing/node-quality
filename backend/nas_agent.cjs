// Executed over authenticated SSH inside the MetaCubeXD container.
// Subscription URLs and the dashboard token never leave the NAS.
const crypto = require('node:crypto')
const YAML = require('/app/server/node_modules/yaml')
const overlayName = '云鉴 · NAS AI 主备'
const marker = '# yunjian-nas-v1 '
const hash = value => crypto.createHash('sha256').update(value).digest('hex')
class Notice extends Error {}

async function request(path, method='GET', data) {
  const panel = path.startsWith('/profiles')
  const port = panel ? process.env.CONTROL_PORT || 8080 : process.env.CLASH_API_PORT || 9090
  const token = panel ? process.env.CONTROL_TOKEN : process.env.CLASH_SECRET
  const url = 'http://127.0.0.1:'+Number(port)+(panel ? '/api/control' : '')+path
  const response = await fetch(url, {
    method, redirect:'error', signal:AbortSignal.timeout(method==='POST' ? 70000 : 6000),
    headers:{Authorization:'Bearer '+(token||''), 'Content-Type':'application/json'},
    body:JSON.stringify(data)
  })
  if (!response.ok) throw new Error('NAS API '+response.status)
  if(response.status!==204) return response.json()
}

// Read-only preflight for mobile downloads. Old provider files can outlive
// their source. Never accept a file name alone as proof of an active source.
async function hasMobileSources(sources) {
  const profiles = await request('/profiles')
  const own = profiles.filter(p=>p.name===overlayName)
  if (own.length !== 1 || own[0].type !== 'merge' || own[0].enabled === false) return false
  const text = (await request('/profiles/'+own[0].id)).content
  if (text.split('\n',1)[0] !== marker+hash(text.slice(text.indexOf('\n')+1))) return false
  const providers = YAML.parse(text)['proxy-providers']
  const current = (await request('/providers/proxies')).providers
  return sources.every(source=>{
    const key = '云鉴订阅-' + source.file.slice(7,-5)
    const provider = providers?.[key]
    return provider?.type === 'http' && provider.path === './providers/'+source.file &&
      provider.override?.['additional-suffix'] === source.suffix &&
      hash(provider.url) === source.hash && current[key]?.vehicleType === 'HTTP' &&
      profiles.filter(p=>p.type==='remote' && p.url===provider.url).length === 1
  })
}

async function inspectNas(plan) {
  const profiles = await request('/profiles')
  const active = profiles.find(p=>p.active)
  if(!active) throw new Notice('NAS 尚未启用基础订阅。')
  const version = await request('/version')
  if(!version.meta || !/^v?1\.19\.(2[7-9]|[3-9]\d)$/.test(version.version))
    throw new Notice('NAS 内核版本未验证，已停止写入。')
  const matches = profiles.filter(p=>p.name===overlayName)
  const own = matches[0]
  const prior = own && (await request('/profiles/'+own.id)).content
  if(own && (matches.length!==1 || own.type!=='merge' || own.baseProfileId || own.managedBy ||
      !prior.startsWith(marker) || prior.split('\n',1)[0]!==marker+hash(prior.slice(prior.indexOf('\n')+1))))
    throw new Notice('NAS 存在同名配置或配置已被手动修改，已停止覆盖。')
  const cfg = YAML.parse((await request('/profiles/'+active.id)).content)
  const device = await request('/configs')
  const proxies = (await request('/proxies')).proxies
  const running = proxies[plan.group]
  const rules = (await request('/rules')).rules
  // A previous release's scope can still be live while new domains are pending.
  const applied = prior && YAML.parse(prior)['prepend-rules']
  const live = device.mode.toLowerCase()==='rule' && running?.type==='Fallback' &&
    Array.isArray(applied) && applied.length>0 && applied.every((rule,i)=>
      rules[i]?.type==='DomainSuffix' && rules[i].proxy===plan.group &&
      rule==='DOMAIN-SUFFIX,'+rules[i].payload+','+plan.group)
  const report = {active:active.name.includes('://') ? '当前订阅' : active.name, enabled:!!own && own.enabled!==false, live:!!live,
    current:live ? running.now : '', members:live ? running.all : [], missing:[], missingSources:[], differentSources:[], issue:plan.issue}
  let content
  if(!report.issue){
    const overlay=plan.overlay
    const sources = new Map()
    const providers = overlay['proxy-providers']
    const duplicates = []
    for(const [key,spec] of Object.entries(providers)){
      const found=profiles.filter(p=>p.type==='remote' && p.url && hash(p.url)===spec.url)
      if(found.length!==1) {
        const label=spec.override['additional-suffix']
        if(found.length) duplicates.push(label)
        else if(profiles.some(p=>p.type==='remote' && '（'+p.name+'）'===label))
          report.differentSources.push(label)
        else report.missingSources.push(label)
        continue
      }
      const src=found[0]
      const cached=YAML.parse((await request('/profiles/'+src.id)).content)
      sources.set(key,(cached.proxies||[]).map(p=>p.name))
      spec.url=src.url
      spec.header={'User-Agent':[src.userAgent||'clash.meta']}
    }
    for(const item of plan.rows){
      if(!sources.has(item.key)) continue
      const count=sources.get(item.key).filter(name=>name===item.name).length
      if(count>1) report.issue='NAS 订阅中存在重名节点，无法确认顺序。'
      if(!count) report.missing.push(item.label)
    }
    if(report.missingSources.length) report.issue='NAS 缺少订阅'+report.missingSources.join('、')+'。请在 NAS「配置文件」中添加同一订阅后再同步。'
    if(report.differentSources.length) report.issue=(report.issue||'')+'同名订阅'+report.differentSources.join('、')+'的链接不同，请先核对电脑和 NAS 的订阅来源。'
    if(duplicates.length) report.issue=(report.issue||'')+'NAS 订阅重复'+duplicates.join('、')+'，请核对来源。'
    if(!report.issue) {
      const body=YAML.stringify(overlay,{lineWidth:0})
      content=marker+hash(body)+'\n'+body
      if(device.mode.toLowerCase()!=='rule') report.issue='NAS 需使用规则模式。'
      if(profiles.some(p=>p.id!==own?.id && ['merge','script'].includes(p.type) && p.enabled!==false &&
        (!p.baseProfileId || p.baseProfileId===active.id))) report.issue='当前订阅还有其他扩展，需先检查合并冲突。'
      if((cfg['proxy-groups']||[]).some(g=>g.name===plan.group || g['include-all'] || g['include-all-providers']) ||
        Object.keys(providers).some(k=>cfg['proxy-providers']?.[k]) ||
        plan.rows.some(row=>(cfg.proxies||[]).some(p=>p.name===row.label)) || (running&&!own))
        report.issue='NAS 已有同名线路或自动包含全部来源的分组，不能安全合并。'
    }
  }
  report.revision=hash(JSON.stringify([profiles,prior,content,plan.target,device.mode,report.missing]))
  const expected=plan.rows.map(r=>r.label).filter(name=>report.members.includes(name))
  report.matches=report.enabled && live && prior===content && !report.issue &&
    expected.length>0 && JSON.stringify(expected)===JSON.stringify(report.members)
  if(report.matches) report.skipped=plan.rows.map(r=>r.label).filter(name=>!report.members.includes(name))
  return {report,active,own,prior,content}
}

async function publishNas(plan, action, revision) {
  if(action==='domains') {
    const {mode} = await request('/configs')
    const {rules} = await request('/rules')
    return {mode, rules:rules.filter(rule=>rule.proxy===plan.group)
      .map(({type,payload,proxy})=>({type,payload,proxy}))}
  }
  // inspectNas resolves URL fingerprints in a private copy of the plan.
  const inspect=()=>inspectNas(structuredClone(plan))
  const {report,active,own,prior,content}=await inspect()
  if(action==='preview') return report
  if(report.revision!==revision) throw new Notice('清单或 NAS 配置有变化，请重新预览。')
  const remove=action==='disable'
  if(remove ? !report.enabled : action!=='apply' || report.issue || !content)
    throw new Notice('当前不能应用，请重新预览。')
  if(!remove && report.matches) return {...report, unchanged:true}
  const activate=async()=>{
    if(!(await request('/profiles')).some(p=>p.active && p.id===active.id))
      throw new Notice('NAS 当前订阅已变化，请重新核对。')
    await request('/profiles/'+active.id+'/activate','POST')
  }
  let id=own?.id
  try {
    if(own) await request('/profiles/'+id,'PUT',remove ? {enabled:false} : {enabled:true,content})
    else id=(await request('/profiles','POST',{name:overlayName,type:'merge',content})).id
    await activate()
    const deadline = Date.now() + 60000
    let attempt = 0
    for (;;) {
      await new Promise(resolve=>setTimeout(resolve, ++attempt <= 4 ? 800 : 2000))
      try {
        const next=(await inspect()).report
        if(remove) {
          if(!next.enabled && !(await request('/proxies')).proxies[plan.group]) return next
        } else if (next.matches) {
          // Wait for slow providers before reporting a skipped node.
          if (next.skipped.every(name=>next.missing.includes(name)) || Date.now() >= deadline) return next
        }
      } catch { /* Wait for the new kernel and providers. */ }
      if (Date.now() >= deadline) break
    }
    throw new Error('not confirmed')
  } catch {
    if(!id) throw new Notice('NAS 未确认写入，请重新预览。')
    try {
      const current=await request('/profiles/'+id)
      if(current.content!==(remove?prior:content)) throw new Error('changed')
      if(own) await request('/profiles/'+id,'PUT',{content:prior,enabled:own.enabled!==false})
      else await request('/profiles/'+id,'DELETE')
      await activate()
      const restored=(await inspect()).report
      if(restored.live!==report.live || restored.enabled!==report.enabled) throw new Error('restore')
    } catch { throw new Notice('无法确认恢复结果，请检查 NAS 面板中的当前订阅及云鉴扩展。') }
    throw new Notice('未确认新配置或没有匹配线路，已恢复 NAS 原配置。')
  }
}
