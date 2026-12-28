import React, {useEffect, useState} from 'react';
import {Dialog} from '@astryxdesign/core/Dialog';
import {Check, Copy, Download, LoaderCircle, LockKeyhole, RefreshCw, Wifi, X} from 'lucide-react';
import {QRCodeSVG} from 'qrcode.react';
import {api} from './api.js';
import {B, IB} from './shared.jsx';

const endpoint = '/api/ai-shadowrocket';
const targets = {local:'本机 Clash', nas:'NAS 的 AI 分流', both:'本机 Clash 和 NAS 的 AI 分流'};

function revealSection({currentTarget}) {
  if (currentTarget.open) currentTarget.scrollIntoView({block:'nearest'});
}

function DeviceGuide({online=false, bundle=false}) {
  return <section className="sr-guide" aria-label="小火箭使用步骤">
    <p><strong>首次使用</strong>{bundle?'点配置 → Yunjian.conf → 使用配置。首页会多一份合并订阅。':'先添加对应订阅，再点 Yunjian.conf → 使用配置。'}</p>
    <p><strong>全局路由</strong>首页 → 全局路由 → 配置。选「代理」会跳过 AI 分流。</p>
    {bundle && <p><strong>节点更新</strong>设置 → 更新 → 订阅 → 打开时更新。此开关影响所有允许更新的订阅。</p>}
    {online && <p><strong>{bundle?'规则与顺序':'立即更新'}</strong>配置 → Yunjian.conf → 更新，无需重新扫码。</p>}
    <details onToggle={revealSection}>
      <summary>{online?'如何检查分流和自动更新':'如何检查分流'}</summary>
      <p>点 Yunjian.conf 右侧的 ⓘ → 测试规则，输入 chatgpt.com。策略应为「云鉴主备」。这里只检查规则。</p>
      {bundle && <p>NAS 订阅更新后，下次拉取会读到新节点。仅刷新首页订阅不会更新主备顺序和规则。实测小火箭将线路探测间隔设为 600 秒，以设备显示为准。</p>}
      {online && <p>如需自动后台更新，在「设置 → 更新」中分别设置「配置」和「订阅」。配置更新主备顺序和域名，订阅更新节点地址。后台执行时间由系统安排。</p>}
    </details>
  </section>;
}

function BundleReport({published}) {
  if (published?.mode!=='bundle') return null;
  const missing = published.absent.map(index=>index?'备用 '+index:'主线');
  return <div className="sr-report">
    <span>发布时共 {published.count} 个节点 · {published.sources.map(s=>s.name+' '+s.count).join('、')}</span>
    {missing.length>0 && <p className="nas-missing">{missing.join('、')} 暂缺，已保留顺序。{missing.length===published.ids.length-1?'仅匹配一条，暂时没有备用。':''}</p>}
    {published.skipped>0 && <p className="nas-missing">另有 {published.skipped} 个节点不支持合并，已跳过。</p>}
  </div>;
}

function PublishedOrder({published}) {
  if (!published?.names?.length) return null;
  return <details className="sr-order" onToggle={revealSection}>
    <summary>核对主备顺序 · {published.names.length} 条</summary>
    <p className="q-muted">在小火箭点 Yunjian.conf 右侧的 ⓘ → 代理分组 → 云鉴主备右侧的 ⓘ，按顺序核对。</p>
    <ol>
      {published.names.map((name,index)=><li key={name}>
        <span>{index?'备用 '+index:'主线'}</span><b>{name}</b>
      </li>)}
    </ol>
  </details>;
}

function ConfigCode({url, quick=false, children}) {
  const [camera, setCamera] = useState(false);
  // Shadowrocket's Home scanner silently ignores the config/add scheme.
  // The file URL works in both Home and Config. Keep the scheme for Apple's Camera.
  const payload = camera ? 'shadowrocket://config/add/'+url : url;
  return <>
    <QRCodeSVG value={payload} title={camera?'系统相机打开小火箭':'小火箭配置下载地址'}
      size={quick?212:176} level="M" marginSize={4}/>
    <section className="sr-scan">
      <div role="group" aria-label="扫码方式" className="q-segment">
        <button type="button" aria-pressed={!camera} onClick={()=>setCamera(false)}>小火箭扫码</button>
        <button type="button" aria-pressed={camera} onClick={()=>setCamera(true)}>系统相机</button>
      </div>
      <p role="status" className="sr-scan-tip">{camera
        ? '用苹果相机扫码，点「在 Shadowrocket 中打开」。'
        : '打开小火箭「配置」，点左上角扫码。'}</p>
      {children}
      <CopyLink url={url} primary={quick}/>
    </section>
  </>;
}

function ScanHelp({lan, bundle}) {
  return <details className="sr-scan-help" onToggle={revealSection}>
    <summary>扫码后没反应？</summary>
    {lan && bundle && <p>从首页扫码时，订阅名可能显示为 NAS 地址。先到「配置」找 Yunjian.conf，已有就不用重扫。</p>}
    <p>找不到文件时，选「小火箭扫码」，在小火箭「配置」页左上角重扫。也可复制链接，在「配置 → ＋」粘贴并下载。</p>
    {lan && <p>如下载失败，请确认手机能访问家里的 NAS，并在「设置 → 隐私与安全性 → 本地网络」允许 Shadowrocket 访问。</p>}
  </details>;
}

function CopyLink({url, primary=false}) {
  const [copied, setCopied] = useState(false);
  const [manual, setManual] = useState(false);
  useEffect(()=>{
    if (!copied) return;
    const timer = setTimeout(()=>setCopied(false), 2400);
    return ()=>clearTimeout(timer);
  }, [copied]);
  async function copy() {
    try {
      await navigator.clipboard.writeText(url);
      setManual(false);
      setCopied(true);
    } catch {
      setCopied(false);
      setManual(true);
    }
  }
  return <>
    <B icon={copied?Check:Copy} variant={primary?'primary':'secondary'} onClick={copy}>
      {copied?'已复制':'复制配置链接'}
    </B>
    {manual && <label className="sr-manual">请手动复制链接
      <input aria-label="配置链接" className="q-input" readOnly value={url}
        autoFocus onFocus={e=>e.target.select()} onClick={e=>e.target.select()}/>
    </label>}
  </>;
}

export function ShadowrocketLink({close, onManage}) {
  const [attempt, setAttempt] = useState(0);
  const [result, setResult] = useState(null);
  const [error, setError] = useState('');
  const bundle = result?.mode==='bundle';

  useEffect(()=>{
    const controller = new AbortController();
    const {signal} = controller;
    api(endpoint, {action:'lan-link'}, {signal}).then(data=>{
      if (!signal.aborted) setResult(data);
    }).catch(e=>{
      if (!signal.aborted) setError(e.message);
    });
    return ()=>controller.abort();
  }, [attempt]);

  return <Dialog isOpen onOpenChange={open=>!open&&close()} padding={0} width={540}
    className="r-dialog production-dialog q-sheet" aria-labelledby="sr-quick-title">
    <div className="r-dialog-head">
      <h2 id="sr-quick-title">小火箭配置</h2>
      <IB icon={X} label="关闭" onClick={close}/>
    </div>
    <div className="r-dialog-body q-content nas-body sr-quick">
      {error ? <div className="sr-quick-state">
        <p role="alert">{error}</p>
        <B variant="secondary" icon={RefreshCw} onClick={()=>{setError('');setAttempt(n=>n+1)}}>重试</B>
      </div> : !result ? <p role="status" className="nas-progress">
        <LoaderCircle size={18}/>正在核对 NAS 上的配置…
      </p> : !result.available ? <div className="sr-quick-state">
        <h3>尚未发布小火箭配置</h3>
        <p>在「AI 主备」将同步目标选为「仅小火箭」，打开「小火箭设置」发布合并订阅。</p>
        <B variant="secondary" onClick={onManage}>前往 AI 主备</B>
      </div> : <>
        <div className="sr-quick-main">
          <ConfigCode url={result.url} quick>
            <p>{bundle?result.sources+' 份订阅 · '+result.lines+' 条主备':'需先在小火箭中添加对应订阅'}</p>
            <p className="sr-network"><Wifi size={15}/>NAS 内网 · {new URL(result.url).host}</p>
          </ConfigCode>
        </div>
        <div className="sr-quick-steps">
          <p>手机连上家里 Wi-Fi。导入后，「配置」里会有 <b>Yunjian.conf</b>{bundle?'，首页会有 Yunjian 订阅。':'。'}</p>
          <ScanHelp lan bundle={bundle}/>
          <details onToggle={revealSection}>
            <summary>如何启用和更新？</summary>
            <p>点 Yunjian.conf → 使用配置，首页「全局路由」选「配置」。</p>
            {bundle && <p>更新节点，在首页刷新 Yunjian 订阅。</p>}
            <p>更新分流和主备顺序，在「配置」中点 Yunjian.conf → 更新。无需重新扫码。</p>
          </details>
        </div>
        <p className="sr-private"><LockKeyhole size={14}/>{bundle?'含节点密码，请勿分享二维码或链接。':'请勿分享二维码或链接。'}</p>
      </>}
    </div>
  </Dialog>;
}

export function MobileLink({result}) {
  const bundle = result.published?.mode==='bundle';
  return <div className="sr-link">
    <ConfigCode url={result.url}/>
    <ScanHelp lan={result.url.startsWith('http:')} bundle={bundle}/>
    <p className={bundle?'nas-missing':'q-muted'}>{bundle?'文件含节点密码，请勿分享二维码或链接。':'请勿分享二维码或链接。'}{result.url.startsWith('http:') && '仅限可信局域网。'}</p>
    <BundleReport published={result.published}/>
    <DeviceGuide online bundle={bundle}/>
    {result.current!==false && <PublishedOrder published={result.published}/>}
  </div>;
}

export function Shadowrocket({autoSync, info, ids, valid, destination, unified, continueNas, close}) {
  const also = autoSync ? destination : '';
  const [settings, setSettings] = useState(null);
  const [form, setForm] = useState(null);
  const [progress, setProgress] = useState('正在读取小火箭设置…');
  const [error, setError] = useState('');
  const [preview, setPreview] = useState('');
  const [file, setFile] = useState('');
  const [result, setResult] = useState(null);
  const [revoking, setRevoking] = useState(false);
  const [revoked, setRevoked] = useState(false);
  const [editingNames, setEditingNames] = useState(false);
  const busy = !!progress;
  const published = settings?.published;
  const bundle = form?.mode==='bundle';
  const downloadPort = bundle ? 18440 : 18438;
  const lines = ids.map(id=>info.lines.find(line=>line.id===id)).filter(Boolean);
  const sources = [...new Set(lines.map(line=>line.profile_name))];
  const displayName = line=>bundle ? line?.name+'（'+line?.profile_name+'）' : (form.aliases[line?.id]?.trim() || line?.name);
  const orderChanged = published && form && (published.ids.length!==ids.length ||
    ids.some((id,i)=>published.ids[i]!==id || (published.names &&
      published.names[i] !== displayName(lines[i]))));
  const dismiss = ()=>close(!!result?.saved);

  useEffect(()=>{
    const controller = new AbortController();
    const {signal} = controller;
    api(endpoint, {action:'settings'}, {signal}).then(data=>{
      if (signal.aborted) return;
      const initial = {host:'', user:'', port:22, ...data.target, base:data.base,
        origin:data.origin, aliases:data.aliases, mode:data.published?.mode || 'overlay'};
      setSettings(data);
      setForm(initial);
      if (autoSync && data.published) submit('publish', initial, true);
      else setProgress('');
    }).catch(e=>{
      if (!signal.aborted) {
        setError(e.message);
        setProgress('');
      }
    });
    return ()=>controller.abort();
  }, []);

  function update(patch) {
    setForm({...form, ...patch});
    setPreview('');
    setFile('');
    setError('');
  }
  function field(key) {
    return {className:'q-input', value:form[key], autoComplete:'off',
      onChange:event=>update({[key]:event.target.value})};
  }

  async function submit(action, values=form, automatic=false) {
    const labels = {preview:'正在生成预览…', export:'正在导出配置…', folder:'正在打开目录…',
      publish:'正在发布并核对下载内容…', link:'正在读取下载链接…', revoke:'正在停用链接…'};
    setProgress(labels[action]);
    setError('');
    setRevoked(false);
    try {
      const request = {action};
      if (['preview','export','publish'].includes(action)) {
        const aliases = Object.fromEntries(ids.filter(id=>values.aliases[id]?.trim()).map(id=>[id, values.aliases[id].trim()]));
        Object.assign(request, {ids, revision:info.revision, aliases, base:values.base.trim(), mode:values.mode});
        if (action==='publish') {
          Object.assign(request, {host:values.host.trim(), port:values.port, user:values.user.trim(),
            origin:values.origin.trim(), confirm:true, saveDraft:!also,
            includeNodes:values.mode==='bundle' && !automatic});
        }
      }
      if (action==='revoke') request.confirm = true;
      const next = await api(endpoint, request);
      if (action==='preview') setPreview(next.config);
      if (action==='export') setFile(next.path);
      if (action==='link') setResult({...next, linkOnly:true, published});
      if (action==='revoke') {
        setSettings({...settings, published:null});
        setRevoked(true);
        setRevoking(false);
      }
      if (action!=='publish') return;
      if (next.error) {
        setSettings(current=>({...current, published:next.published}));
        setError(next.error+(also?' 其他目标尚未同步。':''));
        return;
      }
      if (also==='nas' || also==='both') {
        continueNas(next);
        return;
      }
      if (also==='local') {
        setProgress('小火箭配置已发布，正在同步本机 Clash…');
        try {
          const local = await api('/api/ai-failover', {action:'publish', revision:info.revision,
            ids, unified:!!unified, reactivate:true, confirm:true});
          next.local = local.pending ? '已写入，等待 Clash 确认' : '同步成功';
          next.saved = true;
        } catch (e) {
          next.local = '未确认同步';
          setError(e.message);
        }
      }
      setResult(next);
    } catch (e) {
      setError(e.message+(action==='publish' && also?' 其他目标尚未同步。':''));
      if (values?.mode!=='bundle' && /同名|名称|文件名/.test(e.message)) setEditingNames(true);
    } finally {
      setProgress('');
    }
  }

  const title = result?.linkOnly ? '小火箭配置链接' : result ? (error?'部分同步完成':'小火箭配置已发布') :
    autoSync ? '发布小火箭配置' : '小火箭设置';
  return <Dialog isOpen onOpenChange={open=>!open&&!busy&&dismiss()} padding={0} width={580}
    className="r-dialog production-dialog q-sheet" aria-labelledby="sr-title">
    <div className="r-dialog-head">
      <h2 id="sr-title">{title}</h2>
      <IB icon={X} label="关闭" isDisabled={busy} onClick={dismiss}/>
    </div>
    <div className="r-dialog-body q-content nas-body sr-body">
      {busy && <p role="status" className="nas-progress"><LoaderCircle size={18}/>{progress}</p>}
      {error && <p role="alert" className="ai-warning">{error}</p>}
      {result && !busy && <>
        <div className="ai-version-preview nas-results" role="status">
          <p><b>小火箭</b>{result.linkOnly?'已读取链接':'下载内容已核对 · 主备 '+ids.length+' 条'}</p>
          {result.local && <p><b>本机 Clash</b>{result.local}</p>}
          <p className="q-muted">是否已在设备上生效，请在小火箭中核对。</p>
        </div>
        {result.current===false && <p className="ai-warning">NAS 版本与上次发布记录不同，请核实后再使用。</p>}
        <MobileLink result={result}/>
      </>}
      {form && !busy && !result && <>
        {published ? <div className="ai-version-preview sr-status">
          <p><strong>{bundle?'合并订阅':'仅分流'}</strong> · 上次写入 {published.time} · {published.verified?'下载已核对':'下载未确认'}</p>
          <BundleReport published={published}/>
          <p className="q-muted">{form.origin || form.host+' · 局域网'}</p>
          {orderChanged && <p className="nas-missing">当前清单与上次写入的清单不同。</p>}
          <PublishedOrder published={published}/>
          <div>
            <B variant="secondary" onClick={()=>submit('link')}>查看链接</B>
            <B variant="ghost" onClick={()=>setRevoking(!revoking)}>{revoking?'取消':'停用链接'}</B>
          </div>
          {revoking && <div className="ai-warning">
            <p>设备将无法再从此链接更新，已下载的配置仍保留。</p>
            <B variant="secondary" onClick={()=>submit('revoke')}>确认停用</B>
          </div>}
        </div> : <>
          {revoked && <p role="status">旧链接已停用。重新发布后需重新扫码。</p>}
          <div className="sr-choice">
            <strong>导入内容</strong>
            <div role="group" aria-label="导入内容" className="q-segment">
              <button type="button" aria-pressed={!bundle} onClick={()=>bundle&&update({mode:'overlay', origin:''})}>仅分流</button>
              <button type="button" aria-pressed={bundle} onClick={()=>!bundle&&update({mode:'bundle', origin:''})}>合并订阅</button>
            </div>
          </div>
          <p>{bundle?'扫码一次，导入主备涉及的订阅节点、AI 域名和主备顺序。':'使用小火箭已有的订阅，仅导入 AI 分流和顺序，不含节点密码。'}</p>
          <p className="q-muted">首次发布会在 NAS 创建独立下载服务，使用 {downloadPort} 端口。</p>
          <div className="nas-fields">
            <label>NAS 地址<input {...field('host')} placeholder="内网 IPv4"/></label>
            <label>SSH 端口<input {...field('port')} inputMode="numeric"/></label>
            <label>SSH 用户<input {...field('user')}/></label>
          </div>
          <details>
            <summary>使用已有的 HTTPS 反向代理</summary>
            <label>专用下载地址<input {...field('origin')} placeholder="https://你的域名"/></label>
            <p className="q-muted">需已指向 NAS 的 {downloadPort} 端口，请关闭访问日志和缓存。</p>
          </details>
          <p className="q-muted">内网 HTTP 仅限可信局域网。不要将 {downloadPort} 端口开放到公网。</p>
        </>}
        {valid ? <>
          {bundle ? <div className="sr-sources">
            <strong>合并 {sources.length} 个订阅 · 主备 {ids.length} 条</strong>
            <p>{sources.join('、')}</p>
            <p className="q-muted">读取 NAS 主备的订阅缓存。局域网、.cn、淘宝和中国大陆 IP 直连。其余非 AI 流量走首页代理，不继承自定义规则。</p>
            <p className="nas-missing">包含这些订阅中所有支持的节点及密码，拿到链接即可下载。请勿分享。</p>
          </div> : <>
          <div>
            <p><strong>主备顺序 · {ids.length} 条</strong></p>
            <p className="q-muted">先在小火箭添加对应订阅。按名称匹配节点，非 AI 流量沿用 {form.base || '基础配置'}。</p>
          </div>
          <details open={editingNames} onToggle={event=>{
            setEditingNames(event.currentTarget.open);
            revealSection(event);
          }}>
            <summary>核对节点名与基础配置</summary>
            <label>小火箭已有的基础配置<input {...field('base')}/></label>
            <p className="q-muted">同名或改名时，请填写小火箭中唯一的节点名称，留空沿用原名。</p>
            {lines.map((line,i)=><label key={line.id} className="sr-alias">
              <span>{i?'备用 '+i:'主线'} · {line.name}（{line.profile_name}）</span>
              <input className="q-input" value={form.aliases[line.id] || ''} placeholder={line.name}
                onChange={event=>update({aliases:{...form.aliases,[line.id]:event.target.value}})}/>
            </label>)}
          </details>
          <div className="sr-tools">
            <B variant="ghost" onClick={()=>preview?setPreview(''):submit('preview')}>{preview?'收起预览':'预览配置'}</B>
            <B icon={Download} variant="ghost" onClick={()=>submit('export')}>导出 .conf</B>
          </div>
          {preview && <pre className="sr-preview">{preview}</pre>}
          {file && <div className="ai-version-preview">
            <p role="status">已导出到 {file}</p>
            <p className="q-muted">导出的文件不会自动更新。请先将文件导入小火箭。</p>
            <B variant="ghost" onClick={()=>submit('folder')}>打开文件夹</B>
            <DeviceGuide/>
          </div>}
          </>}
          {also && <p className="nas-missing">发布成功后还将同步{targets[also]}，可能短暂重连。</p>}
        </> : <p>请先在主备清单中保留至少两条有效线路。</p>}
      </>}
    </div>
    <div className="r-dialog-foot">
      {!busy && <B variant={result?'primary':'ghost'} onClick={dismiss}>{result?'完成':'关闭'}</B>}
      {!busy && !result && form && valid && !revoking &&
        <B variant="primary" onClick={()=>submit('publish')}>{also?'发布并继续同步':bundle?'发布合并订阅':published?'更新小火箭配置':'发布到 NAS'}</B>}
    </div>
  </Dialog>;
}
