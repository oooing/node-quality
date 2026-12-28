import React, {useEffect, useState} from 'react';
import {Dialog} from '@astryxdesign/core/Dialog';
import {LoaderCircle, RefreshCw, Search, X} from 'lucide-react';
import {Segments} from './Quality.jsx';
import {IB} from './shared.jsx';
import {api} from './api.js';

const devices = [['local', '本机'], ['nas', 'NAS'], ['ios', '小火箭']];

function groupByCompany(rows, companies = {}, query = '') {
  const search = query.trim().toLowerCase().replace(/^https?:\/\//, '').split(/[/?#:]/, 1)[0].replace(/\.$/, '');
  const groups = new Map();
  for (const row of rows) {
    const company = companies[row.domain] || '未识别';
    const matchesChild = row.suffix && search && search.endsWith('.' + row.domain);
    if (search && !matchesChild && !row.domain.includes(search) && !company.toLowerCase().includes(search)) continue;
    if (!groups.has(company)) groups.set(company, []);
    groups.get(company).push(row);
  }
  return Array.from(groups);
}

export function AiDomains({initialDevice, close}) {
  const [device, setDevice] = useState(initialDevice);
  const [refresh, setRefresh] = useState(0);
  const [query, setQuery] = useState('');

  return <Dialog isOpen onOpenChange={open => !open && close()} padding={0} width={720}
    className="r-dialog production-dialog q-sheet" aria-labelledby="ai-domains-title">
    <div className="r-dialog-head">
      <h2 id="ai-domains-title">AI 分流域名</h2>
      <IB icon={X} label="关闭" onClick={close}/>
    </div>
    <div className="ai-domain-tools">
      <Segments label="查看设备" options={devices} value={device} onChange={setDevice}/>
      <div style={{display: 'flex', alignItems: 'center', gap: 6}}>
        <label className="q-search">
          <Search size={13}/>
          <input type="search" aria-label="搜索公司或域名" placeholder="搜公司或域名" value={query} onChange={e => setQuery(e.target.value)}/>
        </label>
        <IB icon={RefreshCw} label="刷新域名" onClick={() => setRefresh(v => v + 1)}/>
      </div>
    </div>
    <DomainTable key={device + refresh} device={device} query={query}/>
  </Dialog>;
}

function DomainTable({device, query}) {
  const [report, setReport] = useState(null);
  const [error, setError] = useState('');

  useEffect(() => {
    const controller = new AbortController();
    const endpoint = device === 'ios' ? '/api/ai-shadowrocket' : device === 'nas' ? '/api/ai-nas' : '/api/ai-failover';
    api(endpoint, {action: 'domains'}, {signal: controller.signal})
      .then(setReport)
      .catch(e => { if (!controller.signal.aborted) setError(e.message); });
    return () => controller.abort();
  }, [device]);

  const pending = report?.pending?.map(domain => ({domain, suffix: true, pending: true})) || [];
  const rawRows = report?.domains?.map(domain => ({domain, suffix: true})) || report?.loaded || [];
  const groups = report ? groupByCompany([...pending, ...rawRows], report.companies, query) : [];

  return <div className="r-dialog-body q-content ai-domains">
    {error ? <p role="alert" className="q-bad">{error}</p> :
      !report ? <p role="status" className="nas-progress"><LoaderCircle size={15}/>读取中…</p> : <>
        {device === 'ios' ? (
          <p className="q-muted">共 {rawRows.length} 条域名规则。</p>
        ) : (
          <p className="q-muted">
            已加载 {report.loaded.length} 条
            {pending.length > 0 && <span className="nas-missing"> · 待应用 {pending.length} 条</span>}
            {!report.ruleMode && <span className="nas-missing"> · 非规则模式</span>}
            {report.other > 0 && ` · 另有 ${report.other} 条其他 AI 规则`}
          </p>
        )}
        <table aria-label="AI 域名规则">
          <thead><tr>
            <th scope="col">公司</th>
            <th scope="col">域名</th>
            <th scope="col">匹配</th>
            <th scope="col">状态</th>
          </tr></thead>
          {groups.map(([company, rows]) => (
            <tbody key={company}>
              {rows.map((row, index) => (
                <tr key={row.domain + row.suffix}>
                  {index === 0 && <th scope="rowgroup" rowSpan={rows.length}><span>{company}</span></th>}
                  <td className="ai-domain-name">{row.domain}</td>
                  <td>{row.suffix ? '含子域' : '仅此'}</td>
                  <td className={row.pending ? 'nas-missing' : 'ai-loaded'}>
                    {device === 'ios' ? '配置规则' : row.pending ? '待应用' : '已加载'}
                  </td>
                </tr>
              ))}
            </tbody>
          ))}
        </table>
      </>}
  </div>;
}
