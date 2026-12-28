import React, {useEffect, useState} from 'react';
import {Dialog} from '@astryxdesign/core/Dialog';
import {LoaderCircle, RefreshCw, Search, X} from 'lucide-react';
import {Segments} from './Quality.jsx';
import {IB} from './shared.jsx';
import {api} from './api.js';

const devices = [['local', '本机 Clash'], ['nas', 'NAS'], ['ios', '小火箭']];

function groupByCompany(rows, companies, query) {
  const search = query.trim().toLowerCase().replace(/^https?:\/\//, '').split(/[/?#:]/, 1)[0].replace(/\.$/, '');
  const groups = new Map();
  for (const row of rows) {
    const company = companies[row.domain] || '未识别';
    const matchesChild = row.suffix && search.endsWith('.'+row.domain);
    if (!matchesChild && !row.domain.includes(search) && !company.toLowerCase().includes(search)) continue;
    if (!groups.has(company)) groups.set(company, []);
    groups.get(company).push(row);
  }
  return Array.from(groups);
}

export function AiDomains({initialDevice, close}) {
  const [device, setDevice] = useState(initialDevice);
  const [refresh, setRefresh] = useState(0);
  const [query, setQuery] = useState('');
  return <Dialog isOpen onOpenChange={open=>!open && close()} padding={0} width={740}
    className="r-dialog production-dialog q-sheet" aria-labelledby="ai-domains-title">
    <div className="r-dialog-head">
      <h2 id="ai-domains-title">AI 分流域名</h2>
      <IB icon={X} label="关闭" onClick={close}/>
    </div>
    <div className="ai-domain-tools">
      <Segments label="查看设备" options={devices} value={device} onChange={setDevice}/>
      <label className="q-search"><Search size={15}/>
        <input type="search" aria-label="搜索公司或域名" placeholder="搜索公司或域名" value={query}
          onChange={e=>setQuery(e.target.value)}/>
      </label>
      <IB icon={RefreshCw} label="刷新域名" onClick={()=>setRefresh(value=>value+1)}/>
    </div>
    <DomainTable key={device+refresh} device={device} query={query}/>
  </Dialog>;
}

function DomainTable({device, query}) {
  const [report, setReport] = useState(null);
  const [error, setError] = useState('');
  useEffect(()=>{
    const controller = new AbortController();
    const endpoint = device==='ios' ? '/api/ai-shadowrocket' : device==='nas' ? '/api/ai-nas' : '/api/ai-failover';
    api(endpoint, {action:'domains'}, {signal:controller.signal})
      .then(setReport)
      .catch(e=>{if (!controller.signal.aborted) setError(e.message);});
    return ()=>controller.abort();
  }, [device]);

  const pending = report?.pending?.map(domain=>({domain, suffix:true, pending:true})) || [];
  const rows = report?.domains?.map(domain=>({domain, suffix:true})) || report?.loaded;
  const groups = report ? groupByCompany([...pending, ...rows], report.companies, query) : [];
  return <div className="r-dialog-body q-content ai-domains">
    {error ? <p role="alert" className="q-bad">{error}</p> :
      !report ? <p role="status" className="nas-progress"><LoaderCircle size={16}/>正在读取分流规则…</p> : <>
        {device==='ios' ? <p className="q-muted">计划发布 {rows.length} 条规则。发布后，请在小火箭更新 Yunjian.conf。</p> : <div>
          <p>已加载 {report.loaded.length} 条{pending.length>0 && <span className="nas-missing"> · 待应用 {pending.length} 条</span>}</p>
          {pending.length>0 && <p className="q-muted">在 AI 主备页选中对应设备，点「保存并应用」即可更新。</p>}
          {!report.ruleMode && <p className="nas-missing">设备未使用规则模式，当前流量不会按此表分流。</p>}
          {report.other>0 && <p className="q-muted">另有 {report.other} 条其他类型的 AI 规则未列出。</p>}
        </div>}
        <table aria-label="AI 域名规则">
          <thead><tr>
            <th scope="col">所属公司</th>
            <th scope="col">域名</th>
            <th scope="col">匹配范围</th>
            <th scope="col">状态</th>
          </tr></thead>
          {groups.map(([company, rows])=>
            <tbody key={company}>
              {rows.map((row, index)=>
                <tr key={row.domain+row.suffix}>
                  {index===0 && <th scope="rowgroup" rowSpan={rows.length}><span>{company}</span></th>}
                  <td className="ai-domain-name">{row.domain}</td>
                  <td>{row.suffix ? '含子域名' : '仅此域名'}</td>
                  <td className={row.pending?'nas-missing':'ai-loaded'}>{device==='ios'?'配置规则':row.pending?'待应用':'已加载'}</td>
                </tr>)}
            </tbody>)}
        </table>
        {!groups.length && <p className="q-muted" role="status">没有匹配的域名规则</p>}
      </>}
  </div>;
}
