import React, {useEffect, useState} from 'react';
import {Dialog} from '@astryxdesign/core/Dialog';
import {LoaderCircle, X} from 'lucide-react';
import {api} from './api.js';
import {B, IB} from './shared.jsx';
import {MobileLink} from './Shadowrocket.jsx';

const endpoint = '/api/ai-nas';
const localLabels = {
  install:'已写入，等待 Clash 加载', pending:'已写入，等待 Clash 确认',
  apply:'同步成功', publish:'同步成功', unchanged:'已是最新'
};

export function NasFailover({autoSync, info, ids, destination, unified, close, mobileResult}) {
  const both = destination==='both';
  const [settings, setSettings] = useState(null);
  const [form, setForm] = useState({host:'', port:22, user:'', check:'ChatGPT'});
  const [result, setResult] = useState(null);
  const [error, setError] = useState('');
  const [syncIssue, setSyncIssue] = useState('');
  const [progress, setProgress] = useState('正在读取 NAS 设置…');
  const [disabling, setDisabling] = useState(false);
  const [disabled, setDisabled] = useState(false);
  const busy = !!progress;
  const done = !!result?.local || !!result?.localError || disabled;
  const pending = result?.local==='pending' || result?.local==='install';
  const lines = ids.map(id=>info.lines.find(line=>line.id===id)).filter(Boolean);

  useEffect(() => {
    const controller = new AbortController();
    const {signal} = controller;
    api(endpoint, {action:'settings'}, {signal}).then(data=>{
      if (signal.aborted) return;
      const connection = {...form, ...data.target, check:'ChatGPT'};
      setForm(connection);
      setSettings(data);
      if (connection.host && connection.port && connection.user) {
        submit(connection, signal);
      } else setProgress('');
    }).catch(e=>{
      if (!signal.aborted) {
        setError(e.message);
        setProgress('');
      }
    });
    return ()=>controller.abort();
  }, []);

  // Recheck the running group and its rules without applying a second time.
  useEffect(()=>{
    if (!pending) return;
    const controller = new AbortController();
    const {signal} = controller;
    let timer;
    async function check() {
      try {
        const view = await api('/api/ai-failover', {action:'view'}, {signal});
        if (view.active && view.enabled && !view.needsDomainUpdate && view.matches && view.ready && view.ids.join()===ids.join() &&
            view.publishedCount===ids.length && (!view.independent || view.sync?.state==='independent')) {
          if (!signal.aborted) setResult(current=>({...current, local:'publish', localCurrent:view.current, localCount:view.publishedCount}));
          return;
        }
      } catch { /* Clash may still be loading. */ }
      if (!signal.aborted) timer = setTimeout(check, 3000);
    }
    timer = setTimeout(check, 1500);
    return ()=>{controller.abort(); clearTimeout(timer);};
  }, [pending, ids]);

  async function submit(connection, signal) {
    setProgress('正在核对 NAS 订阅和主备顺序…');
    setError('');
    setResult(null);
    const request = {...connection, revision:info.revision, ids, destination, unified,
      reactivate:both, takeover:both};
    setSyncIssue('');
    let applying = false;
    try {
      const preview = await api(endpoint, {...request, action:'preview'}, {signal});
      if (signal?.aborted) return;
      if (!autoSync || preview.issue || (both && info.reason)) {
        setResult(preview);
        if (autoSync) setError(preview.issue || info.reason);
        return;
      }
      applying = true;
      setProgress(both ? '正在同步两端，等待主备线路和分流规则加载…' : '正在同步 NAS，等待加载确认…');
      const next = await api(endpoint, {...request, action:'apply', stamp:preview.revision, confirm:true});
      setResult(next);
    } catch (e) {
      if (!signal?.aborted) {
        setError(e.message);
        if (autoSync) {
          setSyncIssue(applying ? 'NAS 同步未确认' : 'NAS 未同步');
        }
      }
    } finally {
      if (!signal?.aborted) setProgress('');
    }
  }

  async function disable() {
    setProgress('正在恢复 NAS 原分流…');
    setError('');
    try {
      const next = await api(endpoint, {...form, revision:info.revision, ids, destination, unified,
        action:'disable', stamp:result.revision, confirm:true});
      setResult(next);
      setDisabled(true);
    } catch (e) {
      setError(e.message);
      setResult(null);
    } finally {
      setProgress('');
      setDisabling(false);
    }
  }

  function field(key) {
    return {value:form[key], disabled:busy, className:'q-input',
      onChange:event=>setForm({...form,[key]:event.target.value})};
  }
  function rowStatus(label, source) {
    if (result.differentSources?.includes(source)) return '来源不同';
    if (result.missingSources?.includes(source)) return '缺少订阅';
    if (result.members.includes(label)) return '已加载';
    if (result.skipped?.includes(label)) return '已跳过';
    if (result.missing.includes(label)) return '缓存未找到';
    return result.issue ? '待核对' : '已匹配';
  }
  const dismiss = () => close(!!result?.local);
  const failed = error || result?.localError;
  const title = !autoSync ? 'NAS 设置' : busy ? '正在同步' : failed ? '同步未完成' :
    pending ? '等待本机确认' : done ? '同步完成' : '连接 NAS';
  return <Dialog isOpen onOpenChange={open=>!open&&!busy&&dismiss()} padding={0} width={560}
    className="r-dialog production-dialog q-sheet" aria-labelledby="nas-title">
    <div className="r-dialog-head">
      <h2 id="nas-title">{title}</h2>
      <IB icon={X} label="关闭" isDisabled={busy} onClick={dismiss}/>
    </div>
    <div className="r-dialog-body q-content nas-body">
      {mobileResult && <div className="ai-version-preview">
        <p><strong>小火箭{mobileResult.published?.mode==='bundle'?'合并订阅':'配置'}已发布 · 主备 {ids.length} 条</strong></p>
        <p className="q-muted">下载内容已核对，设备加载情况请在小火箭查看。</p>
        <details><summary>查看小火箭配置链接</summary><MobileLink result={mobileResult}/></details>
      </div>}
      {busy && <p role="status" className="nas-progress"><LoaderCircle size={18}/>{progress}</p>}
      {!busy && error && <div role="alert" className="ai-warning">
        <p>{error}</p>
        {autoSync && (syncIssue || result) && <p>{syncIssue || 'NAS 未同步'}{both && '，本机 Clash 未改动'}。</p>}
      </div>}
      {settings && !result && !busy && <>
        <div className="nas-fields">
          <label>NAS 地址<input {...field('host')} placeholder="内网 IPv4"/></label>
          <label>SSH 端口<input {...field('port')} inputMode="numeric"/></label>
          <label>SSH 用户<input {...field('user')} autoComplete="off"/></label>
        </div>
        <p className="q-muted">使用本机已信任的 SSH 密钥连接 proxy 容器。</p>
      </>}
      {!busy && result && <>
        {done && autoSync && <div className="ai-version-preview nas-results" role="status">
          <p><b>NAS</b><strong>{result.unchanged?'已是最新':'同步成功'} · {result.members.length} / {ids.length} 条</strong></p>
          {both && <p><b>本机 Clash</b><strong className={pending || result.localError?'nas-missing':''}>
            {result.localError?'同步失败':localLabels[result.local]}
            {result.localCount != null && ' · '+result.localCount+' / '+ids.length+' 条'}</strong></p>}
          {!both && <p><b>本机 Clash</b>未选择，保持不变</p>}
        </div>}
        {pending && both && <p role="status" className="q-muted">正在核对本机线路和分流规则，无需重复同步。</p>}
        {result.localError && <p role="alert" className="ai-warning">{!both && '云鉴未能保存顺序。'}{result.localError}</p>}
        {disabled ? <p role="status">已停用，NAS 已恢复原分流。</p> : <>
          <div>
            <strong>{result.live?'NAS 已接管 AI 流量':result.enabled?'NAS 配置待核对':'NAS 未接管 AI 流量'}</strong>
            <p>{result.active} · {result.live ? result.current==='REJECT'?'无匹配线路':result.current:result.enabled?'请核对当前规则':'沿用原分流'}</p>
          </div>
          {done && both && result.localCurrent && !pending && !failed &&
            <p>本机已接管 AI 流量 · {result.localCurrent}</p>}
          {!autoSync && result.issue && <p className="ai-warning">{result.issue}</p>}
          {!!(result.skipped || result.missing).length && <p>NAS 自动跳过缺失节点，恢复后按原顺序加入。</p>}
          {result.matches && result.members.length===1 && <p className="ai-warning">仅 1 条线路匹配，暂时没有备用。</p>}
          {!disabling && <details open={!!result.issue || !!result.skipped?.length}>
            <summary>NAS 线路明细 · {lines.length} 条</summary>
            {lines.map((line,i)=>{
              const source = '（'+line.profile_name+'）';
              const label = line.name+source;
              const status = rowStatus(label, source);
              return <div className="nas-row" key={line.id}>
                <span>{i?'备用 '+i:'主线'}</span><b>{label}</b>
                <span className={['已加载','已匹配'].includes(status)?'':'nas-missing'}>{status}</span>
              </div>;
            })}
          </details>}
          {!autoSync && !disabling && <details><summary>自动检测与 AI 分流范围</summary>
            <p>每分钟检测一次。NAS 使用 ChatGPT{both?'，本机使用 Google':''}。主线不可用时按顺序选择备用线路。</p>
            <p className="q-muted">计划同步 {settings.domains.length} 条规则，可在「分流域名」中查看。</p>
          </details>}
          {disabling && <p className="ai-warning" role="alert">将恢复 NAS 原分流，现有连接可能短暂中断。</p>}
        </>}
      </>}
    </div>
    {!busy && <div className="r-dialog-foot">
      {disabling ? <>
        <B variant="ghost" onClick={()=>setDisabling(false)}>取消</B>
        <B onClick={disable}>确认停用 NAS 主备</B>
      </> : !result && settings ?
        <B isDisabled={!form.host||!form.port||!form.user} onClick={()=>submit(form)}>
          {autoSync?'连接并同步':'连接并预览'}
        </B> : <>
          {!autoSync && result && !disabled && <>
            <B variant="ghost" onClick={()=>{setResult(null);setError('');}}>编辑连接</B>
            {!both && result.enabled && <B variant="ghost" onClick={()=>setDisabling(true)}>停用 NAS 主备</B>}
          </>}
          <B onClick={dismiss}>{done?'完成':'关闭窗口'}</B>
        </>}
    </div>}
  </Dialog>;
}
