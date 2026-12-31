import React, {memo, useCallback, useEffect, useMemo, useState} from 'react';
import {monitorTime as fmt, Trend, TrendHeader, TrendLabel, TrendLegend} from './QualityTrend.jsx';
import {Dialog} from '@astryxdesign/core/Dialog';
import {ContextMenu} from '@astryxdesign/core/ContextMenu';
import {ChevronRight, Gauge, GitBranch, Pause, Play, RefreshCw, Search, Settings, Heart, X} from 'lucide-react';
import {api} from './api.js';
import {useFailoverEntry} from './useFailoverEntry.js';
import {B, IB, purityHint, parseNodeName, RegionBadge} from './shared.jsx';
import './quality.css';
import {QualityTabs, scoreOrders, SubscriptionQuality} from './SubscriptionQuality.jsx';

export const ranges = [[1, '24h'], ...[7, 30, 90, 180, 365].map(days => [days, days + '天'])];

export function CoverageHeader({days}) {
  const label = days === 1 ? '监控小时' : '监控天数';
  return <TrendLabel content={<>
    <strong>{label}　北京时间</strong>
    <span>定期检测成功或失败都计入，未确认和额外复查不计入。</span>
  </>}>{label}</TrendLabel>;
}

export function Coverage({days, stats}) {
  const hourly = days === 1;
  const count = (hourly ? stats?.monitored_hours : stats?.monitored_days) ?? 0;
  const label = hourly ? count + '/24 小时' : count + '/' + days + ' 天';
  return <TrendLabel className="q-coverage" content={<>
    <strong>{hourly ? '近 24 小时' : '近 ' + days + ' 天'}　有效监测 {count} {hourly ? '小时' : '天'}</strong>
    {stats?.earliest_valid != null && <span>最早监测（保留记录） {fmt(stats.earliest_valid)}</span>}
    <span>有效检测 {stats?.samples ?? 0} 次</span>
    {!hourly && <span>晚高峰覆盖 {stats?.peak_days ?? 0} 天（19–23 点）</span>}
    <span>按北京时间统计，有定期检测结果就计入，不代表全天在线。</span>
  </>}>{label}</TrendLabel>;
}
const presets = [['省流', 60, 12], ['均衡', 30, 6], ['精细', 5, 1]];
const statuses = {up: '连通', down: '未连通', unknown: '未确认'};
export const units = (value, unit = '') => value == null ? '—' : value + unit;
const toggle = (ids, id) => ids.includes(id) ? ids.filter(k => k !== id) : [...ids, id];

function period(plan, row) {
  if (row.unsupported || plan.exclude.includes(row.id)) return null;
  const intervals = [];
  if (plan.all || plan.profiles.includes(row.profile_id)) intervals.push(plan.minutes);
  if (row.favorite && plan.favorites) intervals.push(plan.favorite_minutes);
  if (plan.nodes.includes(row.id)) intervals.push(plan.focus_minutes);
  return intervals.length ? Math.min(...intervals) : null;
}

export function Segments({options, value, onChange, label}) {
  return <div className="q-segment" role="group" aria-label={label}>
    {options.map(([id, text]) => (
      <button type="button" key={id} aria-pressed={value === id} onClick={() => onChange(id)}>{text}</button>
    ))}
  </div>;
}

function Sheet({title, children, onClose, busy, actions}) {
  return <Dialog isOpen onOpenChange={open => !open && !busy && onClose()} padding={0} width={600}
    className="r-dialog production-dialog q-sheet" aria-labelledby="quality-title">
    <div className="r-dialog-head"><h2 id="quality-title">{title}</h2><IB label="关闭" icon={X} isDisabled={busy} onClick={onClose}/></div>
    <div className="r-dialog-body q-content" role="region" aria-labelledby="quality-title" tabIndex={0}>{children}</div>
    <div className="r-dialog-foot">{actions}</div>
  </Dialog>;
}

function Plan({data, profiles, onClose, onSave, busy, error}) {
  const [draft, setDraft] = useState(data.plan);
  const [text, setText] = useState('');
  const update = patch => setDraft(d => ({...d, ...patch}));
  const selected = data.rows.filter(r => period(draft, r));
  const invalid = Object.entries({minutes: 1440, favorite_minutes: 1440, focus_minutes: 1440, ip_hours: 24, daily_mb: 5000})
    .some(([key, max]) => !Number.isInteger(draft[key]) || draft[key] < (key.endsWith('minutes') ? 5 : 1) || draft[key] > max);
  const focusCount = selected.filter(r => draft.nodes.includes(r.id) || (draft.favorites && r.favorite)).length;
  const speedTests = draft.auto_speed ? Math.min(focusCount, data.auto_speed_limit) : 0;
  const estimate = invalid ? 0 : Math.ceil(selected.reduce((total, row) => total + 0.02 * (1440 / period(draft, row) + 24 / draft.ip_hours), 0) + speedTests * 1.02);

  function field(key, label, unit, max = 1440) {
    return <label className="q-field">{label}<span>
      <input type="number" aria-label={label} min={unit === '分钟' ? 5 : 1} max={max}
        value={draft[key]} onChange={e => update({[key]: e.target.value === '' ? '' : Number(e.target.value)})}/>
      {unit}
    </span></label>;
  }

  return <Sheet title="监控设置" onClose={onClose} busy={busy} actions={<>
    <span className="q-summary">{selected.length} 条 · {invalid ? '请检查间隔' : `约 ${estimate} MB/天`}</span>
    <B variant="ghost" isDisabled={busy} onClick={onClose}>取消</B>
    <B variant="primary" isDisabled={busy || invalid || (!selected.length && draft.enabled)} onClick={() => onSave(draft)}>保存</B>
  </>}>
    <div className="q-flex"><h3>监控范围</h3><button type="button" className="q-link" onClick={() => update({all: false, favorites: false, nodes: [], profiles: [], exclude: []})}>清空</button></div>
    <div className="q-choices">
      <label><input type="checkbox" checked={draft.all} onChange={() => update({all: !draft.all})}/>全部订阅</label>
      <label><input type="checkbox" checked={draft.favorites} onChange={() => update({favorites: !draft.favorites})}/>收藏节点</label>
    </div>
    {!draft.all && <div className="q-choices q-sources">{profiles.map(p => (
      <label key={p.id}><input type="checkbox" checked={draft.profiles.includes(p.id)} onChange={() => update({profiles: toggle(draft.profiles, p.id)})}/>{p.name}</label>
    ))}</div>}
    <details className="q-expand"><summary>指定线路 · 重点 {selected.filter(r => draft.nodes.includes(r.id)).length} 条</summary>
      <input className="q-input" aria-label="查找指定线路" placeholder="搜名称或订阅" value={text} onChange={e => setText(e.target.value)}/>
      <div className="q-pick">{data.rows.filter(r => [r.name, r.profile].join(' ').toLowerCase().includes(text.trim().toLowerCase())).map(r => (
        <label key={r.id}>
          <span>{r.name}<small>{r.profile}</small></span>
          {r.unsupported ? <small>不支持</small> : <select aria-label={'监控方式 ' + r.name}
            value={draft.exclude.includes(r.id) ? 'off' : draft.nodes.includes(r.id) ? 'focus' : 'default'}
            onChange={e => update({
              nodes: [...draft.nodes.filter(id => id !== r.id), ...(e.target.value === 'focus' ? [r.id] : [])],
              exclude: [...draft.exclude.filter(id => id !== r.id), ...(e.target.value === 'off' ? [r.id] : [])]
            })}>
            <option value="default">跟随范围</option><option value="focus">重点监控</option><option value="off">不监控</option>
          </select>}
        </label>
      ))}</div>
    </details>
    <div className="q-flex">
      <h3>检查间隔</h3>
      <Segments label="频率预设" options={presets.map(([name]) => [name, name])}
        value={presets.find(([, min, hours]) => min === draft.minutes && hours === draft.ip_hours)?.[0]}
        onChange={id => { const [, minutes, ip_hours] = presets.find(([key]) => id === key); update({minutes, ip_hours}); }}/>
    </div>
    <div className="q-fields">
      {field('minutes', '订阅', '分钟')}{field('ip_hours', '出口 IP', '小时', 24)}
      {field('favorite_minutes', '收藏', '分钟')}{field('focus_minutes', '重点', '分钟')}
    </div>
    <div className="q-flex"><h3>每日预算</h3>{field('daily_mb', '上限', 'MB', 5000)}</div>
    <label className="q-check"><input type="checkbox" checked={draft.auto_speed} onChange={() => update({auto_speed: !draft.auto_speed})}/>自动测速（收藏与重点，近 24h {data.auto_speed_count}/{data.auto_speed_limit} 次）</label>
    {(error || invalid || estimate > draft.daily_mb || (!selected.length && draft.enabled)) && (
      <div className="q-warning" role="alert">
        {error || (invalid ? '间隔 5–1440 分钟，IP 1–24 小时，预算 1–5000 MB。' : !selected.length ? '请先选择线路或暂停监控。' : '预计用量超过预算。')}
      </div>
    )}
  </Sheet>;
}

const sortNames = {
  ...scoreOrders,
  issues: '异常优先', recent: '最近检查'
};

function Calculation({row, days, order, rank}) {
  const {stats: s, rating: r} = row;
  const b = s.breakdown;
  const periodLabel = ranges.find(([id]) => id === days)[1];
  const contributions = [
    ['availability', '连通表现', `40 × (${s.first_passed} + ${s.retry_passed} × ${s.retry_credit}) ÷ ${s.samples}`],
    ['jitter', '延迟波动', `20 × (1 − ${s.jitter} ÷ 350)`],
    ['ip', 'IP 稳定', `20 × (1 − ${s.changes} ÷ ${s.comparisons})`],
    ['latency', '平均延迟', `10 × (1200 − ${s.mean}) ÷ 1000`],
    ['outages', '断线', `10 × (1 − ${s.outages} ÷ ${s.samples} × 5)`],
  ];
  const missingOverall = !r ? '无有效纯净度' : s.score == null ? '采样不足' : '最近未连通';
  return <details className="q-expand q-calc">
    <summary>怎么算 · {sortNames[order]}{rank > 0 ? ` 第 ${rank} 位` : ''}</summary>
    <div className="q-calc-row">
      <b>{periodLabel}</b><span>{s.start ? `${fmt(s.start)} – ${fmt(s.end ?? s.last?.at)}` : '无记录'}</span><strong>{s.samples} 次</strong>
    </div>
    {b ? <>
      {contributions.map(([id, name, formula]) => {
        const part = b.parts[id];
        return <div className="q-calc-row" key={id}>
          <b>{name}</b><span>{part ? formula : '数据不足'}</span>
          <strong>{part ? `${Number(part[0].toFixed(2))} / ${part[1]}` : '—'}</strong>
        </div>;
      })}
      <div className="q-calc-row">
        <b>下载分</b>
        <span>{b.speed_score == null ? '未测速' : `${s.speed_median} ÷ ${s.speed_target} × 100 (10%)`}</span>
        <strong>{b.speed_score == null ? '—' : Number(b.speed_score.toFixed(1))}</strong>
      </div>
      <div className="q-calc-row q-total">
        <b>质量</b><span>上限 {b.cap}</span><strong>{s.score} 分</strong>
      </div>
    </> : <p>至少 6 次有效采样并跨满 30 分钟后出分。</p>}
    <div className="q-calc-row">
      <b>纯净度</b><span>{r ? `100 − ${r.risk} (IPPure)` : '无评分'}</span><strong>{units(r?.purity, ' 分')}</strong>
    </div>
    <div className="q-calc-row q-total">
      <b>综合分</b><span>{r?.overall != null ? `(${r.purity} × 2 + ${s.score}) ÷ 3 × ${s.rate}%` : missingOverall}</span>
      <strong>{units(r?.overall, ' 分')}</strong>
    </div>
    {days > 30 && <p>按北京时间分为 30 格，每格 {days === 365 ? '12 或 13' : days / 30} 天。颜色取该段最差的连通状态，半格表示只覆盖部分小时，灰色表示无有效记录。</p>}
    {days === 30 && <p>按北京时间每天一格，颜色取当天最差的连通状态。满格表示 24 个小时均有记录，半格表示只测到部分小时，灰色表示没有有效记录。</p>}
  </details>;
}

// 右侧滑出式监控检查器抽屉（替代居中遮挡弹窗）
function DetailsDrawer({row, days, data, onClose, busy, error, probe, order, rank}) {
  const [tab, setTab] = useState('events');
  const stats = row.stats || {};
  const running = data.active === row.id, pending = data.queued.includes(row.id);
  const waiting = running || pending || busy;

  useEffect(() => {
    const onKey = e => { if (e.key === 'Escape' && !busy) onClose(); };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [busy, onClose]);

  const metrics = [
    ['综合分', units(row.rating?.overall)],
    ['质量分', units(stats.score)],
    ['纯净度', units(row.rating?.purity)],
    ['连通率', units(stats.rate, '%'), stats.first != null && stats.first !== stats.rate ? `一次 ${stats.first}%` : ''],
    ['平均延迟', units(stats.mean, ' ms'), stats.jitter != null ? `±${stats.jitter} ms` : ''],
    ['晚间连通', units(stats.peak_rate, '%'), stats.peak_ms != null ? `${stats.peak_ms} ms` : ''],
  ];
  const trendSummary = [
    days === 1 ? '监控 ' + (stats.monitored_hours ?? 0) + '/24 小时' : '监控 ' + (stats.monitored_days ?? 0) + '/' + days + ' 天',
    stats.samples != null ? `采样 ${stats.samples} 次` : '',
    stats.outages != null ? `断线 ${stats.outages} 次` : '',
    stats.comparisons > 0 ? `IP 变 ${stats.changes} 次` : '',
  ].filter(Boolean).join(' · ');
  const sameIp = Boolean(row.rating?.ip && stats.ip && row.rating.ip === stats.ip);

  const {cc, title: cleanTitle} = parseNodeName(row.name);
  return <>
    <div className="cl-inspector-backdrop" onClick={() => !busy && onClose()}/>
    <aside className="cl-inspector" role="dialog" aria-modal="true" aria-labelledby="quality-detail-title">
      <div className="cl-insp-head">
        <div style={{minWidth: 0}}>
          <div className="cl-insp-title-row">
            <RegionBadge cc={cc}/>
            <h2 id="quality-detail-title" title={row.name}>{cleanTitle}</h2>
          </div>
          <div className="cl-insp-sub">{row.profile} · {ranges.find(([id]) => id === days)[1]}</div>
        </div>
        <IB label="关闭" icon={X} isDisabled={busy} onClick={onClose}/>
      </div>

      <div className="cl-insp-body">
        {error && <div role="alert" className="q-warning">{error}</div>}
        <div className="q-metrics">{metrics.map(([name, value, sub]) => (
          <div key={name}>
            <small>{name}</small>
            <strong>{value}</strong>
            {sub && <small className="q-metric-sub">{sub}</small>}
          </div>
        ))}</div>

        <section className="cl-insp-trend-box" aria-label="连通走势">
          <div className="cl-insp-trend-head">
            <h3>连通走势</h3>
            {trendSummary && <span>{trendSummary}</span>}
          </div>
          <Trend stats={stats} days={days} data={data} showDates={days !== 1}/>
          <TrendLegend days={data.days}/>
        </section>

        <div className="q-facts">
          {sameIp ? (
            <div>出口 IP <strong>{stats.ip}</strong><small>评分 {fmt(row.rating.checked_at)}{row.rating.review ? ' · 待复查' : ''}</small></div>
          ) : <>
            <div>评分 IP <strong>{row.rating?.ip || '—'}</strong><small>{row.rating ? `${fmt(row.rating.checked_at)}${row.rating.review ? ' · 待复查' : ''}` : ''}</small></div>
            <div>监控出口 <strong>{stats.ip || '未获取'}</strong>{stats.ip && <small>{fmt(stats.ip_at)}</small>}</div>
            {row.rating?.different_exit && <p className="q-warning">评分 IP 与监控出口不同，纯净度沿用上次评分。</p>}
          </>}
          {stats.speed_count > 0 && (
            <div>下载中位数 <strong>{units(stats.speed_median, ' Mbps')}</strong>
              <small>{`${stats.speed_count} 次 · 最近 ${units(stats.speed, ' Mbps')} · ${fmt(stats.speed_at)}`}</small>
              {stats.speed_range && <small> · 范围 {stats.speed_range.join(' – ')} Mbps</small>}
            </div>
          )}
          {stats.last && <div>上次检查 <strong>{stats.last.note || statuses[stats.last.status]}</strong><small>{fmt(stats.last.at)}</small></div>}
        </div>

        {stats.last?.extra_error && <p className="q-warning">{stats.last.extra_error}</p>}
        <Calculation row={row} days={days} order={order} rank={rank}/>

        <Segments label="监控记录" options={[['events', '变化记录'], ['recent', '最近检查']]} value={tab} onChange={setTab}/>
        <div className="q-history">{stats[tab]?.length ? stats[tab].map(s => (
          <div key={s.at}>
            <time>{fmt(s.at)}</time>
            <span className={s.status === 'down' ? 'q-bad' : ''}>
              {[tab === 'events' && s.config_change && '首次测到新配置', s.recovered ? '恢复连通' : s.note || statuses[s.status], s.previous_ip ? `${s.previous_ip} → ${s.ip}` : s.ip, s.mbps != null ? `${s.mbps} Mbps` : '', s.extra_error].filter(Boolean).join(' · ')}
            </span>
            <small>{units(s.ms, ' ms')}</small>
          </div>
        )) : <p className="q-muted">{tab === 'events' ? '暂无变化' : '等待首次检查'}</p>}</div>
      </div>

      <div className="cl-insp-foot">
        <span className="q-summary">{running ? '检查中…' : pending ? '已排队' : row.next_at && !data.limited ? `下次 ${fmt(row.next_at)}` : '已暂停'}</span>
        <B variant="secondary" icon={Gauge} isDisabled={waiting || data.limited} onClick={() => probe(true)}>测速 1 MB</B>
        <B variant="primary" icon={RefreshCw} isDisabled={waiting || data.limited} isLoading={running} onClick={() => probe(false)}>复测</B>
      </div>
    </aside>
  </>;
}

function RouteMenu({id, notify, onFailoverChange, children}) {
  const [opened, setOpened] = useState(false);
  const entry = useFailoverEntry(opened ? id : null, notify);
  return <ContextMenu label="线路操作" menuWidth={232} onOpenChange={setOpened}
    items={[{
      label: entry.label, icon: <GitBranch size={15}/>, isDisabled: entry.isDisabled,
      onClick: async () => { if (await entry.add()) onFailoverChange?.(); }
    }]}>
    <div className="q-item">{children}</div>
  </ContextMenu>;
}

const QualityList = memo(function QualityList({rows, data, days, selected, open, onFavorite, favoritePending, empty, order, notify, failoverRoleById, onFailoverChange}) {
  return <div className="q-table">
    <div className="q-cols q-labels">
      <span>线路</span>
      <span className={order === 'overall' ? 'q-sorted' : ''} title="（纯净度 × 2 + 质量）÷ 3 × 连通率">综合</span>
      <span className={order === 'quality' ? 'q-sorted' : ''}>质量</span>
      <span className={order === 'purity' ? 'q-sorted' : ''} title={purityHint}>纯净</span>
      <span>连通</span>
      <span>延迟</span>
      <CoverageHeader days={days}/>
      <TrendHeader days={days} data={data}/>
      <span/>
    </div>
    {rows.map(r => {
      const s = r.stats, last = s?.last, active = r.id === data.active;
      const status = active ? '检查中' : data.queued.includes(r.id) ? '排队' : !last ? '待采样' : last.status === 'down' ? '断线' : last.status === 'unknown' ? '未确认' : s.score == null ? '观察' : '';
      const rating = r.rating;
      const purityTip = rating?.different_exit ? '评分 IP 与监控出口不同' : rating ? `${purityHint} · ${fmt(rating.checked_at)}` : '无有效评分';
      const favoriteLabel = (r.favorite ? '取消收藏 ' : '收藏 ') + r.name;
      const {cc, title} = parseNodeName(r.name);
      const failoverRole = failoverRoleById?.get(r.id);
      return <RouteMenu key={r.id} id={r.id} notify={notify} onFailoverChange={onFailoverChange}>
        <button type="button" className="q-heart" aria-pressed={r.favorite} title={favoriteLabel}
          aria-label={favoriteLabel} disabled={favoritePending(r.id)} onClick={() => onFavorite(r)}>
          <Heart size={15} strokeWidth={1.8} fill={r.favorite ? 'currentColor' : 'none'} aria-hidden="true"/>
        </button>
        <button type="button" className={`q-cols q-row ${selected === r.id ? 'is-selected' : ''}`}
          onClick={() => open(r.id)} aria-label={'查看质量 ' + r.name}>
          <span className="q-route" title={`${r.name} · ${r.profile}`}>
            <span className="q-route-head">
              <RegionBadge cc={cc} size="xs"/>
              <strong>{title}</strong>
              {failoverRole && (
                <span className={`cl-b-pill ${failoverRole.primary ? 'is-failover-primary' : 'is-failover'}`} title={failoverRole.title}>
                  <GitBranch size={10} strokeWidth={2} aria-hidden="true"/>{failoverRole.label}
                </span>
              )}
            </span>
            <small>{r.profile} · {r.minutes}m</small>
          </span>
          <span className={order === 'overall' ? 'q-score' : ''}>{units(rating?.overall)}</span>
          <span className={order === 'quality' ? 'q-score' : ''}>
            {s?.score}
            {status && <span className={'q-score-status ' + (active ? 'q-active' : last?.status === 'down' ? 'q-bad' : 'q-muted')}>{status}</span>}
          </span>
          <span className={order === 'purity' ? 'q-score' : ''} title={purityTip}>
            {units(rating?.purity)}{rating?.review && <sup aria-label="待复查">*</sup>}
          </span>
          <span>{units(s?.rate, '%')}</span>
          <span>
            {units(s?.mean)}±{units(s?.jitter, 'ms')}
            {s?.speed_median != null && <small className="q-download">↓{s.speed_median}M</small>}
          </span>
          <Coverage days={days} stats={s}/>
          <span className="q-graph"><Trend stats={s} days={days} data={data} showDates/></span>
          <ChevronRight size={14} style={{color: 'var(--ink-3)'}}/>
        </button>
      </RouteMenu>;
    })}
    {!rows.length && <div className="q-empty">{empty}</div>}
  </div>;
});

function monitorRows(data, source, metric, query, order) {
  const monitored = data.rows.filter(r => r.minutes);
  const favorites = monitored.filter(r => r.favorite);
  const favoriteSources = new Set(favorites.map(r => r.profile_id));
  const onlyFavorites = source.startsWith('favorites:');
  const profileId = onlyFavorites ? source.slice('favorites:'.length) : source;
  const scope = (onlyFavorites ? favorites : monitored).filter(r => !profileId || r.profile_id === profileId);
  const empty = onlyFavorites && !scope.length ? '当前范围内暂无收藏。' : '无匹配线路';
  const sampled = scope.filter(r => r.stats?.observations);
  const failed = sampled.filter(r => r.stats.last?.status === 'down');
  const metrics = [
    ['all', '全部', scope],
    ['down', '异常', failed],
  ];
  const subset = (metrics.find(([key]) => key === metric) || metrics[0])[2];
  const search = query.trim().toLowerCase();
  const filtered = search
    ? subset.filter(r => [r.profile, r.name, r.stats?.ip].join(' ').toLowerCase().includes(search))
    : [...subset];

  function sortValue(row) {
    const stats = row.stats;
    switch (order) {
      case 'overall': return row.rating?.overall ?? -1;
      case 'purity': return row.rating?.purity ?? -1;
      case 'issues': return stats?.last?.status === 'down' ? 3 : stats?.last?.status === 'unknown' ? 2 : 0;
      case 'ip': return stats?.changes || 0;
      case 'recent': return stats?.last?.at || 0;
      default: return stats?.score ?? -1;
    }
  }
  filtered.sort((a, b) => {
    const left = sortValue(a), right = sortValue(b);
    if (left !== right || left < 0 || (order !== 'quality' && order !== 'overall')) return right - left;
    return b.stats.first - a.stats.first;
  });

  return {monitored, favorites, favoriteSources, metrics, filtered, empty};
}

export default function Quality({days, setDays, refresh, notify, enabled, profiles, onFavorite, favoritePending, failoverRoleById, onFailoverChange}) {
  const [view, setView] = useState('nodes');
  const [subscriptionOrder, setSubscriptionOrder] = useState('quality');
  const [data, setData] = useState(null);
  const [source, setSource] = useState('');
  const [query, setQuery] = useState('');
  const [order, setOrder] = useState('overall');
  const [metric, setMetric] = useState('all');
  const [editing, setEditing] = useState(false);
  const [selected, setSelected] = useState('');
  const [fetchError, setFetchError] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [revision, reload] = useState(0);

  useEffect(() => {
    const abort = new AbortController();
    let timer;
    async function load() {
      try {
        const get = key => api('/api/quality?days=' + days + (key ? '&node=' + encodeURIComponent(key) : ''), undefined,
          {signal: AbortSignal.any([abort.signal, AbortSignal.timeout(days > 30 ? 90000 : 15000)])});
        const [overview, detail] = await Promise.all([get(), selected ? get(selected) : null]);
        if (abort.signal.aborted) return;
        setFetchError('');
        setData({...overview, days, detail: detail?.rows[0]});
        if (selected && !detail?.rows[0]) { setSelected(''); notify('这条线路已移除'); }
      } catch (e) {
        if (!abort.signal.aborted) {
          setFetchError(e.name === 'TimeoutError' ? '读取监控记录超时。' : e.message);
        }
      }
      if (!abort.signal.aborted) timer = setTimeout(load, selected ? 1800 : 5000);
    }
    load();
    return () => { abort.abort(); clearTimeout(timer); };
  }, [days, revision, selected, notify]);

  async function submit(path, body) {
    setBusy(true); setError('');
    try {
      await api(path, body);
      if (body.quality) { setEditing(false); notify(body.quality.enabled ? '监控已开启' : '监控已暂停'); refresh(); }
      reload(x => x + 1);
    } catch (e) { setError(e.message); }
    finally { setBusy(false); }
  }

  function inspectSubscription(id) {
    setSource(id);
    setMetric('all');
    setQuery('');
    setOrder(subscriptionOrder);
    setView('nodes');
    document.getElementById('quality-tab-nodes')?.focus();
  }

  const changeFavorite = useCallback(async row => {
    if (favoritePending(row.id)) return;
    const saved = await onFavorite(row);
    if (!saved) return;
    setData(current => ({
      ...current,
      rows: current.rows.map(item => {
        if (item.id !== row.id) return item;
        const next = {...item, favorite: !row.favorite};
        return {...next, minutes: period(current.plan, next)};
      })
    }));
    reload(x => x + 1);
  }, [favoritePending, onFavorite]);

  const save = quality => submit('/api/settings', {quality});
  const close = () => { setEditing(false); setSelected(''); setError(''); };
  const open = useCallback(id => { setSelected(id); setError(''); }, []);
  const rows = useMemo(() => data && monitorRows(data, source, metric, query, order),
    [data, source, metric, query, order]);
  const {plan} = data || {};
  const pending = days !== data?.days;
  const unavailable = !data || (pending && Boolean(fetchError));
  const monitoring = plan?.enabled ?? enabled;
  const periodName = days === 1 ? '24 小时' : days + ' 天';
  const issue = error || fetchError || data?.error;

  function selectPeriod(next) {
    if (next === days && fetchError) reload(x => x + 1);
    setFetchError('');
    setDays(next);
  }

  const header = (
    <header className="r-header q-view-header">
      <h1>
        <strong>监控</strong>
        {pending && <span role="status">{fetchError ? `${periodName}加载失败` : `正在读取 ${periodName}记录…`}</span>}
      </h1>
      <QualityTabs value={view} onChange={setView}/>
      <div className="r-header-tools">
        <Segments label="统计时段" value={days} onChange={selectPeriod} options={ranges}/>
        <IB icon={Settings} label="监控设置" isDisabled={unavailable} onClick={() => { setError(''); setEditing(true); }}/>
        <B variant={monitoring ? 'secondary' : 'primary'} icon={monitoring ? Pause : Play}
          isDisabled={unavailable || busy || (!monitoring && !rows.monitored.length)}
          onClick={() => save({...plan, enabled: !plan.enabled})}>
          {monitoring ? '暂停监控' : '开启监控'}
        </B>
      </div>
    </header>
  );

  if (unavailable) return <>
    {header}
    <main className="r-main" aria-busy={!fetchError}>
      {fetchError && <div className="q-warning q-flex" role="alert">
        {fetchError}
        <B variant="secondary" onClick={() => selectPeriod(days)}>重试</B>
      </div>}
    </main>
  </>;

  const {favorites, favoriteSources, metrics, filtered, empty} = rows;
  return <>
    {header}
    <main className="r-main q-main" aria-busy={pending} inert={pending}>
      <div className="q-view-pane" id="quality-panel-nodes" role="tabpanel"
        aria-labelledby="quality-tab-nodes" hidden={view !== 'nodes'}>
        {view === 'nodes' && <>
          <section className="q-panel q-kpi-strip">
            {metrics.map(([key, label, rows]) => (
              <button key={key} type="button" className="q-overview-btn" aria-pressed={metric === key}
                onClick={() => setMetric(key === metric ? 'all' : key)}>
                <span>{label}</span><strong className={key === 'down' && rows.length ? 'q-bad' : ''}>{rows.length}</strong>
              </button>
            ))}
            <div className="q-kpi-right">
              <label className="q-search"><Search size={14}/><input aria-label="搜索监控线路" placeholder="搜索" value={query} onChange={e => setQuery(e.target.value)}/></label>
              <select className="cl-select-clean" aria-label="筛选订阅" value={source} onChange={e => { setSource(e.target.value); setMetric('all'); }}>
                <option value="">全部订阅</option>
                <option value="favorites:">收藏（{favorites.length}）</option>
                <optgroup label="订阅">{profiles.map(p => <option key={p.id} value={p.id}>{p.name}</option>)}</optgroup>
                <optgroup label="订阅收藏">{profiles.filter(p => favoriteSources.has(p.id) || source === 'favorites:' + p.id).map(p => (
                  <option key={p.id} value={'favorites:' + p.id}>{p.name} · 收藏</option>
                ))}</optgroup>
              </select>
              <select className="cl-select-clean" aria-label="监控排序" value={order} onChange={e => setOrder(e.target.value)}>
                {Object.entries(sortNames).map(([id, name]) => <option key={id} value={id}>{name}</option>)}
              </select>
            </div>
          </section>

          {issue && <p className="q-warning" role="alert">{issue}</p>}

          {data.days >= 30 && <TrendLegend days={data.days}/>}
          <QualityList rows={filtered} order={order} empty={empty} notify={notify} selected={selected}
            onFavorite={changeFavorite} favoritePending={favoritePending} data={data} days={data.days}
            open={open} failoverRoleById={failoverRoleById} onFailoverChange={onFailoverChange}/>
        </>}
      </div>
      <div className="q-view-pane" id="quality-panel-subscriptions" role="tabpanel"
        aria-labelledby="quality-tab-subscriptions" hidden={view !== 'subscriptions'}>
        {view === 'subscriptions' && <>
          {issue && <p className="q-warning" role="alert">{issue}</p>}
          <SubscriptionQuality items={data.subscriptions} order={subscriptionOrder}
            onOrder={setSubscriptionOrder} onInspect={inspectSubscription}/>
        </>}
      </div>
    </main>

    {editing && <Plan data={data} profiles={profiles} onClose={close} busy={busy} error={error} onSave={save}/>}
    {selected && data.detail?.id === selected && (
      <DetailsDrawer row={data.detail} order={order} rank={filtered.findIndex(r => r.id === selected) + 1}
        days={data.days} data={data} onClose={close} busy={busy} error={issue}
        probe={speed => submit('/api/quality/check', {node_id: selected, speed})}/>
    )}
  </>;
}
