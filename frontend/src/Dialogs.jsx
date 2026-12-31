import React, {useEffect, useMemo, useState} from 'react';
import {Dialog} from '@astryxdesign/core/Dialog';
import {TextInput} from '@astryxdesign/core/TextInput';
import {Switch} from '@astryxdesign/core/Switch';
import {CheckboxInput} from '@astryxdesign/core/CheckboxInput';
import {X, Star, GitBranch, RefreshCw, CircleAlert, FolderOpen, Zap, ChevronDown, LayoutGrid} from 'lucide-react';
import {B, IB, fmt, grade, ClaudeScore, PingFeedback, purityFromRisk, purityHint, purityTiers, pingHint, invertLimit, parseNodeName, RegionBadge} from './shared.jsx';
import {Trend, TrendLegend} from './QualityTrend.jsx';
import {useFailoverEntry} from './useFailoverEntry.js';
import {AppUpdatePanel} from './AppUpdate.jsx';
import {TasksPanel} from './Tasks.jsx';
import './dialogs.css';

const preferred = [['HK', '香港'], ['TW', '台湾'], ['JP', '日本'], ['SG', '新加坡'], ['US', '美国']];
const settingsTabs = [['sources', '线路'], ['general', '常规'], ['logs', '记录'], ['update', '更新']];
const startupOptions = [
  ['off', '不开机自启'],
  ['window', '开机显示主窗口'],
  ['tray', '开机收进托盘'],
];
const detailTabs = [['history', '概览与历史'], ['risk', '换算说明']];
const defaultPurity = 70;
const profileName = (state, id) => state?.profiles?.find(p => p.id === id)?.name || '已移除列表';

function Diagnosis({record}) {
  if (!record || record.status !== 'error') return null;
  const d = record.diagnosis;
  return <div className="production-error" role="status">
    <CircleAlert size={15}/>
    <div>
      <strong>{d?.message || record.error || '本次检测未完成'}</strong>
      {(d?.detail || d?.evidence?.length || d?.suggestion) && <details>
        <summary>诊断证据</summary>
        {d.detail && <p>{d.detail}</p>}
        {d.evidence?.length > 0 && <ul>{d.evidence.map((e, i) => <li key={i}>{e}</li>)}</ul>}
        {d.suggestion && <p>{d.suggestion}</p>}
      </details>}
    </div>
  </div>;
}

export default function Dialogs({
  modal, setModal, state, api, refresh, notify, operate,
  onCheck, onPing, onLatency, onFavorite, onSwitch, controlFor, switching, onViewSource,
  qualityById, qualityData, onConfigureMetrics, blockUpdate,
  serviceError, receivedAt, tick, onClearQueue, clearQueuePending
}) {
  const [busy, setBusy] = useState('');
  const [error, setError] = useState('');
  const [preference, setPreference] = useState('balanced');
  const [minPurity, setMinPurity] = useState(defaultPurity);
  const [regions, setRegions] = useState([]);
  const [settingsTab, setSettingsTab] = useState('sources');
  const [startupMode, setStartupMode] = useState(null);
  const [startupDraft, setStartupDraft] = useState(null);
  const [startupError, setStartupError] = useState('');
  const [enabledDraft, setEnabledDraft] = useState(null);
  const profiles = state?.profiles || [];
  const enabled = profiles.filter(p => enabledDraft ? enabledDraft.includes(p.id) : p.enabled).map(p => p.id);
  const [automatic, setAutomatic] = useState(false);
  const [name, setName] = useState('');
  const [url, setUrl] = useState('');
  const [removeId, setRemoveId] = useState(null);
  const [directory, setDirectory] = useState('');
  const [tab, setTab] = useState('history');
  const [history, setHistory] = useState([]);
  const [pingHistory, setPingHistory] = useState([]);
  const [historyError, setHistoryError] = useState('');
  const [historyLoading, setHistoryLoading] = useState(false);
  const [retry, setRetry] = useState(0);
  const [detailState, setDetailState] = useState(null);
  const [nodeQuality, setNodeQuality] = useState(null);

  const allNodes = useMemo(() =>
    [...new Map([...(state?.favorites || []), ...(state?.nodes || [])].map(n => [n.id, n])).values()],
    [state?.nodes, state?.favorites]
  );
  const baseNode = allNodes.find(n => n.id === modal?.id);
  const node = modal?.id && detailState?.node?.id === modal.id ? {...baseNode, ...detailState.node} : baseNode;
  const profileGroups = [...new Set((state?.profiles || []).map(p => p.origin || '其他来源'))];
  const choices = useMemo(() => {
    const map = new Map(preferred.map(([id, label]) => [id, {id, name: label}]));
    for (const r of state?.recommendations?.regions || []) if (!map.has(r.id)) map.set(r.id, r);
    for (const id of regions) if (!map.has(id)) map.set(id, {id, name: id});
    return [...map.values()];
  }, [state?.recommendations?.regions, regions]);

  const queued = Boolean(node && ((state?.activity?.queued || []).includes(node.id) || state?.activity?.active_id === node.id));
  const pingJob = (detailState?.jobs || state?.ping0_jobs || []).filter(j => j.node_id === modal?.id && j.ip === node?.latest?.ip).at(-1);

  useEffect(() => {
    if (!modal) return;
    setError(''); setBusy(''); setDetailState(null); setRemoveId(null);
    setPreference(state?.settings?.recommendation?.preference || 'balanced');
    setMinPurity(invertLimit(state?.settings?.recommendation?.max_risk ?? 30));
    setRegions(state?.settings?.recommendation?.regions || []);
    setStartupMode(null); setStartupDraft(null); setStartupError('');
    const mappedTab = (modal.tab === 'plan' || modal.tab === 'startup') ? 'general' : modal.tab;
    setSettingsTab(modal.kind === 'settings' && ['update', 'logs', 'general', 'sources'].includes(mappedTab) ? mappedTab : 'sources'); setEnabledDraft(null);
    setAutomatic(!state?.settings?.paused);
    setTab(modal.tab || 'history');
    if (modal.kind === 'detail') { setHistory([]); setPingHistory([]); setHistoryError(''); setNodeQuality(null); }
  }, [modal?.kind, modal?.id, modal?.tab]);

  // 右侧检查器 Esc 快捷关闭
  useEffect(() => {
    if (modal?.kind !== 'detail') return;
    const onKey = e => { if (e.key === 'Escape' && !busy) setModal(null); };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [modal?.kind, busy, setModal]);

  useEffect(() => {
    if (modal?.kind !== 'settings' || settingsTab !== 'general' || startupMode !== null) return;
    let active = true;
    setStartupError('');
    api('/api/startup', {action: 'read'}).then(({mode}) => {
      if (active) { setStartupMode(mode); setStartupDraft(mode); }
    }).catch(e => { if (active) setStartupError(e.message); });
    return () => { active = false; };
  }, [modal?.kind, settingsTab, startupMode, api]);

  useEffect(() => {
    if (modal?.kind !== 'detail' || !modal.id) return;
    let alive = true, running = false;
    const id = modal.id, prof = baseNode?.profile_id;
    const load = async (initial = false) => {
      if (running) return;
      running = true;
      if (initial) setHistoryLoading(true);
      try {
        const [records, supplements, sourceState, qDetail] = await Promise.all([
          api('/api/history?node=' + encodeURIComponent(id)),
          api('/api/ping0/history?node=' + encodeURIComponent(id)),
          prof ? api('/api/state?profile=' + encodeURIComponent(prof)) : Promise.resolve(null),
          api('/api/quality?days=7&node=' + encodeURIComponent(id)).catch(() => null),
        ]);
        if (alive) {
          setHistory(records);
          setPingHistory(supplements);
          setHistoryError('');
          if (sourceState) setDetailState({node: sourceState.nodes.find(n => n.id === id), jobs: sourceState.ping0_jobs});
          if (qDetail) setNodeQuality(qDetail);
        }
      } catch (e) {
        if (alive) setHistoryError(e.message || '记录暂时无法读取');
      } finally {
        running = false;
        if (alive) setHistoryLoading(false);
      }
    };
    load(true);
    const timer = setInterval(() => load(), 2000);
    return () => { alive = false; clearInterval(timer); };
  }, [modal?.kind, modal?.id, baseNode?.profile_id, retry]);

  async function task(key, callback) {
    if (busy) return false;
    setBusy(key); setError('');
    try { return await callback(); }
    catch (e) { setError(e.message || '操作未完成，请重试'); return false; }
    finally { setBusy(''); }
  }
  async function post(path, body, message) {
    await api(path, body);
    await refresh();
    if (message) notify(message);
  }
  async function monitor(focus) {
    const plan = state.settings.quality;
    const rest = ids => ids.filter(id => id !== node.id);
    const quality = {...plan, nodes: rest(plan.nodes), exclude: rest(plan.exclude)};
    if (focus) quality.nodes.push(node.id);
    else quality.exclude.push(node.id);
    await task('monitor', async () => {
      await post('/api/settings', {quality}, focus ? (plan.enabled ? '已加入重点监控' : '已加入重点，请到监控开启') : '已移出监控');
      setModal(null);
    });
  }
  async function saveFilter() {
    const value = Number(minPurity);
    if (minPurity === '' || !Number.isFinite(value) || value < 0 || value > 100) {
      setError('最低纯净度需在 0–100 之间');
      return;
    }
    const original = state.settings.recommendation.max_risk;
    const maxRisk = value === invertLimit(original) ? original : invertLimit(value);
    await task('save', async () => {
      await post('/api/settings', {recommendation: {max_risk: maxRisk, regions, preference}}, '推荐条件已保存');
      setModal(null);
    });
  }
  async function saveSettings() {
    await task('save', async () => {
      if (startupChanged) {
        const {mode} = await api('/api/startup', {action: 'save', mode: startupDraft});
        setStartupMode(mode);
        notify('启动设置已保存');
      }
      if (!savePlanOnClose) { setModal(null); return; }
      if (!automatic) {
        await api('/api/settings', {paused: true});
        try { await api('/api/enable', {ids: enabled}); }
        catch (e) { await refresh(); throw new Error('自动检测已暂停，列表未保存：' + e.message); }
      } else {
        await api('/api/enable', {ids: enabled});
        try { await api('/api/settings', {paused: false}); }
        catch (e) { await refresh(); throw new Error('列表已保存，自动开关未保存：' + e.message); }
      }
      await refresh();
      notify('检测计划已保存');
      setModal(null);
    });
  }
  async function discover(custom = false) {
    if (custom && !directory.trim()) { setError('请填写配置目录路径'); return; }
    await task('discover', async () => {
      const result = await api('/api/discover', custom ? {directory: directory.trim()} : {});
      await refresh();
      notify(`已同步 ${result.count} 个列表${result.removed ? `，移除 ${result.removed} 个` : ''}`);
    });
  }
  async function addUrl(e) {
    e.preventDefault();
    if (!url.trim()) return;
    await task('add', async () => {
      await post('/api/add', {name: name.trim(), url: url.trim()}, '列表已添加');
      setUrl(''); setName('');
    });
  }
  async function addFile(e) {
    const file = e.target.files?.[0];
    e.target.value = '';
    if (!file) return;
    if (file.size > 8 * 1024 * 1024) { setError('文件超过 8 MB'); return; }
    await task('file', async () => {
      await post('/api/add', {name: name.trim() || file.name, text: await file.text()}, '文件已导入');
      setName('');
    });
  }

  const action = (key, callback) => task(key, async () => {
    const result = await callback(node, key === 'ping' ? pingJob : undefined);
    if (result !== false) setRetry(x => x + 1);
    return result;
  });

  const unavailable = !node || node.missing || Boolean(node.unsupported);
  const entry = useFailoverEntry(modal?.kind === 'menu' && !unavailable ? node.id : null, notify);
  const latest = node?.latest;
  const reason = node?.last_attempt;
  const latestPing = latest?.ping0_latest;
  const purity = purityFromRisk(latest?.score);
  const hasScore = purity !== null;
  const changedIP = node?.rating_state === 'ip_changed';
  const pingScore = !changedIP && latestPing?.status === 'ok' && latestPing.ip === latest?.ip ? purityFromRisk(latestPing.score) : null;
  const connectivity = node?.latency?.connectivity || reason?.connectivity;
  const ratingNote = {review: '待复查', score_pending: '评分待更新', ip_changed: '新 IP 待评分', connection_failed: '连接未确认', unrated: '未检测'}[node?.rating_state];

  // 右侧滑出式检查器抽屉（线路详情）
  if (modal?.kind === 'detail') {
    const ctrl = node && controlFor ? controlFor(node) : null;
    const isUsing = Boolean(ctrl?.eligible && ctrl.group?.selected === node?.name);
    const canSwitch = Boolean(ctrl?.eligible);
    const {cc, title: cleanTitle} = parseNodeName(node?.name);
    const qRow = nodeQuality?.rows?.[0] || (node ? qualityById?.get(node.id) : null);
    const qStats = qRow?.stats;
    const qRating = qRow?.rating;
    const qTrendData = nodeQuality || qualityData;
    const hasTrend = Boolean(qStats && qTrendData && (qRow?.minutes || qStats.samples > 0 || qStats.last));
    const avgLatency = qStats?.mean != null
      ? `${Math.round(qStats.mean)} ms`
      : connectivity?.status === 'ok' ? `${connectivity.delay_ms} ms` : '—';
    const claudeText = reason?.claude_trust?.status === 'ok'
      ? (reason.claude_trust.score === 0 ? '受限' : reason.claude_trust.score) : '—';
    const trendSummary = qStats ? [
      qStats.samples != null ? `采样 ${qStats.samples} 次` : '',
      qStats.peak_rate != null ? `晚间 ${qStats.peak_rate}%` : '',
      qStats.outages != null ? `断线 ${qStats.outages} 次` : '',
      qStats.comparisons > 0 ? `IP 变 ${qStats.changes} 次` : '',
    ].filter(Boolean).join(' · ') : '';

    return <>
      <div className="cl-inspector-backdrop" onClick={() => !busy && setModal(null)}/>
      <aside className="cl-inspector" role="dialog" aria-modal="true" aria-labelledby="inspector-title">
        <div className="cl-insp-head">
          <div style={{minWidth: 0}}>
            <div className="cl-insp-title-row">
              <RegionBadge cc={cc}/>
              <h2 id="inspector-title">{cleanTitle || '线路详情'}</h2>
            </div>
            {node && <div className="cl-insp-sub">
              {[
                node.profile_name || profileName(state, node.profile_id),
                node.observed_ip || latest?.ip || '未取得 IP',
                latest ? `上次 ${fmt(latest.checked_at)}` : '',
              ].filter(Boolean).join(' · ')}
            </div>}
          </div>
          <IB label="关闭" icon={X} isDisabled={!!busy} onClick={() => setModal(null)}/>
        </div>

        {node && <div className="cl-insp-bar">
          <div className="q-segment" role="tablist" aria-label="线路详情">
            {detailTabs.map(([id, label]) => (
              <button key={id} type="button" role="tab" aria-pressed={tab === id} aria-selected={tab === id} onClick={() => setTab(id)}>{label}</button>
            ))}
          </div>
          <IB icon={Star} label={node.favorite ? '取消收藏' : '收藏'} aria-pressed={!!node.favorite}
            className={node.favorite ? 'is-favorite' : ''} isDisabled={!!busy}
            onClick={() => action('favorite', onFavorite)}/>
        </div>}

        <div className="cl-insp-body">
          {error && <div className="production-error" role="alert"><CircleAlert size={15}/><span>{error}</span></div>}
          {!node ? <p className="r-note">这条线路已不在当前列表。</p> : <>
            {tab === 'history' && <>
              <div className="cl-mini-grid">
                <div className="cl-mini-stat">
                  <small>综合</small>
                  <strong>{qRating?.overall ?? '—'}</strong>
                </div>
                <div className="cl-mini-stat" title={purityHint}>
                  <small>纯净度</small>
                  <strong>{changedIP ? '待评' : hasScore ? purity : '—'}</strong>
                </div>
                <div className="cl-mini-stat">
                  <small>监控质量</small>
                  <strong>{qStats?.score ?? '—'}</strong>
                </div>
                <div className="cl-mini-stat">
                  <small>7 天连通</small>
                  <strong>{qStats?.rate != null ? `${qStats.rate}%` : '—'}</strong>
                </div>
                <div className="cl-mini-stat">
                  <small>平均延迟</small>
                  <strong>{avgLatency}</strong>
                </div>
                <div className="cl-mini-stat">
                  <small>延迟波动</small>
                  <strong>{qStats?.jitter != null ? `±${Math.round(qStats.jitter)} ms` : '—'}</strong>
                </div>
                <div className="cl-mini-stat">
                  <small>Claude</small>
                  <strong style={{color: reason?.claude_trust?.score === 0 ? 'var(--bad)' : undefined}}>
                    {claudeText}
                  </strong>
                </div>
                <div className="cl-mini-stat">
                  <small>Ping0</small>
                  <strong>{pingScore ?? '—'}</strong>
                </div>
                <div className="cl-mini-stat">
                  <small>下载速度</small>
                  <strong>{qStats?.speed_median != null ? `${qStats.speed_median} Mbps` : '—'}</strong>
                </div>
              </div>

              {hasTrend && (
                <section className="cl-insp-trend-box" aria-label="近 7 天连通走势">
                  <div className="cl-insp-trend-head">
                    <h3>近 7 天连通走势</h3>
                    {trendSummary && <span>{trendSummary}</span>}
                  </div>
                  <Trend stats={qStats} days={7} data={qTrendData} showDates/>
                  <TrendLegend days={7}/>
                </section>
              )}

              {ratingNote && <p className="r-note" style={{marginTop: 0}}>{ratingNote}</p>}

              <Diagnosis record={reason}/>
              {node.latency?.status === 'error' && node.latency.checked_at !== reason?.checked_at && <Diagnosis record={node.latency}/>}

              {pingJob?.status === 'waiting' && <PingFeedback key={pingJob.job_id} job={pingJob} onSaved={() => setRetry(x => x + 1)}/>}
              {pingJob && pingJob.status !== 'waiting' && (
                <div className={`production-job ${['error', 'expired'].includes(pingJob.status) ? 'production-error' : ''}`} role="status">
                  {({checking: '正在查询 Ping0…', completed: pingJob.applied_to_current ? 'Ping0 结果已保存' : 'IP 已变，已存入原地址记录'})[pingJob.status] || pingJob.error || pingJob.message}
                </div>
              )}

              <div className="production-history">
                <h3>检测历史</h3>
                {historyError && <div className="production-error" role="alert"><span>{historyError}</span><B variant="ghost" onClick={() => setRetry(x => x + 1)}>重试</B></div>}
                {historyLoading && !history.length && <p className="r-note">读取中…</p>}
                {!historyLoading && !historyError && !history.length && <p className="r-note">暂无历史记录。</p>}
                {history.map((r, i) => {
                  const pastPurity = r.status === 'ok' ? purityFromRisk(r.score) : null;
                  return <article className="production-history-record" key={`${r.checked_at}-${i}`}>
                    <header>
                      <span>{fmt(r.checked_at)}</span>
                      {pastPurity !== null && <strong title={`IPPure 风险 ${r.score}`}>纯净度 {pastPurity}</strong>}
                    </header>
                    {r.status === 'ok' ? <p>{r.ip}{pastPurity !== null && ` · ${grade(pastPurity).label}`}{r.connectivity?.status === 'ok' ? ` · ${r.connectivity.delay_ms}ms` : ''}</p> : <Diagnosis record={r}/>}
                    {r.claude_trust && <ClaudeScore result={r.claude_trust}/>}
                    {r.previous_ip && <p style={{color: 'var(--warn)'}}>IP 变：{r.previous_ip} → {r.observed_ip || r.ip}</p>}
                  </article>;
                })}
                {pingHistory.length > 0 && <>
                  <h3>Ping0 补测记录</h3>
                  {pingHistory.map((r, i) => (
                    <article className="production-history-record" key={`${r.checked_at}-${i}`}>
                      <header><span>{fmt(r.checked_at)}</span><strong title={pingHint(r.score)}>参考分 {purityFromRisk(r.score) ?? '—'}</strong></header>
                      <p>{r.ip} · {r.label}</p>
                    </article>
                  ))}
                </>}
              </div>
            </>}

            {tab === 'risk' && (() => {
              const b = qStats?.breakdown;
              const qualityParts = [
                ['availability', '连通表现', '40'],
                ['jitter', '延迟波动', '20'],
                ['ip', 'IP 稳定', '20'],
                ['latency', '平均延迟', '10'],
                ['outages', '断线', '10'],
              ];
              return <div className="r-risk-help">
                <section className="cl-help-card">
                  <h3>近 7 天连通率</h3>
                  <p>独立引擎按周期依次访问 Cloudflare 与 Google <code>generate_204</code>（超时 5 秒）：一次直通记为绿格，重试或备用站连通记为黄格；本机断网等未确认样本与恢复探针不计入分母。</p>
                  <p className="cl-formula-eq">连通率 = 连通次数（绿 + 黄）÷ 常规有效采样总次数 × 100%</p>
                  {qStats?.samples > 0 ? (
                    <p className="cl-formula-live">
                      本线：{qStats.passed} ÷ {qStats.samples} = <strong>{qStats.rate}%</strong>
                      <span>（直通 {qStats.first_passed} · 重试 {qStats.retry_passed}）</span>
                    </p>
                  ) : (
                    <p className="cl-formula-live"><span>暂无足够的近 7 天常规采样。</span></p>
                  )}
                </section>

                <section className="cl-help-card">
                  <h3>监控质量分（近 7 天，0–100）</h3>
                  <p>权重：连通表现 40（重试按 {qStats?.retry_credit ?? 0.7} 折算）· 延迟波动 20 · IP 稳定 20 · 平均延迟 10 · 断线 10；有测速记录时测速占 10%，且最终不超过连通率上限。至少 6 次采样且跨满 30 分钟后出分。</p>
                  {b?.parts ? (
                    <div className="cl-formula-list">
                      {qualityParts.map(([id, label, full]) => {
                        const part = b.parts[id];
                        return <div className="cl-formula-row" key={id}>
                          <span>{label}</span>
                          <strong>{part ? `${Number(part[0].toFixed(2))} / ${part[1]}` : `— / ${full}`}</strong>
                        </div>;
                      })}
                      {b.speed_score != null && (
                        <div className="cl-formula-row">
                          <span>下载速度分（10%）</span>
                          <strong>{Number(b.speed_score.toFixed(1))} / 100</strong>
                        </div>
                      )}
                      <div className="cl-formula-row is-total">
                        <span>质量分（上限 {b.cap}）</span>
                        <strong>{qStats.score} 分</strong>
                      </div>
                    </div>
                  ) : (
                    <p className="cl-formula-live"><span>当前采样不足，暂未生成质量分。</span></p>
                  )}
                </section>

                <section className="cl-help-card">
                  <h3>综合分（0–100）</h3>
                  <p className="cl-formula-eq">综合分 = (纯净度 × 2 + 监控质量) ÷ 3 × 连通率</p>
                  {qRating?.overall != null && qStats?.score != null && (
                    <p className="cl-formula-live">
                      本线：({qRating.purity} × 2 + {qStats.score}) ÷ 3 × {qStats.rate}% ≈ <strong>{qRating.overall} 分</strong>
                    </p>
                  )}
                </section>

                <section className="cl-help-card">
                  <h3>纯净度与分级（0–100）</h3>
                  <p>纯净度 = 100 − IPPure 风险分。
                    {hasScore && <strong className="purity-example">100 − {latest.score} = {purity} 分</strong>}
                  </p>
                  <div className="production-tiers">{purityTiers.map(({min, label}, index) => (
                    <React.Fragment key={min}>
                      <span>{min} ≤ 纯净度 {index === 0 ? '≤ 100' : `< ${purityTiers[index - 1].min}`}</span>
                      <strong>{label}</strong>
                    </React.Fragment>
                  ))}</div>
                </section>

                <details className="cl-disclosure">
                  <summary><span>Ping0 与 Claude 说明</span><ChevronDown size={14}/></summary>
                  <p>Ping0 参考分 = 100 − 网页风险百分数；Claude 信用来自 Net.Coffee。两项均仅作参考，不参与综合排名。</p>
                </details>
              </div>;
            })()}
          </>}
        </div>

        {node && <div className="cl-insp-foot">
          <IB label="重新检测" icon={RefreshCw} variant="secondary" isDisabled={!!busy || unavailable || queued} isLoading={busy === 'check'} onClick={() => action('check', onCheck)}/>
          <IB label="复测延迟" icon={Zap} variant="secondary" isDisabled={!!busy || unavailable || queued} onClick={() => action('latency', onLatency)}/>
          <B variant="secondary" isDisabled={!!busy || unavailable || !hasScore || changedIP || pingJob?.status === 'checking'} isLoading={busy === 'ping'} onClick={() => action('ping', onPing)}>
            {pingJob?.status === 'waiting' ? '去验证' : pingJob?.status === 'checking' ? '补测中' : 'Ping0 补测'}
          </B>
          {onConfigureMetrics && (
            <IB label="自定义卡片指标" title="自定义卡片指标" icon={LayoutGrid} variant="secondary"
              isDisabled={!!busy} onClick={() => onConfigureMetrics()}/>
          )}
          <span className="cl-spacer"/>
          {isUsing ? <span className="cl-status-tag using"><span className="cl-dot blue"/>使用中</span> : (
            <B variant="primary" isDisabled={!canSwitch || !!switching || unavailable} isLoading={switching === node.id} onClick={() => onSwitch?.(node)}>换用</B>
          )}
        </div>}
      </aside>
    </>;
  }

  const planOpen = modal?.kind === 'settings' && settingsTab === 'general';
  const savePlanOnClose = modal?.kind === 'settings' && (planOpen || automatic !== !state?.settings?.paused ||
    profiles.some(p => Boolean(p.enabled) !== enabled.includes(p.id)));
  const startupChanged = modal?.kind === 'settings' && startupMode !== null && startupDraft !== startupMode;
  const needsSave = savePlanOnClose || startupChanged;
  const title = {filter: '推荐条件', settings: '设置'}[modal?.kind] || node?.name || '操作';

  return <Dialog isOpen={!!modal} onOpenChange={open => !open && !busy && setModal(null)} padding={0}
    width={modal?.kind === 'menu' ? 300 : modal?.kind === 'settings' ? 580 : 520}
    className="r-dialog production-dialog" aria-labelledby="production-dialog-title">
    <div className="r-dialog-head">
      <h2 id="production-dialog-title">{title}</h2>
      <IB label="关闭" icon={X} isDisabled={!!busy} onClick={() => setModal(null)}/>
    </div>

    {modal?.kind === 'settings' && <div className="production-settings-tabs" role="tablist" aria-label="设置">
      {settingsTabs.map(([id, label], index) => (
        <button key={id} type="button" role="tab" id={`settings-tab-${id}`}
          aria-selected={settingsTab === id} aria-controls={`settings-panel-${id}`}
          tabIndex={settingsTab === id ? 0 : -1} disabled={!!busy}
          onClick={() => { setSettingsTab(id); setRemoveId(null); setError(''); }}
          onKeyDown={e => {
            const count = settingsTabs.length;
            const next = {ArrowLeft: (index + count - 1) % count, ArrowRight: (index + 1) % count, Home: 0, End: count - 1}[e.key];
            if (next === undefined) return;
            e.preventDefault();
            const btn = e.currentTarget.parentElement.children[next];
            btn.focus(); btn.click();
          }}>{label}</button>
      ))}
    </div>}

    <div className="r-dialog-body">
      {error && <div className="production-error" role="alert"><CircleAlert size={15}/><span>{error}</span></div>}

      {modal?.kind === 'filter' && <>
        <div className="r-setting-label">
          <h3>排序偏好</h3>
          <div className="q-segment">
            {[['balanced', '综合'], ['purity', '纯净'], ['stability', '稳定']].map(([key, label]) => (
              <button key={key} type="button" aria-pressed={preference === key} disabled={!!busy} onClick={() => setPreference(key)}>{label}</button>
            ))}
          </div>
        </div>
        <div className="r-setting-label"><label htmlFor="production-risk">最低纯净度</label><span>0–100，越高越严格</span></div>
        <div className="production-risk-input">
          <input id="production-risk" type="number" min="0" max="100" step="any" value={minPurity} onChange={e => setMinPurity(e.target.value)} disabled={!!busy}/>
          <span>/ 100</span>
        </div>
        <div className="r-presets">{[90, 70, 50, 0].map(n => {
          const active = minPurity !== '' && Number(minPurity) === n;
          return <B key={n} variant={active ? 'primary' : 'secondary'} aria-pressed={active} isDisabled={!!busy} onClick={() => setMinPurity(n)}>{n === 0 ? '不限' : `${n} 分`}</B>;
        })}</div>
        <div className="r-setting-label"><h3>地区</h3><B variant="ghost" isDisabled={!!busy} onClick={() => setRegions([])}>清空</B></div>
        <div className="r-regions">{choices.map(r => (
          <CheckboxInput key={r.id} label={r.name} isDisabled={!!busy} value={regions.includes(r.id)}
            onChange={checked => setRegions(xs => checked ? [...xs, r.id] : xs.filter(x => x !== r.id))}/>
        ))}</div>
        <p className="r-note">不选即不限地区。仅影响推荐，不隐藏收藏。</p>
      </>}

      {modal?.kind === 'settings' && <div role="tabpanel" id="settings-panel-logs" aria-labelledby="settings-tab-logs" hidden={settingsTab !== 'logs'}>
        {settingsTab === 'logs' && <TasksPanel
          state={state} error={serviceError} receivedAt={receivedAt} tick={tick}
          refresh={refresh} onClear={onClearQueue} pendingRequest={clearQueuePending}
          onViewSource={id => { setModal(null); onViewSource?.(id); }}
          onClose={() => setModal(null)}/>}
      </div>}

      {modal?.kind === 'settings' && <div role="tabpanel" id="settings-panel-update" aria-labelledby="settings-tab-update" hidden={settingsTab !== 'update'}>
        {settingsTab === 'update' && <AppUpdatePanel state={state} refresh={refresh} unsaved={needsSave || blockUpdate}/>}
      </div>}

      {modal?.kind === 'settings' && <div role="tabpanel" id="settings-panel-general" aria-labelledby="settings-tab-general" hidden={settingsTab !== 'general'}>
        <div className="r-setting-label">
          <Switch label="24 小时自动检测" isDisabled={!!busy} value={automatic} onChange={setAutomatic}/>
          <span>{automatic ? (enabled.length ? `${enabled.length} 个列表` : '未选列表') : '已暂停'}</span>
        </div>
        <div className="r-plan-sources">{profileGroups.map(group => (
          <section className="production-source-group" key={group}>
            <h3>{group}</h3>
            {(state?.profiles || []).filter(p => (p.origin || '其他来源') === group).map(p => (
              <div className="r-plan-source" key={p.id}>
                <CheckboxInput label={p.name || '未命名列表'} isDisabled={!!busy} value={enabled.includes(p.id)}
                  onChange={checked => setEnabledDraft(checked ? [...enabled, p.id] : enabled.filter(id => id !== p.id))}/>
                <span>{p.node_count} 条</span>
              </div>
            ))}
          </section>
        ))}</div>
        {automatic && !enabled.length && <div className="production-error"><CircleAlert size={15}/><span>请至少勾选一个列表。</span></div>}
        <div className="production-advanced">
          {startupError ? <p className="production-error" role="alert">{startupError}</p> :
            startupMode === null ? <p className="r-note">读取启动设置中…</p> :
            <fieldset className="startup-options" disabled={!!busy}>
              <legend>登录 Windows 后</legend>
              {startupOptions.map(([value, label]) => (
                <label key={value}>
                  <input type="radio" name="startup" value={value} checked={startupDraft === value} onChange={() => setStartupDraft(value)}/>
                  <span>{label}</span>
                </label>
              ))}
            </fieldset>}
        </div>
        <details className="production-advanced">
          <summary>Ping0 网页助手</summary>
          <p className="r-note">验证后自动回填分数。</p>
          <div style={{marginTop: 8}}><B variant="secondary" icon={FolderOpen} isDisabled={!!busy} onClick={() => task('extension', () => post('/api/extension-folder', {}))}>打开扩展目录</B></div>
        </details>
      </div>}

      {modal?.kind === 'settings' && <div role="tabpanel" id="settings-panel-sources" aria-labelledby="settings-tab-sources" hidden={settingsTab !== 'sources'}>
        <div className="production-source-toolbar">
          <span className="r-note" style={{margin: 0}}>读取 Clash 订阅，不修改原配置</span>
          <B variant="secondary" icon={RefreshCw} isDisabled={!!busy} isLoading={busy === 'discover'} onClick={() => discover()}>同步列表</B>
        </div>
        {profileGroups.map(group => (
          <section className="production-source-group" key={group}>
            <h3>{group}</h3>
            {(state?.profiles || []).filter(p => (p.origin || '其他来源') === group).map(p => (
              <div className="production-source-row" key={p.id}>
                <div>
                  <strong>{p.name || '未命名列表'}</strong>
                  <span>{p.node_count} 条{p.current ? ' · Clash 当前' : ''}{p.enabled ? ' · 自动' : ' · 手动'}</span>
                  {p.link_note && <span>{p.link_note}</span>}
                  {p.error && <span className="production-source-error">{p.error}</span>}
                </div>
                {removeId === p.id ? (
                  <div style={{display: 'flex', gap: 6, alignItems: 'center'}}>
                    <B variant="ghost" isDisabled={!!busy} onClick={() => setRemoveId(null)}>取消</B>
                    <B variant="secondary" isDisabled={!!busy} onClick={() => task('remove', async () => {
                      await api('/api/remove-profile', {profile_id: p.id}); setRemoveId(null); await refresh(); notify('已从云鉴移除');
                    })}>确认移除</B>
                  </div>
                ) : (
                  <B variant="ghost" isDisabled={!!busy} aria-label={'从云鉴移除 ' + p.name} onClick={() => setRemoveId(p.id)}>移除</B>
                )}
              </div>
            ))}
          </section>
        ))}
        <details className="production-advanced" open={!state?.profiles?.length}>
          <summary>添加链接或 YAML</summary>
          <form className="production-form" onSubmit={addUrl}>
            <TextInput label="名称（可选）" value={name} onChange={setName} placeholder="自动识别" maxLength={120} isDisabled={!!busy}/>
            <TextInput label="订阅链接" type="url" value={url} onChange={setUrl} placeholder="https://..." autoComplete="off" spellCheck={false} isDisabled={!!busy}/>
            <div className="production-form-actions">
              <label className="production-file">导入 YAML<input type="file" accept=".yaml,.yml" onChange={addFile} disabled={!!busy} aria-label="导入 YAML 文件"/></label>
              <B variant="primary" type="submit" isDisabled={!!busy || !url.trim()} isLoading={busy === 'add'}>添加</B>
            </div>
          </form>
        </details>
        <details className="production-advanced">
          <summary>手动指定 Clash 目录</summary>
          <div className="production-form">
            <TextInput label="配置目录" value={directory} onChange={setDirectory} placeholder="Clash 配置文件夹路径" isDisabled={!!busy}/>
            <div><B variant="secondary" isDisabled={!!busy || !directory.trim()} onClick={() => discover(true)}>读取列表</B></div>
          </div>
        </details>
      </div>}

      {modal?.kind === 'menu' && node && (
        <div className="production-menu">
          <B variant="ghost" icon={Star} isDisabled={!!busy} onClick={() => task('favorite', async () => { if (await onFavorite(node) !== false) setModal(null); })}>
            {node.favorite ? '取消收藏' : '收藏'}
          </B>
          {!unavailable && <B variant="ghost" icon={GitBranch} isDisabled={!!busy || entry.isDisabled}
            onClick={() => task('failover', async () => { if (await entry.add()) setModal(null); })}>
            {entry.label}
          </B>}
          <B variant="ghost" isDisabled={!!busy} onClick={() => setModal({kind: 'detail', id: node.id})}>查看详情</B>
          <B variant="ghost" isDisabled={!!busy || unavailable || queued} onClick={() => task('latency', async () => { if (await onLatency(node) !== false) setModal(null); })}>复测延迟</B>
          {!unavailable && state.settings.quality && <>
            {!state.settings.quality.nodes.includes(node.id) && <B variant="ghost" isDisabled={!!busy} onClick={() => monitor(true)}>重点监控</B>}
            {node.quality && <B variant="ghost" isDisabled={!!busy} onClick={() => monitor(false)}>移出监控</B>}
          </>}
          {onViewSource && !node.missing && <B variant="ghost" isDisabled={!!busy} onClick={() => { onViewSource(node.profile_id); setModal(null); }}>查看所属订阅</B>}
        </div>
      )}
    </div>

    {modal?.kind !== 'menu' && <div className="r-dialog-foot">
      {modal?.kind === 'filter'
        ? <B variant="ghost" isDisabled={!!busy} onClick={() => { setMinPurity(defaultPurity); setRegions([]); setPreference('balanced'); }}>重置</B>
        : <span>{state?.version && modal?.kind === 'settings' ? `云鉴 V${state.version}` : ''}</span>}
      <B variant="primary" isDisabled={!!busy} isLoading={busy === 'save'}
        onClick={modal?.kind === 'filter' ? saveFilter : needsSave ? saveSettings : () => setModal(null)}>
        {(modal?.kind === 'filter' || needsSave) ? '保存' : '完成'}
      </B>
    </div>}
  </Dialog>;
}
