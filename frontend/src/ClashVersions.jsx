import React, {useEffect, useState} from 'react';
import {Dialog} from '@astryxdesign/core/Dialog';
import {Pencil, Plus, X} from 'lucide-react';
import {api} from './api.js';
import {B, IB} from './shared.jsx';

const endpoint = '/api/ai-failover';
const timestamp = row => row.time.slice(0,19).replace('T',' ');
const description = row => [row.source, row.mode, row.independent && 'Clash 自动更新', row.count ? row.count+' 条' : row.ai].filter(Boolean).join(' · ');

export function ClashVersions({revision, original, close, notify}) {
  const [data, setData] = useState(null);
  const [editing, setEditing] = useState(null);
  const [name, setName] = useState('');
  const [restore, setRestore] = useState(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    api(endpoint, {action:'history', revision}, {signal:controller.signal}).then(list => {
      setData(list);
      if (original) {
        const prior = list.versions.find(row=>row.sameProfile && row.mode==='原始配置' && row.beforeWrite)
          || list.versions.find(row=>row.sameProfile && row.mode==='原始配置');
        if (prior) setRestore(prior);
        else setError('没有当前订阅写入前的版本，请核对订阅或使用「解除固定」。');
      }
    }).catch(e=>{if (!controller.signal.aborted) setError(e.message);});
    return () => controller.abort();
  }, [revision, original]);

  async function change(action, row) {
    setBusy(true);
    setError('');
    try {
      const next = await api(endpoint, {action, revision, stamp:data.stamp,
        version:row?.id, name:name.trim(), confirm:action==='restore'});
      if (action==='restore') {
        close(true);
        notify('已恢复，Clash 已确认');
        return;
      }
      setData(next);
      setEditing(null);
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }

  const locked = busy || Boolean(editing);
  const preferred = data?.versions.find(row=>row.id===data.default);
  return <Dialog isOpen onOpenChange={open=>!open&&!busy&&close()} padding={0} width={restore?480:700}
    className="r-dialog production-dialog q-sheet" aria-labelledby="versions-title">
    <div className="r-dialog-head">
      <h2 id="versions-title">{restore ? '恢复配置' : '配置版本'}</h2>
      <IB icon={X} label="关闭" isDisabled={busy} onClick={()=>close()}/>
    </div>
    <div className="r-dialog-body q-content ai-versions">
      {error && <div className="ai-warning" role="alert">{error}</div>}
      {!data && !error && <p>正在读取版本…</p>}
      {restore ? <>
        <div className="ai-version-preview">
          <b>{restore.name}</b> · {timestamp(restore)}
          <p>{description(restore)}</p>
        </div>
        <p>会先保存当前版本，再打开 Clash 重新加载。线路和出口 IP 可能改变。</p>
        <p className="q-muted">保留订阅更新、分流规则、其他设置和云鉴清单。</p>
      </> : data && <>
        <div className="q-flex">
          <span className="q-muted">只保存主备配置和选线。首次写入前的版本设为默认。</span>
          <B icon={Plus} variant="secondary" isDisabled={locked} onClick={()=>change('snapshot')}>保存当前</B>
        </div>
        {!data.versions.length && <p className="ai-placeholder">暂无版本。写入 Clash 前会自动保存。</p>}
        {data.versions.map((row, index) => <div key={row.id} className="ai-version">
          {editing===row.id ? <form onSubmit={event=>{event.preventDefault(); if (!busy && name.trim()) change('rename',row);}}>
            <input autoFocus className="q-input" aria-label="版本名称" maxLength={40}
              value={name} onChange={event=>setName(event.target.value)}/>
            <B type="button" variant="ghost" isDisabled={busy} onClick={()=>setEditing(null)}>取消</B>
            <B type="submit" isDisabled={busy || !name.trim()}>保存名称</B>
          </form> : <>
            <div>
              <div className="ai-version-title">
                <b>{row.name}</b>
                {data.default===row.id && <span className="ai-on">默认</span>}
                {!index && <small>最近</small>}
                <IB icon={Pencil} label={'改名 '+row.name} isDisabled={locked}
                  onClick={()=>{setName(row.name); setEditing(row.id);}}/>
              </div>
              <small>{timestamp(row)} · {description(row)}</small>
              {!row.sameProfile && <small>请先在 Clash 切回此订阅</small>}
            </div>
            {data.default!==row.id && <B variant="ghost" isDisabled={locked}
              onClick={()=>change('set-default',row)}>设为默认</B>}
            <B variant="secondary" isDisabled={locked || !row.sameProfile}
              onClick={()=>{setError(''); setRestore(row);}}>恢复</B>
          </>}
        </div>)}
      </>}
    </div>
    <div className="r-dialog-foot">
      {restore ? <>
        <B variant="ghost" isDisabled={busy} onClick={()=>{setError(''); setRestore(null);}}>返回列表</B>
        <B isLoading={busy} isDisabled={busy || !!error} onClick={()=>change('restore',restore)}>确认恢复</B>
      </> : <>
        {preferred && <B variant="secondary" isDisabled={locked || !preferred.sameProfile}
          onClick={()=>{setError(''); setRestore(preferred);}}>恢复默认</B>}
        <B isDisabled={busy} onClick={()=>close()}>完成</B>
      </>}
    </div>
  </Dialog>;
}
