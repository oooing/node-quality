import React, {useState} from 'react';
import {api} from './api.js';
import {RefreshCw} from 'lucide-react';
import {Button} from '@astryxdesign/core/Button';
const labelOf=children=>React.Children.toArray(children).map(c=>typeof c==='string'||typeof c==='number'?String(c):React.isValidElement(c)?labelOf(c.props.children):'').join('');
export function B({children,icon:Icon,size='sm',...props}){return <Button label={props.label||labelOf(children)} size={size} icon={Icon?<Icon size={15} strokeWidth={1.7}/>:undefined} {...props}><span className="r-btn-content">{children}</span></Button>}
export function IB({label,icon:Icon,...props}){return <Button label={label} isIconOnly size="sm" variant="ghost" icon={<Icon size={16} strokeWidth={1.7}/>} {...props}/>}
export const fmt=value=>value?new Date(typeof value==='number'?value*1000:value).toLocaleString('zh-CN',{month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hour12:false}):'尚未检测';
// Keep provider records and the stored recommendation limit in their original units.
export function purityFromRisk(risk) {
  if (!Number.isFinite(risk) || risk < 0 || risk > 100) return null;
  return Number((100 - risk).toFixed(3));
}

// Thresholds are reversible, including existing fractional limits.
export const invertLimit = value => Number((100 - value).toFixed(12));

export const purityTiers = [
  {min:85, label:'极度纯净'},
  {min:75, label:'纯净'},
  {min:60, label:'中性', caution:true},
  {min:50, label:'轻度风险', caution:true},
  {min:30, label:'中度风险', caution:true},
  {min:0, label:'极度风险', caution:true},
];
export function grade(purity) {
  return Number.isFinite(purity) ? purityTiers.find(tier => purity >= tier.min) : null;
}

export const purityHint = '纯净度越高越好，按最近一次有效的 IPPure 风险分换算';
export function pingHint(risk) {
  return `Ping0 参考分 ${purityFromRisk(risk)}，越高越好。网页原始风险值 ${risk}%，不参与排名。`;
}
export function PingAction({node,job,pending,onPing}) {
 const latest=node.latest;
 if (!latest?.ip || node.missing || node.unsupported || node.rating_state==='ip_changed') return null;
 const previous=latest.ping0_latest;
 const score=previous?.status==='ok' && previous.ip===latest.ip ? purityFromRisk(previous.score) : null;
 const busy=pending || job?.status==='checking';
 const waiting=job?.status==='waiting';
 const retry=['error','expired'].includes(job?.status);
 const action=busy?'查询中':waiting?'去验证':retry?'重试':score===null?'获取':'刷新';
 const label=`Ping0 ${action}，${latest.ip}${score===null?'':`，参考分 ${score}`}`;
 const tip=score===null?label:pingHint(previous.score)+' 点击'+action;
 return <button type="button" className="r-ping-inline production-score ping-action" disabled={busy}
   aria-label={label} title={retry && job.error ? job.error : tip} onClick={()=>onPing(node,job)}>
   Ping0 {score!==null && <>参考分 <b>{score}</b></>}
   {action==='刷新'?<RefreshCw size={13} aria-hidden="true"/>:<span>{action}</span>}
 </button>;
}
export function PingFeedback({job,onSaved}) {
 const [editing,setEditing]=useState(false);
 const [value,setValue]=useState('');
 const [busy,setBusy]=useState(false);
 const [error,setError]=useState('');
 if (!job) return null;
 if (['error','expired'].includes(job.status)) return <p className="ping-feedback" role="status">{job.error || 'Ping0 查询失败，请重试。'}</p>;
 if (job.status!=='waiting') return null;
 async function save(event) {
   event.preventDefault();
   if (!value.trim() || busy) return;
   setBusy(true); setError('');
   try {
     await api('/api/ping0/manual',{job_id:job.job_id,ip:job.ip,page_url:`https://ping0.cc/ip/${job.ip}`,score:Number(value)});
     await onSaved();
   } catch (e) { setError(e.message); }
   finally { setBusy(false); }
 }
 return <div className="ping-feedback">
   <p role="status">{job.helper_connected?'网页助手已连接，等待网页显示分数。':'等待网页回填，尚未收到助手回应。'}</p>
   {!job.helper_connected && <details><summary>连接网页助手</summary>
     <p>在打开 Ping0 的浏览器里，进入扩展管理，开启开发者模式，加载下面的文件夹。然后刷新检测网页。</p>
     <button type="button" onClick={()=>api('/api/extension-folder',{}).catch(e=>setError(e.message))}>打开助手文件夹</button>
   </details>}
   {editing ? <form onSubmit={save}>
     <label>网页风险值 <input autoFocus aria-label="Ping0 网页风险值" required type="number" inputMode="decimal" min="0" max="100" step="any" value={value} onChange={e=>setValue(e.target.value)}/> %</label>
     <button type="submit" disabled={busy}>保存</button><button type="button" disabled={busy} onClick={()=>setEditing(false)}>取消</button>
     <small>核对 IP 为 {job.ip}，直接填网页上的百分数，云鉴自动换算。</small>
   </form> : <button type="button" onClick={()=>setEditing(true)}>录入网页分数</button>}
   {error && <p role="alert">{error}</p>}
 </div>;
}
export function ClaudeScore({result, compact=false}) {
 if (!result) return compact ? null : <p className="r-note">Claude 信用 · 尚未检测</p>;
 const value = result.status==='ok' ? result.score + '/100' : '未取得';
 if (compact) return <span className="claude-score" title={result.error || ('Claude 出口 '+result.ip+' · 越高越好')}>Claude 信用 <b>{value}</b></span>;
 return <p className="r-note">Claude 信用 <b>{value}</b>{' · '}{result.label || result.error}{result.ip && ' · 出口 '+result.ip}</p>;
}

export function Score({node,onExplain,children}) {
 const purity=purityFromRisk(node.latest?.score);
 const tier=grade(purity);
 return <div className="r-score-row">
   <button className="production-score" onClick={onExplain} title={purityHint}
     aria-label={`纯净度 ${purity ?? '未评分'}，查看评分说明`}>
     <span className="r-provider">纯净度</span><strong>{purity ?? '—'}</strong><span className="r-outof">/100</span>
   </button>
   {children}
   {tier && <span className={`r-risk-label ${tier.caution?'is-caution':''}`}>{tier.label}</span>}
 </div>;
}
