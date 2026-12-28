const assert = require('node:assert/strict')
const http = require('node:http')
const yaml = require('/app/server/node_modules/yaml')
const sleep = ms => new Promise(resolve => setTimeout(resolve, ms))
const ids = ['a', 'b', 'a2', 'normal', 'new', 'extra']
const order = ['台（A）','台（B）','日（A）']
const groupName = '云鉴主备'
const testUrl = 'http://ai.test/check'
const ports = id => 13500 + ids.indexOf(id)
const proxyNode = (id, name) => ({type:'http', name, server:'127.0.0.1',port:ports(id)})
const replies = {}
const checked = {}
const reads = {A:0,B:0}
const extra = proxyNode('extra','other')
const feeds = { A: [extra,proxyNode('a2','日'),proxyNode('a','台')], B:[proxyNode('b','台'),extra] }
// Never serve the original primary even if the kernel starts before the panel.
if (process.argv[2]==='restart') feeds.A=null
function serve(port, handler) {
  const server = http.createServer(handler)
  server.on('connect', (req,socket) => {
    socket.on('error',()=>{})
    socket.write('HTTP/1.1 200 Connection Established\r\n\r\n')
    server.emit('connection',socket)
  })
  server.listen(port,'127.0.0.1')
}
for(const id of ids) serve(ports(id),(req,res)=>{
  if(req.url.endsWith('/check')) {
    checked[id] = (checked[id]||0)+1
    if(replies[id]===-1) return setTimeout(()=>req.socket.destroy(),6500)
    res.writeHead(replies[id]||204)
  } else res.writeHead(200,{'X-Route':id})
  res.end()
})
serve(13600,(req,res)=>{
  const key = req.url.slice(1)
  reads[key]++
  if(!feeds[key]) { res.writeHead(503); res.end(); return }
  res.end(yaml.stringify({proxies:feeds[key]}))
})
async function api(path,method='GET',data) {
  const r = await fetch('http://127.0.0.1:8080/api/control/profiles'+path,{
    headers:{Authorization:'Bearer isolated-only','Content-Type':'application/json'},
    method,body:JSON.stringify(data),signal:AbortSignal.timeout(20000)})
  if(!r.ok) throw Error(path + ' ' + r.status + ' '+await r.text())
  return r.json()
}
async function get(path) {
  return (await fetch('http://127.0.0.1:9090/'+path,{signal:AbortSignal.timeout(1500)})).json()
}
async function wait(desc,fn,ms=14500) {
  let last, start = Date.now()
  while(Date.now()-start<ms){
    try { await fn(); console.log('PASS',desc, Date.now()-start+'ms'); return }
    catch(e){last=e}
    await sleep(200)
  }
  console.log({checked,reads})
  throw last
}
function probe(host) {
  return new Promise((resolve,reject)=>{
    const req = http.get({host:'127.0.0.1',port:7890,path:'http://'+host+'/run',
      headers:{Host:host},agent:false,timeout:1200},res=>{
      res.resume()
      resolve(res.headers['x-route']||'blocked')
    })
    req.on('timeout',()=>req.destroy())
    req.on('error',()=>resolve('blocked'))
  })
}
async function check(desc,route,members=order){
  await wait(desc,async()=>{
    const group=(await get('proxies')).proxies[groupName]
    assert.deepEqual(group.all,members)
    assert.equal(await probe('api.openai.com'),route)
    assert.equal(await probe('claude.ai'),route)
    assert.equal(await probe('gemini.google.com'),route)
    assert.equal(await probe('example.org'),'normal')
    assert.equal(await probe('notopenai.com'),'normal')
    assert.equal(await probe('ad.test'),'blocked')
  })
}
function overlay(){
  const providers={}
  for(const key of ['A','B']) providers[key]={type:'http',url:'http://127.0.0.1:13600/'+key,
    interval:2,path:'./providers/'+key+'.yaml',proxy:'DIRECT',
    override:{'additional-suffix':'（'+key+'）'},'health-check':{enable:false,lazy:false}}
  return {
    'proxy-providers':providers,
    'append-proxy-groups':[{name:groupName,type:'fallback',use:['A','B'],url:testUrl,
      interval:1,lazy:false,timeout:1000,'expected-status':'204','empty-fallback':'REJECT',
      filter:order.map(x=>'\\A'+x+'\\z').join(String.fromCharCode(96))}],
    'prepend-rules':['openai.com','claude.ai','gemini.google.com'].map(x=>'DOMAIN-SUFFIX,'+x+','+groupName)
  }
}
const integrated=typeof publishNas==='function'
function plan(){
  const result=structuredClone(generated)
  const overlay=result.overlay
  for (const key of ['A','B']) {
    const spec=Object.values(overlay['proxy-providers']).find(p=>p.url===hash('https://mock.invalid/'+key))
    spec.url=hash('http://127.0.0.1:13600/'+key)
    spec.interval=2
  }
  const group=overlay['append-proxy-groups'][0]
  assert.equal(group.url,'https://chatgpt.com/robots.txt')
  assert.equal(group['expected-status'],'200')
  Object.assign(group,{interval:1,url:testUrl,'expected-status':'204'})
  return result
}
async function test(){
  await wait('dashboard ready',()=>api(''))
  const base = {mode:'rule','mixed-port':7890,proxies:[proxyNode('normal','old')],
    'proxy-groups':[{name:'ordinary',type:'select',proxies:['old']}],
    rules:['DOMAIN,ad.test,REJECT','DOMAIN-KEYWORD,openai,ordinary','MATCH,ordinary']}
  if(process.argv[2]==='initial') {
    const first = await api('','POST',{name:'main',type:'local',content:yaml.stringify(base)})
    if(integrated){
      for(const key of ['A','B']) await api('/import','POST',{url:'http://127.0.0.1:13600/'+key,name:key})
      await api('/'+first.id+'/activate','POST')
      const missing=plan()
      const feedsToMatch=Object.values(missing.overlay['proxy-providers'])
      feedsToMatch[1].url=hash('https://not-installed.invalid')
      missing.rows[0].name='absent'
      const blocked=await publishNas(missing,'preview')
      assert.ok(blocked.issue.includes('同名订阅（B）') && blocked.missing.includes(order[0]))
      assert.deepEqual(blocked.differentSources,['（B）'])
      await assert.rejects(publishNas(missing,'apply',blocked.revision),Notice)
      console.log('PASS missing subscription and missing node reported separately')
      feedsToMatch[1].override['additional-suffix']='（not-present）'
      const absent=await publishNas(missing,'preview')
      assert.deepEqual(absent.missingSources,['（not-present）'])
      await assert.rejects(publishNas(missing,'apply',absent.revision),Notice)
      const preview=await publishNas(plan(),'preview')
      assert.ok(!preview.live && !preview.enabled && !preview.issue)
      await assert.rejects(publishNas(plan(),'apply','stale'),Notice)
      assert.equal(await probe('api.openai.com'),'normal')
      const report=await publishNas(plan(),'apply',preview.revision)
      assert.ok(report.matches && report.live)
      console.log('PASS preview, stale revision guard, apply and verify')
    } else {
      await api('','POST',{name:'test',type:'merge',content:yaml.stringify(overlay())})
      await api('/'+first.id+'/activate','POST')
    }
    await check('domain routing and interleaved A B A order','a')
    console.log(await get('version'))
    await wait('native probes selected only',async()=>{assert.ok(checked.a && checked.b && checked.a2);assert.ok(!checked.extra)})
    replies.a=403
    await check('403 fallback A to B','b')
    replies.b=-1
    await check('B times out, falls back to A2','a2')
    replies.a=204
    await check('recover primary','a')
    replies.b=204
    feeds.A=[proxyNode('new','台'),proxyNode('a2','日'),extra]
    await check('automatic address update','new')
    feeds.A=[proxyNode('a2','日'),extra]
    await check('primary removed','b',order.slice(1))
    feeds.B=[extra]
    await check('last B member removed','a2',order.slice(2))
    feeds.A=[extra]
    await check('empty selection blocked','blocked',['REJECT'])
    feeds.B=[proxyNode('b','台'),extra]
    feeds.A=[proxyNode('new','台'),proxyNode('a2','日'),extra]
    await check('returned in original order','new')
    const before=reads.A
    feeds.A=null
    await wait('feed retry',async()=>assert.ok(reads.A>before))
    await check('503 preserves cache','new')
  } else {
    await check('container restart preserves route and cache','new')
    feeds.A=[proxyNode('a2','日'),extra]
    await check('auto-update after restart','b',order.slice(1))
    feeds.A=[proxyNode('a2','日'),proxyNode('a','台')]
    const second = await api('','POST',{name:'other',type:'local',content:yaml.stringify(base)})
    await api('/'+second.id+'/activate','POST')
    await check('merge persistent across profile switch','a')
    if(integrated){
      const preview=await publishNas(plan(),'preview')
      assert.ok(preview.live && preview.matches)
      const reversed=plan()
      reversed.rows.reverse()
      const group=reversed.overlay['append-proxy-groups'][0]
      const sep=String.fromCharCode(96)
      group.filter=group.filter.split(sep).reverse().join(sep)
      const update=await publishNas(reversed,'preview')
      assert.ok(!update.issue,update.issue)
      await publishNas(reversed,'apply',update.revision)
      await check('change published priority','a2',[...order].reverse())
      const reset=await publishNas(plan(),'preview')
      await publishNas(plan(),'apply',reset.revision)
      const single=plan()
      single.rows=single.rows.slice(0,2)
      single.rows[0]={...single.rows[0],name:'absent',label:'absent（A）'}
      single.overlay['append-proxy-groups'][0].filter=['^absent（A）$','^台（B）$'].join(sep)
      const partial=await publishNas(single,'preview')
      assert.deepEqual(partial.missing,['absent（A）'])
      const onlyB=await publishNas(single,'apply',partial.revision)
      assert.deepEqual(onlyB.skipped,['absent（A）'])
      await check('apply with just one matching node','b',[order[1]])
      assert.ok((await publishNas(single,'apply',onlyB.revision)).unchanged)
      const full=await publishNas(plan(),'preview')
      await publishNas(plan(),'apply',full.revision)
      const broken=plan()
      broken.rows=broken.rows.map(r=>({...r,label:'missing-'+r.label}))
      broken.overlay['append-proxy-groups'][0].filter='^never$'
      const changed=await publishNas(broken,'preview')
      await assert.rejects(publishNas(broken,'apply',changed.revision),/已恢复/)
      await check('rollback on failed runtime verification','a')
      const current=await publishNas(plan(),'preview')
      const disabled=await publishNas(plan(),'disable',current.revision)
      assert.ok(!disabled.live && !disabled.enabled)
      assert.equal(await probe('api.openai.com'),'normal')
      console.log('PASS disable NAS only')
    }
  }
  assert.ok(!checked.extra)
  console.log({checked,reads})
}
test().then(()=>process.exit(0)).catch(e=>{console.error(e);process.exit(1)})
