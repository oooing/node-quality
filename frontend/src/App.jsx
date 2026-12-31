import React, {useState, useEffect, useRef, useCallback, useMemo} from 'react';
import {TextInput} from '@astryxdesign/core/TextInput';
import Quality from './Quality.jsx';
import {Trend} from './QualityTrend.jsx';
import AIFailover from './AIFailover.jsx';
import Tasks from './Tasks.jsx';
import {GitHubLink, UpdateNotice} from './AppUpdate.jsx';
import Dialogs from './Dialogs.jsx';
import {
  CardMetricsDialog, loadCardMetrics, saveCardMetrics, resolveCardMetric
} from './CardMetrics.jsx';
import {
  Activity, GitBranch, Layers, Search, Star, Folder, RefreshCw, Settings,
  SlidersHorizontal, ChevronDown, ChevronRight, X, Check, Plus, WifiOff
} from 'lucide-react';
import {
  B, IB, PingFeedback, invertLimit, parseNodeName, RegionBadge
} from './shared.jsx';
import {api} from './api.js';

function pendingIds(state) {
  return new Set([...(state?.activity?.queued || []), state?.activity?.active_id].filter(Boolean));
}
function canDetect(n) { return !n.missing && !n.unsupported; }
function connection(n) { return n.latency?.connectivity || n.last_attempt?.connectivity; }
function latestJob(s, n) { return s.ping0_jobs?.filter(j => j.node_id === n.id && j.ip === n.latest?.ip).at(-1); }

function LineCard({
  node: n, best, state, selected, canSwitch, switching,
  qRow, qualityData, cardMetrics, failoverRole,
  onFavorite, onDetail, onCheck, onSwitch, onMenu,
  onAddFailover, onOpenFailover, failoverBusy, refresh, isInspected
}) {
  const pending = pendingIds(state);
  const active = state.activity.active_id === n.id;
  const queued = pending.has(n.id);
  const conn = connection(n);
  const attempt = n.last_attempt;
  const latencyFailure = n.latency?.status === 'error' && (!attempt || Date.parse(n.latency.checked_at) > Date.parse(attempt.checked_at));
  const failure = latencyFailure ? n.latency : attempt;
  const error = failure?.status === 'error'
    ? (failure.diagnosis?.message || failure.error || '检测未完成')
    : n.missing ? '线路已移除' : n.unsupported || '';
  const job = latestJob(state, n);
  const {cc, title} = parseNodeName(n.name);
  const qStats = qRow?.stats;
  const hasTrend = Boolean(qualityData && qStats && (qRow?.minutes || qStats.samples > 0 || qStats.last));
  const resolved = cardMetrics.map(id => ({id, ...resolveCardMetric(id, {node: n, qRow, conn, queued})}));

  return <article
    className={`r-card cl-card-b ${best ? 'r-best' : ''} ${selected ? 'r-current' : ''} ${active ? 'checking' : ''} ${isInspected ? 'is-selected' : ''} ${n.missing ? 'is-missing' : ''}`}
    data-node={n.id}
    data-line={n.id}
    tabIndex={0}
    aria-busy={active}
    onClick={() => onDetail(n, 'history')}
    onContextMenu={e => { e.preventDefault(); onMenu(n); }}
    onKeyDown={e => {
      if (e.key === 'ContextMenu' || (e.shiftKey && e.key === 'F10')) { e.preventDefault(); onMenu(n); }
      if (e.key === 'Enter' && e.target === e.currentTarget) { e.preventDefault(); onDetail(n, 'history'); }
    }}
  >
    <div className="cl-b-head">
      <div className="cl-b-id">
        <RegionBadge cc={cc}/>
        <h3 className="cl-b-name" title={n.name}>
          <span>{title}</span>
          {n.favorite && <span className="cl-fav-mark" aria-label="已收藏"><Star size={11} fill="currentColor"/></span>}
        </h3>
        {selected && <span className="cl-b-pill is-using">使用中</span>}
        {!selected && best && <span className="cl-b-pill is-best">首选</span>}
        {!n.missing && failoverRole && (
          <span className={`cl-b-pill ${failoverRole.primary ? 'is-failover-primary' : 'is-failover'}`} title={failoverRole.title}>
            <GitBranch size={10} strokeWidth={2} aria-hidden="true"/>{failoverRole.label}
          </span>
        )}
        {active && <span className="cl-b-pill is-using">检测中</span>}
      </div>

      <div className="cl-b-ops" onClick={e => e.stopPropagation()}>
        {n.missing ? (
          <button type="button" className="cl-remove-btn" onClick={() => onFavorite(n)}>移除</button>
        ) : <>
          <div className="cl-hover-tools">
            <IB label={`${n.favorite ? '取消收藏' : '收藏'} ${n.name}`} icon={Star}
              aria-pressed={!!n.favorite} className={n.favorite ? 'is-favorite' : ''}
              onClick={() => onFavorite(n)}/>
            <IB label={`检测 ${n.name}`} icon={RefreshCw} data-action="check"
              isDisabled={queued || !canDetect(n)} isLoading={active}
              onClick={() => onCheck(n)}/>
            {canDetect(n) && <IB
              label={failoverRole ? `${failoverRole.title}，点击前往管理` : `加入 AI 主备 ${n.name}`}
              icon={GitBranch}
              className={failoverRole ? 'is-in-failover' : ''}
              isDisabled={failoverBusy}
              onClick={() => failoverRole ? onOpenFailover() : onAddFailover(n)}/>}
          </div>
          {selected ? (
            <span className="cl-b-using-text">当前</span>
          ) : canSwitch && canDetect(n) ? (
            <button type="button" className="cl-use-btn" data-action="switch"
              disabled={!!switching} onClick={() => onSwitch(n)}>
              {switching === n.id ? '换用中…' : '换用'}
            </button>
          ) : null}
        </>}
      </div>
    </div>

    {error ? (
      <div className="cl-b-error" onClick={e => { e.stopPropagation(); onDetail(n, 'history'); }}>
        {error}
      </div>
    ) : (
      <div className="cl-b-kpis-wrap">
        <div className="cl-b-kpis"
          style={{gridTemplateColumns: `repeat(${resolved.length}, minmax(0, 1fr))`}}>
          {resolved.map(m => (
            <span key={m.id} className="cl-b-kpi" title={m.desc}>
              <span className="cl-b-kpi-label">{m.label}</span>
              <strong className={`cl-b-kpi-val ${m.tone ? 'is-' + m.tone : ''}`}>{m.value}</strong>
            </span>
          ))}
        </div>
      </div>
    )}

    {job && n.rating_state !== 'ip_changed' && <PingFeedback key={job.job_id} job={job} onSaved={refresh}/>}

    {!n.missing && (
      <div className="cl-b-bar-foot">
        {hasTrend ? (
          <Trend stats={qStats} days={7} data={qualityData} className="cl-card-trend" stopClick/>
        ) : (
          <span className="cl-b-no-monitor">未开启长期监控 · 点击查看详情</span>
        )}
      </div>
    )}
  </article>;
}

export default function App() {
  const [state, setState] = useState(null);
  useEffect(() => {
    if (state?.version) document.title = `云鉴 V${state.version}`;
  }, [state?.version]);
  const [profile, setProfile] = useState(null);
  const [error, setError] = useState('');
  const [receivedAt, setReceivedAt] = useState(Date.now());
  const [tick, setTick] = useState(0);
  const [days, setDays] = useState(7);
  const [editingOrder, setEditingOrder] = useState(false);
  const [view, setView] = useState(() =>
    ['favorites', 'quality', 'failover'].includes(localStorage.getItem('line-view'))
      ? localStorage.getItem('line-view') : 'lines'
  );
  const [linesExpanded, setLinesExpanded] = useState(true);
  const [query, setQuery] = useState('');
  const [others, setOthers] = useState(false);
  const [missingFavsOpen, setMissingFavsOpen] = useState(false);
  const [modal, setModal] = useState(null);
  const [toast, setToast] = useState('');
  const [pending, setPending] = useState(new Set());
  const [enqueuing, setEnqueuing] = useState(false);
  const [controls, setControls] = useState({});
  const [groups, setGroups] = useState({});
  const [switching, setSwitching] = useState(null);
  const [cardMetrics, setCardMetrics] = useState(loadCardMetrics);
  const [qualityData, setQualityData] = useState(null);
  const [failoverData, setFailoverData] = useState({ids: [], lines: []});

  const refreshFailover = useCallback(async () => {
    try {
      const res = await api('/api/ai-failover', {}, {signal: AbortSignal.timeout(8000)});
      if (Array.isArray(res?.ids)) {
        setFailoverData({ids: res.ids, lines: Array.isArray(res.lines) ? res.lines : []});
      }
    } catch { /* 读取主备清单失败不影响主列表 */ }
  }, []);

  useEffect(() => {
    if (view === 'lines' || view === 'favorites' || view === 'quality') refreshFailover();
  }, [view, refreshFailover]);

  const failoverRoleById = useMemo(() => {
    const map = new Map();
    const byId = new Map(failoverData.lines.map(line => [line.id, line]));
    failoverData.ids.forEach((id, index) => {
      const role = {
        label: index === 0 ? '主线' : String(index),
        primary: index === 0,
        title: index === 0 ? '已加入 AI 主备 · 主线' : `已加入 AI 主备 · 备 ${index}`,
      };
      map.set(id, role);
      const metricId = byId.get(id)?.metricId;
      if (metricId && metricId !== id) map.set(metricId, role);
    });
    return map;
  }, [failoverData]);

  const updateCardMetrics = useCallback(next => {
    setCardMetrics(next);
    saveCardMetrics(next);
  }, []);

  useEffect(() => {
    if (view !== 'lines' && view !== 'favorites') return;
    let alive = true, loading = false;
    async function loadQuality() {
      if (loading) return;
      loading = true;
      try {
        const q = await api('/api/quality?days=7&all=1', undefined, {signal: AbortSignal.timeout(10000)});
        if (alive) setQualityData(q);
      } catch { /* 监控拉取失败不影响主列表 */ }
      finally { loading = false; }
    }
    loadQuality();
    const timer = setInterval(loadQuality, 6000);
    return () => { alive = false; clearInterval(timer); };
  }, [view]);

  const qualityById = useMemo(
    () => new Map((qualityData?.rows || []).map(r => [r.id, r])),
    [qualityData]
  );

  const loader = useRef(null);
  const controlLoader = useRef(null);
  const pingSeen = useRef(new Map());
  const notify = useCallback(message => setToast(message), []);
  const refresh = useCallback(() => loader.current?.(), []);

  useEffect(() => {
    let alive = true, loading = false;
    async function load() {
      if (loading) return;
      loading = true;
      try {
        const s = await api('/api/state' + (profile ? '?profile=' + encodeURIComponent(profile) : ''), undefined, {signal: AbortSignal.timeout(8000)});
        if (alive) {
          setState(s);
          setError('');
          setReceivedAt(Date.now());
          if (s.profile_id !== profile) setProfile(s.profile_id);
        }
      } catch (e) {
        if (alive) setError(e.name === 'TimeoutError' ? '检测服务迟迟未响应，正在重试。' : e.message);
      } finally { loading = false; }
    }
    loader.current = load;
    load();
    const timer = setInterval(load, 2000);
    return () => { alive = false; clearInterval(timer); };
  }, [profile]);

  useEffect(() => {
    const t = setInterval(() => setTick(x => x + 1), 1000);
    return () => clearInterval(t);
  }, []);

  useEffect(() => {
    if (!toast) return;
    const t = setTimeout(() => setToast(''), 4500);
    return () => clearTimeout(t);
  }, [toast]);

  const controlIds = state
    ? [...new Set([state.profile_id, ...(view === 'favorites' ? state.favorites.filter(n => !n.missing).map(n => n.profile_id) : [])].filter(Boolean))].sort().join(',')
    : '';

  useEffect(() => {
    let alive = true, loading = false;
    async function load() {
      if (loading || !controlIds) return;
      loading = true;
      const entries = await Promise.all(controlIds.split(',').map(async id => {
        try { return [id, await api('/api/control?profile=' + encodeURIComponent(id))]; }
        catch (e) { return [id, {profile_id: id, groups: [], can_switch: false, reason: e.message}]; }
      }));
      if (alive) {
        setControls(Object.fromEntries(entries));
        setGroups(old => {
          const next = {...old};
          for (const [id, c] of entries) {
            const saved = old[id] || localStorage.getItem('clash-group:' + id);
            next[id] = c.groups.some(g => g.name === saved) ? saved : c.groups[0]?.name || '';
          }
          return next;
        });
      }
      loading = false;
    }
    controlLoader.current = load;
    load();
    const timer = setInterval(load, 10000);
    return () => { alive = false; clearInterval(timer); };
  }, [controlIds]);

  useEffect(() => {
    for (const j of state?.ping0_jobs || []) {
      const before = pingSeen.current.get(j.job_id);
      if (before && before !== j.status) {
        if (j.status === 'completed') notify(j.applied_to_current ? 'Ping0 结果已保存' : 'IP 已变，结果已存入原地址记录');
        if (j.status === 'waiting') notify('已打开浏览器，等待网页助手回填');
        if (['error', 'expired'].includes(j.status)) notify(j.error || '补测未完成，请重试');
      }
      pingSeen.current.set(j.job_id, j.status);
    }
  }, [state?.ping0_jobs, notify]);

  const operate = useCallback(async (path, body, message) => {
    const key = path + ':' + (body?.node_id || body?.profile_id || '');
    setPending(p => new Set([...p, key]));
    try {
      await api(path, body);
      if (message) notify(message);
      await refresh();
      return true;
    } catch (e) {
      notify(e.message);
      return false;
    } finally {
      setPending(p => { const next = new Set(p); next.delete(key); return next; });
    }
  }, [notify, refresh]);

  function canLeaveOrder() {
    if (view !== 'failover' || !editingOrder) return true;
    notify('请先保存主备顺序，或点「撤销」');
    return false;
  }

  const viewSource = id => {
    if (!canLeaveOrder()) return;
    setProfile(id); setView('lines'); setLinesExpanded(true);
    localStorage.setItem('line-view', 'lines');
    setQuery(''); setOthers(false); setModal(null);
  };
  const navigate = page => {
    if (page !== view && !canLeaveOrder()) return;
    setView(page); localStorage.setItem('line-view', page);
    setQuery(''); setModal(null);
  };

  const onFavorite = useCallback(n => operate('/api/favorite',
    {node_id: n.id, saved: !n.favorite}, n.favorite ? '已取消收藏' : '已加入收藏'), [operate]);
  const favoritePending = useCallback(id => pending.has('/api/favorite:' + id), [pending]);
  const onCheck = n => operate('/api/check', {profile_id: n.profile_id, node_id: n.id}, '已加入检测队列');
  const onLatency = n => operate('/api/latency', {profile_id: n.profile_id, node_id: n.id}, '已安排复测延迟');

  async function onAddFailover(n) {
    const key = 'failover:' + n.id;
    if (pending.has(key)) return;
    setPending(p => new Set([...p, key]));
    try {
      const preview = await api('/api/ai-failover', {action: 'preview', node_id: n.id});
      if (!preview?.revision) throw new Error(preview?.error || '暂不能加入 AI 主备');
      const saved = await api('/api/ai-failover', {action: 'append', node_id: n.id, revision: preview.revision});
      notify(saved.role === '主线' ? '已加入 AI 主备（主线），请再添加备用线路' : `已加入 AI 主备 · ${saved.role}`);
      await refreshFailover();
    } catch (e) {
      notify(e.message);
    } finally {
      setPending(p => { const next = new Set(p); next.delete(key); return next; });
    }
  }

  async function onPing(n, jobHint) {
    const j = jobHint || latestJob(state, n);
    const key = 'ping:' + n.id;
    if (pending.has(key)) return;
    setPending(p => new Set([...p, key]));
    try {
      const r = await api(j?.status === 'waiting' ? '/api/ping0/reopen' : '/api/ping0/open',
        j?.status === 'waiting' ? {job_id: j.job_id} : {profile_id: n.profile_id, node_id: n.id});
      pingSeen.current.set(r.job_id, r.status);
      notify(r.status === 'waiting' ? '已打开验证页' : '正在查询 Ping0');
      await refresh();
    } catch (e) {
      notify(e.message);
      return false;
    } finally {
      setPending(p => { const next = new Set(p); next.delete(key); return next; });
    }
  }

  function controlFor(n) {
    const c = controls[n.profile_id];
    const group = c?.groups?.find(g => g.name === groups[n.profile_id]);
    return {
      c, group,
      eligible: !error && c?.profile_id === n.profile_id && c.can_switch &&
        c.switchable_ids?.includes(n.id) && group?.members?.includes(n.name)
    };
  }

  async function onSwitch(n) {
    const {eligible, group} = controlFor(n);
    if (!eligible || switching) return;
    setSwitching(n.id);
    try {
      const r = await api('/api/switch', {profile_id: n.profile_id, node_id: n.id, group: group.name});
      if (!r.verified || !r.persisted) throw new Error('未能确认换用已保存');
      notify('已换用并保存：' + r.selected);
    } catch (e) {
      notify(e.message);
    } finally {
      await controlLoader.current?.();
      setSwitching(null);
    }
  }

  if (!state) {
    return <div className="production-loading">
      <img src="/logo.png" width="40" alt=""/>
      <h1>云鉴</h1>
      <p role="status">{error || '正在读取线路…'}</p>
      {error && <B variant="primary" onClick={refresh}>重试</B>}
    </div>;
  }

  const current = state.profiles.find(p => p.id === state.profile_id);
  const pool = view === 'favorites' ? state.favorites : state.nodes;
  const search = query.trim().toLowerCase();
  const matches = n => !search || `${n.name} ${n.latest?.ip || n.observed_ip || ''} ${n.profile_name || ''}`.toLowerCase().includes(search);
  const byId = new Map(state.nodes.map(n => [n.id, n]));
  const ranked = state.recommendations.items.filter(r => byId.has(r.id));
  const clashControl = controls[state.profile_id];
  const activeGroup = clashControl?.groups?.find(g => g.name === groups[state.profile_id]);
  const activeUsingNode = activeGroup ? state.nodes.find(n => n.name === activeGroup.selected) : null;
  const syncedIds = new Set(clashControl?.switchable_ids || []);
  const first = ranked.find(r => !r.needs_review && (!current?.current || (clashControl?.available && syncedIds.has(r.id))));
  const best = first?.id;
  const ordered = first && first !== ranked[0] ? [first, ...ranked.filter(r => r !== first)] : ranked;
  const ids = new Set(ranked.map(n => n.id));
  const recommended = ordered.filter(r => matches(byId.get(r.id))).map(r => ({...byId.get(r.id), recommendation: r}));
  const rest = state.nodes.filter(n => !ids.has(n.id) && matches(n));

  const favoriteGroups = new Map();
  const missingFavorites = [];
  if (view === 'favorites') {
    for (const node of [...state.favorites].reverse()) {
      if (!matches(node)) continue;
      if (node.missing) {
        missingFavorites.push(node);
        continue;
      }
      if (!favoriteGroups.has(node.profile_id)) favoriteGroups.set(node.profile_id, []);
      favoriteGroups.get(node.profile_id).push(node);
    }
  }
  const visibleGroups = [...favoriteGroups.values()].filter(nodes => nodes.length);
  const bestNote = !best && ranked.length > 0
    ? (ranked.every(r => r.needs_review) ? '待复查'
      : clashControl?.available ? '待 Clash 同步' : 'Clash 状态未确认')
    : '';

  const targets = pool.filter(canDetect);
  const conditions = state.settings.recommendation;
  const sourceGroups = new Map();
  for (const p of state.profiles) {
    const origin = p.origin || '其他来源';
    if (!sourceGroups.has(origin)) sourceGroups.set(origin, []);
    sourceGroups.get(origin).push(p);
  }

  const wholeList = view === 'lines';
  const batchProfiles = new Set(state.activity.batch_profiles || []);
  const requestedProfiles = wholeList ? [state.profile_id] : targets.map(n => n.profile_id);
  const batchPending = requestedProfiles.some(id => batchProfiles.has(id));
  const batchSyncing = batchPending && requestedProfiles.includes(state.activity.updating) && batchProfiles.has(state.activity.updating);

  async function checkScope() {
    if (enqueuing || batchPending || (!wholeList && !targets.length)) return;
    setEnqueuing(true);
    try {
      const reqGroups = wholeList
        ? [{profile_id: state.profile_id}]
        : Object.entries(targets.reduce((out, n) => { (out[n.profile_id] ??= []).push(n.id); return out; }, {}))
            .map(([profile_id, node_ids]) => ({profile_id, node_ids}));
      await api('/api/check-batch', {groups: reqGroups});
      notify('已安排同步与检测');
    } catch (e) { notify(e.message); }
    finally { await refresh(); setEnqueuing(false); }
  }

  const lineProps = (n, showSource = false) => {
    const {eligible, group, c} = controlFor(n);
    return {
      node: n, state,
      best: view === 'lines' && n.id === best,
      selected: eligible && group?.selected === n.name,
      canSwitch: eligible,
      clashUnsynced: c?.available && !c.switchable_ids?.includes(n.id),
      switching, showSource,
      qRow: qualityById.get(n.id),
      qualityData,
      cardMetrics,
      failoverRole: failoverRoleById.get(n.id),
      isInspected: modal?.kind === 'detail' && modal.id === n.id,
      onFavorite, onCheck, onLatency, onSwitch, onPing, onAddFailover,
      onOpenFailover: () => navigate('failover'),
      refresh,
      pingPending: pending.has('ping:' + n.id),
      failoverBusy: pending.has('failover:' + n.id),
      onDetail: (node, tab = 'history') => setModal({kind: 'detail', id: node.id, tab}),
      onMenu: node => setModal({kind: 'menu', id: node.id}),
    };
  };

  const regionNames = conditions.regions.map(id =>
    state.recommendations.regions.find(r => r.id === id)?.name || ({HK: '香港', TW: '台湾', JP: '日本', SG: '新加坡', US: '美国'}[id]) || id
  );
  const purityShort = conditions.max_risk === 100 ? '不限' : `≥${invertLimit(conditions.max_risk)}`;
  const prefShort = {stability: '稳定', purity: '纯净', balanced: '综合'}[conditions.preference] || '综合';
  const ruleChip = `${purityShort} · ${regionNames.length ? regionNames.join('/') : '全部'} · ${prefShort}`;
  const hasProfiles = state.profiles.length > 0;
  const onClickLines = () => {
    if (view === 'lines' && hasProfiles) {
      setLinesExpanded(v => !v);
      return;
    }
    navigate('lines');
    if (hasProfiles) setLinesExpanded(true);
  };

  return <div className="r-app production-app">
    <aside className="r-sidebar">
      <nav className="r-nav" aria-label="主导航">
        <B label="线路" variant="ghost" icon={Layers}
          className={view === 'lines' && hasProfiles ? 'r-nav-parent is-parent-active' : 'r-nav-parent'}
          aria-current={view === 'lines' && !hasProfiles ? 'page' : undefined}
          aria-expanded={hasProfiles ? linesExpanded : undefined}
          onClick={onClickLines}>
          <span>线路</span>
          {hasProfiles && <ChevronDown size={13} aria-hidden="true" className={'r-nav-chevron' + (linesExpanded ? ' is-open' : '')}/>}
        </B>

        {hasProfiles && linesExpanded && (
          <div className="r-nav-sub" role="group" aria-label="订阅">
            {[...sourceGroups].map(([client, profiles]) => (
              <section className="r-sub-group" key={client}>
                <div className="r-source-heading">{client}</div>
                <div className="r-sources">{profiles.map(p => (
                  <button key={p.id} type="button"
                    aria-current={view === 'lines' && p.id === state.profile_id ? 'page' : undefined}
                    className={view === 'lines' && p.id === state.profile_id ? 'is-active' : ''}
                    onClick={() => viewSource(p.id)}>
                    <span className="r-sub-dot" aria-hidden="true"/>
                    <span className="r-sub-name" title={p.name}>{p.name}</span>
                    <small>{p.node_count}</small>
                  </button>
                ))}</div>
              </section>
            ))}
          </div>
        )}

        <B label="收藏" variant="ghost" icon={Star} aria-current={view === 'favorites' ? 'page' : undefined} onClick={() => navigate('favorites')}>
          收藏<span className="r-nav-count">{state.favorites.length}</span>
        </B>
        <B label="监控" variant="ghost" icon={Activity} aria-current={view === 'quality' ? 'page' : undefined} onClick={() => navigate('quality')}>
          监控{state.settings.quality?.enabled && <span className="q-running" aria-label="已开启"/>}
        </B>
        <B label="AI 主备" variant="ghost" icon={GitBranch} aria-current={view === 'failover' ? 'page' : undefined} onClick={() => navigate('failover')}>AI 主备</B>
      </nav>

      <div className="production-source-manage">
        <Tasks state={state} error={error} receivedAt={receivedAt} tick={tick}
          onOpenLogs={() => setModal({kind: 'settings', tab: 'logs'})}/>
        <UpdateNotice update={state.app_update} open={() => setModal({kind: 'settings', tab: 'update'})}/>
        <div className="sidebar-links">
          <B variant="ghost" icon={Settings} onClick={() => setModal({kind: 'settings'})}>设置</B>
          <GitHubLink desktop={state.desktop}/>
        </div>
      </div>
    </aside>

    <div className="r-workspace">
      {view === 'failover' ? (
        <AIFailover days={days} setDays={setDays} onEditing={setEditingOrder} notify={notify}/>
      ) : view === 'quality' ? (
        <Quality days={days} setDays={setDays} refresh={refresh} notify={notify} enabled={state.settings.quality?.enabled}
          profiles={state.profiles} onFavorite={onFavorite} favoritePending={favoritePending}
          failoverRoleById={failoverRoleById} onFailoverChange={refreshFailover}/>
      ) : <>
        <header className="r-header">
          <h1>
            <strong title={view === 'favorites' ? '收藏' : current?.name}>{view === 'favorites' ? '收藏' : current?.name || '添加线路'}</strong>
            <span>{view === 'favorites' ? `${state.favorites.length} 条 · 近 7 天统计` : current ? `${state.nodes.length} 条` : ''}</span>
          </h1>
          <div className="r-header-tools">
            <div className="r-search">
              <TextInput label="搜索线路" isLabelHidden placeholder="搜索" value={query} onChange={setQuery} hasClear size="sm" startIcon={<Search size={14}/>}/>
            </div>
            <B variant="primary" icon={RefreshCw} isLoading={enqueuing}
              isDisabled={!!error || enqueuing || batchPending || (wholeList ? (!current || profile !== state.profile_id) : !targets.length)}
              onClick={checkScope}>
              {batchPending ? (batchSyncing ? '同步中' : '已排队') : '检测'}
            </B>
          </div>
        </header>

        <main className="r-main">
          {error && <div className="production-offline" role="alert"><WifiOff size={15}/><span>{error}</span><B onClick={refresh} variant="ghost">重试</B></div>}

          {!state.profiles.length && view === 'lines' ? (
            <div className="r-empty">
              <Folder size={26}/>
              <h2>添加线路</h2>
              <p>同步 Clash，或导入服务商链接。</p>
              <B variant="primary" icon={Plus} onClick={() => setModal({kind: 'settings'})}>添加列表</B>
            </div>
          ) : <>
            {view === 'lines' && (
              <div className="r-section-head">
                <div className="production-recommendation-head">
                  <h2>推荐 <span>{recommended.length}</span></h2>
                  <span className="cl-window-note" title="卡片指标与底部 28 格走势条均按近 7 天监控统计（每天 4 格，每格 6 小时）">近 7 天统计</span>
                  {bestNote && <span className="cl-status-tag warn">{bestNote}</span>}
                </div>
                <div className="cl-filter-chips">
                  {clashControl?.can_switch && clashControl.groups?.length > 1 && (
                    <span className="cl-group-chip" title={activeGroup?.selected ? `当前选线：${activeGroup.selected}` : '选择要换用线路的 Clash 分组'}>
                      <span className={`cl-dot ${activeGroup?.selected ? 'blue' : ''}`}/>
                      <span className="cl-group-label">换用组</span>
                      <select className="cl-group-select" aria-label="选择要更换线路的分组"
                        value={groups[state.profile_id] || ''} disabled={!!switching}
                        onChange={e => {
                          setGroups(g => ({...g, [state.profile_id]: e.target.value}));
                          localStorage.setItem('clash-group:' + state.profile_id, e.target.value);
                        }}>
                        {clashControl.groups.map(g => <option key={g.name}>{g.name}</option>)}
                      </select>
                      <button type="button" className="cl-group-refresh" aria-label="刷新分组" title="刷新分组"
                        onClick={() => controlLoader.current?.()}>
                        <RefreshCw size={12}/>
                      </button>
                    </span>
                  )}
                  <button type="button" className="cl-link-chip" aria-label="推荐设置" onClick={() => setModal({kind: 'filter'})}>
                    <SlidersHorizontal size={12}/><span>{ruleChip}</span>
                  </button>
                </div>
              </div>
            )}

            {view === 'favorites' ? (
              <div id="favorites-grid">
                {visibleGroups.map(nodes => (
                  <section className="production-favorite-source" key={nodes[0].profile_id}>
                    <header className="cl-fav-group-head">
                      <h2>
                        <span className="cl-fav-group-bar" aria-hidden="true"/>
                        <span className="cl-fav-group-name">{nodes[0].profile_name}</span>
                        {nodes[0].client && <span className="cl-fav-group-client">{nodes[0].client}</span>}
                      </h2>
                    </header>
                    <div className="r-grid">{nodes.map(n => <LineCard key={n.id} {...lineProps(n, false)}/>)}</div>
                  </section>
                ))}
                {missingFavorites.length > 0 && (
                  <section className="r-other">
                    <B variant="ghost" icon={missingFavsOpen ? ChevronDown : ChevronRight} aria-expanded={missingFavsOpen} onClick={() => setMissingFavsOpen(x => !x)}>
                      已失效线路 ({missingFavorites.length})
                    </B>
                    {missingFavsOpen && <div id="missing-favorites-grid" className="r-grid">{missingFavorites.map(n => <LineCard key={n.id} {...lineProps(n, false)}/>)}</div>}
                  </section>
                )}
              </div>
            ) : (
              <div id="candidates" className="r-grid">
                {recommended.map(n => <LineCard key={n.id} {...lineProps(n, false)}/>)}
              </div>
            )}

            {!(view === 'favorites' ? (visibleGroups.length || missingFavorites.length) : recommended.length) && (
              <div className="r-empty">
                <Search size={20}/>
                <h3>{view === 'favorites' ? '暂无匹配收藏' : '暂无推荐线路'}</h3>
                <p>{search ? '换个关键词试试，或清除搜索。' : view === 'favorites' ? '悬停线路卡片点星标即可收藏。' : state.recommendations.message}</p>
                {query && <B variant="secondary" onClick={() => setQuery('')}>清除搜索</B>}
              </div>
            )}

            {view === 'lines' && (
              <section className="r-other">
                <B variant="ghost" icon={others ? ChevronDown : ChevronRight} aria-expanded={others} onClick={() => setOthers(x => !x)}>
                  其他线路 ({rest.length})
                </B>
                {others && <div id="other-grid" className="r-grid">{rest.map(n => <LineCard key={n.id} {...lineProps(n, false)}/>)}</div>}
              </section>
            )}
          </>}
        </main>
      </>}
    </div>

    {modal?.kind === 'card-metrics' ? (
      <CardMetricsDialog metrics={cardMetrics} onChange={updateCardMetrics} onClose={() => setModal(null)}/>
    ) : (
      <Dialogs
        modal={modal} setModal={setModal} state={state} api={api} refresh={refresh}
        notify={notify} operate={operate} onCheck={onCheck} onPing={onPing}
        onLatency={onLatency} onFavorite={onFavorite} onSwitch={onSwitch}
        controlFor={controlFor} switching={switching} onViewSource={viewSource}
        qualityById={qualityById} qualityData={qualityData}
        onConfigureMetrics={() => setModal({kind: 'card-metrics'})}
        serviceError={error} receivedAt={receivedAt} tick={tick}
        onClearQueue={() => operate('/api/clear-queue', {}, '已清空排队，当前检测会完成')}
        clearQueuePending={pending.has('/api/clear-queue:')}
        blockUpdate={editingOrder || !!switching || pending.size > 0}
      />
    )}

    {toast && <div className="r-toast" role="status" id="toast">
      <Check size={14}/><span>{toast}</span>
      <IB label="关闭提示" icon={X} onClick={() => setToast('')}/>
    </div>}
  </div>;
}
