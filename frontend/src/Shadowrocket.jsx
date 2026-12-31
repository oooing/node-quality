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

function DeviceGuide({online = false, bundle = false}) {
  return <section className="sr-guide" aria-label="小火箭使用步骤">
    <p><strong>使用配置</strong><span>配置 → Yunjian.conf → 使用配置</span></p>
    <p><strong>全局路由</strong><span>首页 → 全局路由 → 配置</span></p>
    {online && <p><strong>后续更新</strong><span>配置 → Yunjian.conf → 更新，无需重扫</span></p>}
    <details onToggle={revealSection}>
      <summary>{online ? '检查分流与后台更新' : '如何检查分流'}</summary>
      <p>点 Yunjian.conf 右侧 ⓘ → 测试规则，输入 chatgpt.com，策略应为「云鉴主备」。</p>
      {bundle && <p>需在「设置 → 更新 → 订阅」开启打开时更新；仅刷新订阅不更新顺位与规则。</p>}
      {online && <p>如需后台自动更新，请在「设置 → 更新」分别开启「配置」和「订阅」自动后台更新。</p>}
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

function UsageHelp({lan, bundle}) {
  return <details className="sr-fold" onToggle={revealSection}>
    <summary>使用步骤与扫码排查</summary>
    <div className="sr-fold-body">
      <div className="sr-guide">
        <p><strong>使用配置</strong><span>配置 → Yunjian.conf → 使用配置</span></p>
        <p><strong>全局路由</strong><span>首页 → 全局路由 → 配置</span></p>
        <p><strong>后续更新</strong><span>配置 → Yunjian.conf → 更新，无需重扫</span></p>
      </div>
      <div className="sr-fold-sep"/>
      {lan && bundle && <p className="q-muted">从首页扫码时，订阅名可能显示为 NAS 地址；先到「配置」找 Yunjian.conf，已有就不用重扫。</p>}
      <p className="q-muted">找不到文件时，选「小火箭扫码」在「配置」页左上角重扫；也可复制链接在「配置 → ＋」粘贴下载。</p>
      {lan && <p className="q-muted">如下载失败，请确认手机能访问家里的 NAS，并在系统「隐私与安全性 → 本地网络」允许 Shadowrocket 访问。</p>}
      {bundle && <p className="q-muted">如需刷新订阅节点，请在「设置 → 更新 → 订阅」开启打开时更新；仅刷新订阅不更新顺位与规则。</p>}
    </div>
  </details>;
}

function PublishedOrder({published}) {
  if (!published?.names?.length) return null;
  return <details className="sr-fold sr-order" onToggle={revealSection}>
    <summary>核对主备顺序 ({published.names.length})</summary>
    <div className="sr-fold-body">
      <p className="q-muted">在小火箭点 Yunjian.conf 右侧的 ⓘ → 代理分组 → 云鉴主备右侧的 ⓘ，按顺序核对。</p>
      <ol>
        {published.names.map((name,index)=><li key={name}>
          <span>{index?'备用 '+index:'主线'}</span><b>{name}</b>
        </li>)}
      </ol>
    </div>
  </details>;
}

function ConfigCode({url, quick=false, size, children}) {
  const [camera, setCamera] = useState(false);
  // Shadowrocket's Home scanner silently ignores the config/add scheme.
  // The file URL works in both Home and Config. Keep the scheme for Apple's Camera.
  const payload = camera ? 'shadowrocket://config/add/'+url : url;
  return <>
    <QRCodeSVG value={payload} title={camera?'系统相机打开小火箭':'小火箭配置下载地址'}
      size={size || (quick?212:176)} level="M" marginSize={4}/>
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
  return <div className="sr-qr-panel">
    <ConfigCode url={result.url} size={156}>
      <p className="sr-qr-note">
        <LockKeyhole size={12} aria-hidden="true"/>
        <span>{bundle?'含节点密码，请勿分享':'请勿分享链接'}</span>
      </p>
    </ConfigCode>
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
  const [linkInfo, setLinkInfo] = useState(null);
  const [linkLoading, setLinkLoading] = useState(false);
  const [linkError, setLinkError] = useState('');
  const [syncNotice, setSyncNotice] = useState(null);
  const [hasSaved, setHasSaved] = useState(false);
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
  const dismiss = ()=>close(hasSaved);

  async function fetchLink(signal) {
    setLinkLoading(true);
    setLinkError('');
    try {
      const data = await api(endpoint, {action:'link'}, signal ? {signal} : undefined);
      if (signal?.aborted) return;
      setLinkInfo({url: data.url, current: data.current});
    } catch (e) {
      if (!signal?.aborted) setLinkError(e.message || '无法读取配置链接');
    } finally {
      if (!signal?.aborted) setLinkLoading(false);
    }
  }

  useEffect(()=>{
    const controller = new AbortController();
    const {signal} = controller;
    api(endpoint, {action:'settings'}, {signal}).then(data=>{
      if (signal.aborted) return;
      const initial = {host:'', user:'', port:22, ...data.target, base:data.base,
        origin:data.origin, aliases:data.aliases, mode:data.published?.mode || 'overlay'};
      setSettings(data);
      setForm(initial);
      if (autoSync && data.published) {
        submit('publish', initial, true);
      } else {
        setProgress('');
        if (data.published) fetchLink(signal);
      }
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
      publish:'正在发布并核对下载内容…', revoke:'正在停用链接…'};
    setProgress(labels[action]);
    setError('');
    setRevoked(false);
    if (action==='publish') setSyncNotice(null);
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
      if (action==='revoke') {
        setSettings(current=>({...current, published:null}));
        setLinkInfo(null);
        setLinkError('');
        setSyncNotice(null);
        setRevoked(true);
        setRevoking(false);
        return;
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
      let localStatus = '';
      if (also==='local') {
        setProgress('小火箭配置已发布，正在同步本机 Clash…');
        try {
          const local = await api('/api/ai-failover', {action:'publish', revision:info.revision,
            ids, unified:!!unified, reactivate:true, confirm:true});
          localStatus = local.pending ? '已写入，等待 Clash 确认' : '同步成功';
          setHasSaved(true);
        } catch (e) {
          localStatus = '未确认同步';
          setError(e.message);
        }
      } else {
        setHasSaved(true);
      }
      if (next.published) {
        setSettings(current=>({...current, published:next.published}));
      }
      if (next.url) {
        setLinkInfo({url:next.url, current:next.current});
        setLinkError('');
      }
      setSyncNotice({text:`已发布并核对 · 主备 ${ids.length} 条`, local:localStatus});
    } catch (e) {
      setError(e.message+(action==='publish' && also?' 其他目标尚未同步。':''));
      if (values?.mode!=='bundle' && /同名|名称|文件名/.test(e.message)) setEditingNames(true);
    } finally {
      setProgress('');
    }
  }

  const missingNames = published?.mode==='bundle' && published.absent?.length
    ? published.absent.map(index=>index?'备用 '+index:'主线') : [];
  const hostText = form ? (form.origin || form.host) : '';
  const isLan = linkInfo?.url ? linkInfo.url.startsWith('http:') : !form?.origin;
  const title = autoSync ? '发布小火箭配置' : published ? '小火箭配置' : '小火箭设置';
  const summaryLabel = published?.mode==='bundle'
    ? `合并订阅 · ${published.count} 节点 · ${published.time}`
    : `仅分流 · ${published?.ids?.length || ids.length} 条主备 · ${published?.time || ''}`;
  const badgeText = linkInfo?.current === false ? '待同步' : orderChanged ? '待更新' : published?.verified ? '已核对' : '待核对';
  const badgeWarn = linkInfo?.current === false || orderChanged || !published?.verified;

  return <Dialog isOpen onOpenChange={open=>!open&&!busy&&dismiss()} padding={0} width={560}
    className="r-dialog production-dialog q-sheet" aria-labelledby="sr-title">
    <div className="r-dialog-head">
      <h2 id="sr-title">{title}</h2>
      <IB icon={X} label="关闭" isDisabled={busy} onClick={dismiss}/>
    </div>
    <div className="r-dialog-body q-content nas-body sr-body">
      {busy && <p role="status" className="nas-progress"><LoaderCircle size={18}/>{progress}</p>}
      {error && <p role="alert" className="ai-warning">{error}</p>}

      {form && !busy && published && <>
        {syncNotice && (
          <div className="sr-sync-ok" role="status">
            <Check size={14} aria-hidden="true"/>
            <span>{syncNotice.text}{syncNotice.local ? ` · 本机 Clash：${syncNotice.local}` : ''}</span>
          </div>
        )}
        {linkInfo?.current === false && (
          <p className="ai-warning">NAS 上的配置与本机发布记录不同，建议重新发布。</p>
        )}

        <div className="sr-summary-bar">
          <div className="sr-summary-text">
            <strong>{summaryLabel}</strong>
            {(missingNames.length > 0 || (published.mode==='bundle' && published.skipped > 0)) && (
              <small className="nas-missing">
                {[
                  missingNames.length > 0 ? `${missingNames.join('、')} 暂缺` : '',
                  published.skipped > 0 ? `${published.skipped} 个节点已跳过` : ''
                ].filter(Boolean).join(' · ')}
              </small>
            )}
          </div>
          <span className={badgeWarn ? 'sr-badge-warn' : 'sr-badge-ok'}>{badgeText}</span>
        </div>

        <div className="sr-qr-panel">
          {linkLoading ? (
            <>
              <div className="sr-qr-skeleton" aria-label="正在读取二维码"><LoaderCircle size={20}/></div>
              <section className="sr-scan">
                <p className="sr-scan-tip" role="status">正在读取 NAS 配置链接…</p>
              </section>
            </>
          ) : linkError ? (
            <div className="sr-qr-error">
              <p role="alert">{linkError}</p>
              <B variant="secondary" icon={RefreshCw} onClick={()=>fetchLink()}>重试</B>
            </div>
          ) : linkInfo?.url ? (
            <ConfigCode url={linkInfo.url} size={168}>
              <p className="sr-qr-note">
                <LockKeyhole size={12} aria-hidden="true"/>
                <span>{[hostText, bundle ? '含节点密码，请勿分享' : '请勿分享链接'].filter(Boolean).join(' · ')}</span>
              </p>
            </ConfigCode>
          ) : null}
        </div>

        {!valid && <p className="nas-missing">请先在主备清单中保留至少两条有效线路后再重新发布。</p>}
        {also && valid && <p className="nas-missing">发布成功后还将同步{targets[also]}，可能短暂重连。</p>}

        <div className="sr-folds">
          <PublishedOrder published={published}/>
          <UsageHelp lan={isLan} bundle={bundle}/>
          {!bundle && valid && (
            <details className="sr-fold" open={editingNames} onToggle={event=>{
              setEditingNames(event.currentTarget.open);
              revealSection(event);
            }}>
              <summary>核对节点名与基础配置</summary>
              <div className="sr-fold-body">
                <label>小火箭已有的基础配置<input {...field('base')}/></label>
                <p className="q-muted">同名或改名时，请填写小火箭中唯一的节点名称，留空沿用原名。</p>
                {lines.map((line,i)=><label key={line.id} className="sr-alias">
                  <span>{i?'备用 '+i:'主线'} · {line.name}（{line.profile_name}）</span>
                  <input className="q-input" value={form.aliases[line.id] || ''} placeholder={line.name}
                    onChange={event=>update({aliases:{...form.aliases,[line.id]:event.target.value}})}/>
                </label>)}
                <div className="sr-tools">
                  <B variant="ghost" onClick={()=>preview?setPreview(''):submit('preview')}>{preview?'收起预览':'预览配置'}</B>
                  <B icon={Download} variant="ghost" onClick={()=>submit('export')}>导出 .conf</B>
                </div>
                {preview && <pre className="sr-preview">{preview}</pre>}
                {file && <div className="ai-version-preview">
                  <p role="status">已导出到 {file}</p>
                  <B variant="ghost" onClick={()=>submit('folder')}>打开文件夹</B>
                </div>}
              </div>
            </details>
          )}
        </div>

        {revoking && (
          <div className="sr-revoke-confirm">
            <span>停用后设备无法再从此链接更新，已下载配置仍保留。</span>
            <div className="sr-revoke-actions">
              <B variant="ghost" onClick={()=>setRevoking(false)}>取消</B>
              <B variant="secondary" onClick={()=>submit('revoke')}>确认停用</B>
            </div>
          </div>
        )}
      </>}

      {form && !busy && !published && <>
        {revoked && <p role="status" className="sr-sync-ok">旧链接已停用，重新发布后需重新扫码。</p>}
        <div className="sr-choice">
          <strong>导入模式</strong>
          <div role="group" aria-label="导入内容" className="q-segment">
            <button type="button" aria-pressed={!bundle} onClick={()=>bundle&&update({mode:'overlay', origin:''})}>仅分流</button>
            <button type="button" aria-pressed={bundle} onClick={()=>!bundle&&update({mode:'bundle', origin:''})}>合并订阅</button>
          </div>
        </div>
        <p className="q-muted">{bundle?`一码导入节点、AI 域名与主备顺位（NAS ${downloadPort} 端口）`:`仅导入 AI 分流与顺位，不含节点密码（NAS ${downloadPort} 端口）`}</p>
        <div className="nas-fields">
          <label>NAS 地址<input {...field('host')} placeholder="内网 IPv4"/></label>
          <label>SSH 端口<input {...field('port')} inputMode="numeric"/></label>
          <label>SSH 用户<input {...field('user')}/></label>
        </div>
        <details className="sr-fold">
          <summary>HTTPS 反向代理与安全说明</summary>
          <div className="sr-fold-body">
            <label>专用下载地址<input {...field('origin')} placeholder="https://你的域名"/></label>
            <p className="q-muted">转发至 NAS {downloadPort} 端口，关闭缓存与访问日志。内网 HTTP 仅限可信局域网，勿暴露公网。</p>
          </div>
        </details>
        {valid ? (
          bundle ? (
            <div className="sr-sources">
              <strong>合并 {sources.length} 个订阅 · 主备 {ids.length} 条</strong>
              <p>{sources.join('、')}</p>
              <p className="sr-qr-note"><LockKeyhole size={12} aria-hidden="true"/>含节点密码，请勿分享链接。</p>
            </div>
          ) : (
            <div className="sr-folds">
              <details className="sr-fold" open={editingNames} onToggle={event=>{
                setEditingNames(event.currentTarget.open);
                revealSection(event);
              }}>
                <summary>核对节点名与基础配置 ({ids.length} 条)</summary>
                <div className="sr-fold-body">
                  <label>小火箭已有的基础配置<input {...field('base')}/></label>
                  <p className="q-muted">同名或改名时，请填写小火箭中唯一的节点名称，留空沿用原名。</p>
                  {lines.map((line,i)=><label key={line.id} className="sr-alias">
                    <span>{i?'备用 '+i:'主线'} · {line.name}（{line.profile_name}）</span>
                    <input className="q-input" value={form.aliases[line.id] || ''} placeholder={line.name}
                      onChange={event=>update({aliases:{...form.aliases,[line.id]:event.target.value}})}/>
                  </label>)}
                </div>
              </details>
              <div className="sr-tools">
                <B variant="ghost" onClick={()=>preview?setPreview(''):submit('preview')}>{preview?'收起预览':'预览配置'}</B>
                <B icon={Download} variant="ghost" onClick={()=>submit('export')}>导出 .conf</B>
              </div>
              {preview && <pre className="sr-preview">{preview}</pre>}
              {file && <div className="ai-version-preview">
                <p role="status">已导出到 {file}</p>
                <B variant="ghost" onClick={()=>submit('folder')}>打开文件夹</B>
              </div>}
            </div>
          )
        ) : <p className="q-muted">请先在主备清单中保留至少两条有效线路。</p>}
        {also && valid && <p className="nas-missing">发布成功后还将同步{targets[also]}，可能短暂重连。</p>}
      </>}
    </div>
    <div className="r-dialog-foot">
      {!busy && published && !revoking && (
        <B variant="ghost" className="sr-foot-danger" onClick={()=>setRevoking(true)}>停用链接</B>
      )}
      {!busy && <B variant="ghost" onClick={dismiss}>{syncNotice?'完成':'关闭'}</B>}
      {!busy && form && valid && !revoking && (
        <B variant="primary" onClick={()=>submit('publish')}>
          {also?'发布并继续同步':published?'重新发布':bundle?'发布合并订阅':'发布到 NAS'}
        </B>
      )}
    </div>
  </Dialog>;
}
