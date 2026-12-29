import React, {useState} from 'react';
import {api} from './api.js';
import {RefreshCw} from 'lucide-react';
import {Button} from '@astryxdesign/core/Button';

const labelOf = children => React.Children.toArray(children).map(c =>
  typeof c === 'string' || typeof c === 'number' ? String(c) : React.isValidElement(c) ? labelOf(c.props.children) : ''
).join('');

export function B({children, icon: Icon, size = 'sm', ...props}) {
  return <Button label={props.label || labelOf(children)} size={size}
    icon={Icon ? <Icon size={14} strokeWidth={1.8}/> : undefined} {...props}>
    <span className="r-btn-content">{children}</span>
  </Button>;
}

export function IB({label, icon: Icon, className, ...props}) {
  return <Button label={label} isIconOnly size="sm" variant="ghost"
    className={['cl-icon-btn', className].filter(Boolean).join(' ')}
    icon={<Icon size={15} strokeWidth={1.8}/>} {...props}/>;
}

export function Toggle({checked, disabled, label, onChange}) {
  return <button type="button" role="switch" aria-checked={!!checked} aria-label={label}
    disabled={disabled} className="cl-toggle" onClick={() => onChange(!checked)}/>;
}

const REGION_HINTS = [
  [/香港|\bHK\b|Hong\s*Kong/i, 'HK'],
  [/台湾|台灣|\bTW\b|Taiwan|Taipei/i, 'TW'],
  [/日本|\bJP\b|Japan|Tokyo|Osaka/i, 'JP'],
  [/新加坡|狮城|\bSG\b|Singapore/i, 'SG'],
  [/美国|美國|\bUS\b|United\s*States|Los\s*Angeles|San\s*Jose|Silicon|Seattle/i, 'US'],
  [/韩国|韓國|\bKR\b|Korea|Seoul/i, 'KR'],
  [/印度|\bIN\b|India|Mumbai/i, 'IN'],
  [/马来|馬來|\bMY\b|Malaysia/i, 'MY'],
  [/印尼|\bID\b|Indonesia|Jakarta/i, 'ID'],
  [/越南|\bVN\b|Vietnam/i, 'VN'],
  [/英国|英國|\bGB\b|\bUK\b|London/i, 'GB'],
  [/德国|德國|\bDE\b|Germany|Frankfurt/i, 'DE'],
  [/法国|法國|\bFR\b|France|Paris/i, 'FR'],
  [/荷兰|荷蘭|\bNL\b|Netherlands/i, 'NL'],
  [/加拿大|\bCA\b|Canada/i, 'CA'],
  [/澳洲|澳大利亚|\bAU\b|Australia|Sydney/i, 'AU'],
  [/土耳其|\bTR\b|Turkey/i, 'TR'],
  [/俄罗斯|俄羅斯|\bRU\b|Russia/i, 'RU'],
  [/泰国|泰國|\bTH\b|Thailand/i, 'TH'],
  [/菲律宾|菲律賓|\bPH\b|Philippines/i, 'PH'],
];

/** 解析节点名开头的国旗 Emoji（解决 Windows 渲染为 SGSingapore 粘连的问题） */
export function parseNodeName(raw) {
  const text = String(raw || '').trim();
  const points = [...text];
  if (points.length >= 2) {
    const a = points[0].codePointAt(0);
    const b = points[1].codePointAt(0);
    if (a >= 0x1F1E6 && a <= 0x1F1FF && b >= 0x1F1E6 && b <= 0x1F1FF) {
      const cc = String.fromCharCode(65 + (a - 0x1F1E6), 65 + (b - 0x1F1E6));
      const clean = points.slice(2).join('').replace(/^[\s\-_|·]+/, '').trim() || text;
      return {cc, title: clean};
    }
  }
  for (const [pattern, cc] of REGION_HINTS) {
    if (pattern.test(text)) return {cc, title: text};
  }
  return {cc: '', title: text};
}

export function RegionBadge({cc, size = 'sm'}) {
  if (!cc) return null;
  return <span className={`cl-cc ${size === 'xs' ? 'is-xs' : ''}`} data-cc={cc} aria-hidden="true">{cc}</span>;
}

export const fmt = value => value
  ? new Date(typeof value === 'number' ? value * 1000 : value).toLocaleString('zh-CN', {
      month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hour12: false
    })
  : '尚未检测';

export function purityFromRisk(risk) {
  if (!Number.isFinite(risk) || risk < 0 || risk > 100) return null;
  return Number((100 - risk).toFixed(3));
}

export const invertLimit = value => Number((100 - value).toFixed(12));

export const purityTiers = [
  {min: 85, label: '极度纯净'},
  {min: 75, label: '纯净'},
  {min: 60, label: '中性', caution: true},
  {min: 50, label: '轻度风险', caution: true},
  {min: 30, label: '中度风险', caution: true},
  {min: 0, label: '极度风险', caution: true},
];

export function grade(purity) {
  return Number.isFinite(purity) ? purityTiers.find(tier => purity >= tier.min) : null;
}

export const purityHint = '纯净度越高越好，按最近一次有效的 IPPure 风险分换算';
export function pingHint(risk) {
  return `Ping0 参考分 ${purityFromRisk(risk)}（原风险 ${risk}%），不参与排名`;
}

export function PingAction({node, job, pending, onPing}) {
  const latest = node.latest;
  if (!latest?.ip || node.missing || node.unsupported || node.rating_state === 'ip_changed') return null;
  const previous = latest.ping0_latest;
  const score = previous?.status === 'ok' && previous.ip === latest.ip ? purityFromRisk(previous.score) : null;
  const busy = pending || job?.status === 'checking';
  const waiting = job?.status === 'waiting';
  const retry = ['error', 'expired'].includes(job?.status);
  const text = busy ? 'Ping0 查询中' : waiting ? 'Ping0 待验证' : retry ? 'Ping0 重试' : score !== null ? `Ping0 ${score}` : 'Ping0 获取';
  const label = `Ping0 ${busy ? '查询中' : waiting ? '去验证' : retry ? '重试' : score === null ? '获取' : '刷新'}，${latest.ip}${score === null ? '' : `，参考分 ${score}`}`;
  const tip = score === null ? label : pingHint(previous.score) + ' · 点击刷新';
  return <button type="button" className={`cl-fact-btn ${waiting || retry ? 'cl-fact-warn' : ''}`}
    disabled={busy} aria-label={label} title={retry && job.error ? job.error : tip}
    onClick={e => { e.stopPropagation(); onPing(node, job); }}>
    {text}{score !== null && !busy && !waiting && !retry && <RefreshCw size={11} aria-hidden="true"/>}
  </button>;
}

export function PingFeedback({job, onSaved}) {
  const [editing, setEditing] = useState(false);
  const [value, setValue] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  if (!job) return null;
  if (['error', 'expired'].includes(job.status)) {
    return <p className="ping-feedback" role="status">{job.error || 'Ping0 查询失败，请重试'}</p>;
  }
  if (job.status !== 'waiting') return null;

  async function save(event) {
    event.preventDefault();
    if (!value.trim() || busy) return;
    setBusy(true); setError('');
    try {
      await api('/api/ping0/manual', {job_id: job.job_id, ip: job.ip, page_url: `https://ping0.cc/ip/${job.ip}`, score: Number(value)});
      await onSaved();
    } catch (e) { setError(e.message); }
    finally { setBusy(false); }
  }

  return <div className="ping-feedback" onClick={e => e.stopPropagation()}>
    <p role="status">{job.helper_connected ? '网页助手已连接，等待页面出分' : '等待网页回填，尚未收到助手回应'}</p>
    {!job.helper_connected && <details><summary>安装网页助手</summary>
      <p>在浏览器扩展页开启开发者模式，加载扩展文件夹后刷新页面。</p>
      <button type="button" onClick={() => api('/api/extension-folder', {}).catch(e => setError(e.message))}>打开文件夹</button>
    </details>}
    {editing ? <form onSubmit={save}>
      <label>风险值 <input autoFocus aria-label="Ping0 网页风险值" required type="number" inputMode="decimal" min="0" max="100" step="any" value={value} onChange={e => setValue(e.target.value)}/> %</label>
      <button type="submit" disabled={busy}>保存</button>
      <button type="button" disabled={busy} onClick={() => setEditing(false)}>取消</button>
      <small>核对 IP：{job.ip}，填网页原始百分数</small>
    </form> : <div><button type="button" onClick={() => setEditing(true)}>手动录入网页分数</button></div>}
    {error && <p role="alert" className="q-bad">{error}</p>}
  </div>;
}

export function ClaudeScore({result, compact = false}) {
  if (!result) return compact ? null : <p className="r-note">Claude 信用 · 尚未检测</p>;
  const restricted = result.status === 'ok' && result.score === 0;
  const value = result.status === 'ok' ? (restricted ? '受限' : result.score) : '未取得';
  if (compact) {
    return <span className={restricted || result.status !== 'ok' ? 'cl-fact-bad' : ''}
      title={result.error || (`Claude 出口 ${result.ip || ''} · ${result.label || ''}`)}>
      Claude {value}
    </span>;
  }
  return <p className="r-note">Claude 信用 <b>{result.status === 'ok' ? `${result.score}/100` : '未取得'}</b>{' · '}{result.label || result.error}{result.ip && ` · ${result.ip}`}</p>;
}

export function Score({node, onExplain, children}) {
  const purity = purityFromRisk(node.latest?.score);
  const tier = grade(purity);
  const tone = purity == null ? '' : purity < 60 ? 'bad' : purity < 75 ? 'caution' : '';
  return <button type="button" className="cl-card-score" onClick={e => { e.stopPropagation(); onExplain(); }}
    title={purityHint} aria-label={`纯净度 ${purity ?? '未评分'}，查看评分说明`}>
    <span className={`cl-score-num ${tone}`}>{purity ?? '—'}</span>
    <span className="cl-score-sub">{tier ? tier.label : '纯净度'}</span>
    {children}
  </button>;
}
