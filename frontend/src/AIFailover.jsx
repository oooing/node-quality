import React, {useEffect, useRef, useState} from 'react';
import {Dialog} from '@astryxdesign/core/Dialog';
import {
  GripVertical, CircleAlert, Globe2, History, RefreshCw, Settings2,
  X, Laptop, Server, Smartphone, QrCode, Check, MoreHorizontal
} from 'lucide-react';
import {AiDomains} from './AiDomains.jsx';
import {SwitchHistory} from './SwitchHistory.jsx';
import {NasFailover} from './NasFailover.jsx';
import {Shadowrocket} from './Shadowrocket.jsx';
import {ClashVersions} from './ClashVersions.jsx';
import {DndContext, KeyboardSensor, PointerSensor, closestCenter, useSensor, useSensors} from '@dnd-kit/core';
import {SortableContext, arrayMove, sortableKeyboardCoordinates, useSortable, verticalListSortingStrategy} from '@dnd-kit/sortable';
import {CSS} from '@dnd-kit/utilities';
import {Coverage, CoverageHeader, Segments, ranges, units} from './Quality.jsx';
import {api} from './api.js';
import {B, IB, Toggle, purityHint, parseNodeName, RegionBadge} from './shared.jsx';
import './ai-failover.css';

const endpoint = '/api/ai-failover';
const syncLabels = {independent: 'Clash 自动更新', working: '更新中', pending: '待更新', success: '已同步', error: '更新失败'};

const actions = {
  unify: ['统一主备', 'Clash 下次加载配置时，AI 和普通代理共用主备顺序，直连和拦截不变。'],
  separate: ['仅 AI', 'Clash 下次加载配置时，普通代理恢复原选线，仅 AI 使用主备。'],
  disable: ['解除固定', 'Clash 下次加载时恢复手动选线，保留云鉴清单。'],
  remove: ['移除配置', '恢复原来的全局脚本，云鉴仍保留清单。'],
};

const TARGETS_KEY = 'ai-failover-targets';
function loadTargets() {
  try {
    const saved = JSON.parse(localStorage.getItem(TARGETS_KEY) || 'null');
    if (saved && typeof saved === 'object') {
      return {local: !!saved.local, nas: !!saved.nas, ios: !!saved.ios};
    }
  } catch { /* ignore */ }
  return {local: true, nas: false, ios: false};
}

function resolveDestination({local, nas, ios}) {
  const desktop = local && nas ? 'both' : local ? 'local' : nas ? 'nas' : '';
  if (ios) return desktop ? `${desktop}-ios` : 'ios';
  return desktop;
}

function MetricHeader({days}) {
  return <div className="ai-head">
    <span>顺位</span>
    <span>线路</span>
    <div className="ai-metrics">
      <span>综合</span><span>质量</span><span title={purityHint}>纯净</span><span>连通</span><span>延迟</span><span>IP 变</span><CoverageHeader days={days}/>
    </div>
    <span/>
  </div>;
}

function Metrics({row, days}) {
  const {stats, rating} = row || {};
  if (!row) {
    return <span className="ai-no-data">—</span>;
  }
  const review = rating?.different_exit ? '出口 IP 已变，沿用上次评分' : '待复查';
  return <span className="ai-metrics">
    <b aria-label="综合分">{units(rating?.overall)}</b>
    <span aria-label="质量">{units(stats?.score)}</span>
    <span aria-label="纯净度" title={rating?.review ? review : undefined}>
      {units(rating?.purity)}{rating?.review && <sup aria-label="待复查">*</sup>}
    </span>
    <span aria-label="连通率">{units(stats?.rate, '%')}</span>
    <span aria-label="延迟" title={stats?.mean != null && stats?.jitter != null ? `平均 ${stats.mean}ms · 波动 ±${stats.jitter}ms` : undefined}>
      {units(stats?.mean, 'ms')}
    </span>
    <span aria-label="IP 变化">{stats?.comparisons > 0 ? stats.changes : '—'}</span>
    <Coverage days={days} stats={stats}/>
  </span>;
}

function LineName({line, row}) {
  if (!line) return <b className="ai-down">线路已失效，请移除</b>;
  const {cc, title} = parseNodeName(line.name);
  return <>
    <span className="ai-name-row">
      <RegionBadge cc={cc} size="xs"/>
      <span className="ai-name" title={line.name}>{title}</span>
    </span>
    <span className="ai-source" title={line.profile_name}>
      {line.profile_name}
      {line.issue && <span className="ai-down"> · {line.issue}</span>}
      {!line.issue && row?.stats?.last?.status === 'down' && <span className="ai-down"> · 未连通</span>}
    </span>
  </>;
}

function PriorityRow({id, index, line, row, days, busy, onRemove}) {
  const {attributes, listeners, setNodeRef, setActivatorNodeRef, transform, transition, isDragging} =
    useSortable({id, disabled: busy});
  const style = {transform: CSS.Translate.toString(transform && {...transform, x: 0}), transition};
  return <div ref={setNodeRef} className={'ai-row' + (isDragging ? ' ai-dragging' : '')} style={style}>
    <div className="ai-rank">
      <button type="button" className="ai-grip" ref={setActivatorNodeRef} {...attributes} {...listeners}
        disabled={busy} aria-label={'拖动排序 ' + (line?.name || '第' + (index + 1) + '条')}
        title="拖动或按空格与上下键排序"><GripVertical size={15}/></button>
      <strong className={index === 0 ? 'ai-primary' : 'ai-secondary'}>{index === 0 ? '主线' : `备 ${index}`}</strong>
    </div>
    <div className="ai-line"><LineName line={line} row={row}/></div>
    <Metrics row={row} days={days}/>
    <div className="ai-row-actions">
      <IB label={'移除第' + (index + 1) + '条'} icon={X} isDisabled={busy} onClick={() => onRemove(id)}/>
    </div>
  </div>;
}

export default function AIFailover({days, setDays, onEditing, notify}) {
  const [dragging, setDragging] = useState(false);
  const [metrics, setMetrics] = useState(null);
  const [refreshCount, setRefreshCount] = useState(0);
  const sensors = useSensors(
    useSensor(PointerSensor, {activationConstraint: {distance: 5}}),
    useSensor(KeyboardSensor, {coordinateGetter: sortableKeyboardCoordinates})
  );

  useEffect(() => {
    const controller = new AbortController();
    const {signal} = controller;
    let timer;
    async function read() {
      try {
        if (!document.hidden) {
          const data = await api('/api/quality?days=' + days + '&all=1', undefined, {signal});
          if (!signal.aborted) setMetrics({days, rows: new Map(data.rows.map(row => [row.id, row]))});
        }
      } catch {
        if (!signal.aborted) setMetrics({days, failed: true});
      } finally {
        if (!signal.aborted) timer = setTimeout(read, 15000);
      }
    }
    read();
    return () => { controller.abort(); clearTimeout(timer); };
  }, [days, refreshCount]);

  const rows = metrics?.days === days ? metrics.rows : null;
  const [info, setInfo] = useState(null);
  const [ids, setIds] = useState([]);
  const [busy, setBusy] = useState(false);
  const [confirm, setConfirm] = useState(null);
  const [targets, setTargets] = useState(loadTargets);
  const [deviceMeta, setDeviceMeta] = useState({nasHost: '', iosTime: ''});
  const aliveRef = useRef(true);

  useEffect(() => {
    try { localStorage.setItem(TARGETS_KEY, JSON.stringify(targets)); } catch { /* ignore */ }
  }, [targets]);

  const loadDeviceMeta = async () => {
    const [nasData, iosData] = await Promise.all([
      api('/api/ai-nas', {action: 'settings'}).catch(() => null),
      api('/api/ai-shadowrocket', {action: 'settings'}).catch(() => null),
    ]);
    if (!aliveRef.current) return;
    setDeviceMeta({
      nasHost: nasData?.target?.host || '',
      iosTime: iosData?.published?.time || '',
    });
  };

  useEffect(() => {
    aliveRef.current = true;
    loadDeviceMeta();
    return () => { aliveRef.current = false; };
  }, []);
  const [nas, setNas] = useState(false);
  const [mobile, setMobile] = useState(false);
  const [mobileResult, setMobileResult] = useState(null);
  const [domainsOpen, setDomainsOpen] = useState(false);
  const [versions, setVersions] = useState(null);
  const [moreOpen, setMoreOpen] = useState(false);
  const moreRef = useRef(null);

  useEffect(() => {
    if (!moreOpen) return;
    const onDown = e => { if (moreRef.current && !moreRef.current.contains(e.target)) setMoreOpen(false); };
    const onKey = e => { if (e.key === 'Escape') setMoreOpen(false); };
    document.addEventListener('mousedown', onDown);
    window.addEventListener('keydown', onKey);
    return () => { document.removeEventListener('mousedown', onDown); window.removeEventListener('keydown', onKey); };
  }, [moreOpen]);
  const [initialUnified, setInitialUnified] = useState(false);
  const [error, setError] = useState('');
  const [actionError, setActionError] = useState('');
  const generation = useRef(0);
  const dirty = info && ids.join() !== info.ids.join();

  const destination = resolveDestination(targets);
  const hasMobile = targets.ios;
  const desktopTarget = targets.local && targets.nas ? 'both' : targets.local ? 'local' : targets.nas ? 'nas' : '';
  const hasNas = targets.nas;
  const hasAnyTarget = targets.local || targets.nas || targets.ios;

  useEffect(() => {
    onEditing(Boolean(dirty || busy || nas || mobile));
    return () => onEditing(false);
  }, [dirty, busy, nas, mobile, onEditing]);

  async function load(reset = false) {
    const request = ++generation.current;
    try {
      const next = await api(endpoint, {});
      if (request !== generation.current) return;
      if (next.syncBusy) {
        setInfo(current => current && {...current, sync: {state: 'working', text: '正在同步 Clash 订阅'}});
        return;
      }
      setInfo(next);
      if (next.installed) setInitialUnified(false);
      if (reset || !dirty) setIds(next.ids);
      else setIds(current => current.filter(id => next.lines.some(line => line.id === id)));
      setError('');
    } catch (e) {
      if (request === generation.current) setError(e.message);
    }
  }

  useEffect(() => { load(true); return () => { generation.current++; }; }, []);
  useEffect(() => {
    if (busy || dirty || confirm || dragging || nas || mobile || versions) return;
    const timer = setInterval(() => { if (!document.hidden) load(); }, !info || info.sync?.state === 'working' ? 1000 : 10000);
    return () => clearInterval(timer);
  }, [info, busy, dirty, confirm, dragging, nas, mobile, versions]);

  async function perform(action) {
    setBusy(true);
    generation.current++;
    setActionError('');
    try {
      const result = await api(endpoint, {
        action, ids, revision: info.revision,
        unified: action === 'publish' && !!unified,
        reactivate: action === 'publish',
        confirm: action === 'publish' || confirm === action,
      });
      notify(result.pending ? '本机 Clash 已写入，等待加载确认' :
        action === 'save' ? '方案已保存' :
        action === 'publish' ? '已同步，AI 主备生效' :
        action === 'unify' || action === 'separate' ? '范围已保存，等待 Clash 加载' :
        action === 'disable' ? '下次加载后恢复手动选线' :
        action === 'remove' ? '已恢复原脚本' : '已完成');
      await load(true);
    } catch (e) {
      setActionError(e.message);
      await load();
    } finally {
      setBusy(false);
      setConfirm(null);
    }
  }

  function openNas(mode) { generation.current++; setActionError(''); setNas(mode); }
  function openMobile(mode) { generation.current++; setActionError(''); setMobile(mode); }

  function finishDrag({active, over}) {
    setDragging(false);
    if (!over || active.id === over.id) return;
    const from = ids.indexOf(active.id), to = ids.indexOf(over.id);
    if (from >= 0 && to >= 0) setIds(arrayMove(ids, from, to));
  }
  function removeLine(id) {
    generation.current++;
    setIds(current => current.filter(item => item !== id));
  }

  const lines = info?.lines || [];
  const byId = new Map(lines.map(line => [line.id, line]));
  const canSave = ids.every(id => byId.has(id));
  const valid = ids.length >= 2 && canSave && !ids.some(id => byId.get(id)?.issue);
  const sync = info?.sync;
  const showSync = info?.installed && syncLabels[sync?.state];
  const unified = info?.installed ? info.unified : initialUnified;
  const shared = info?.sharedLive && info.active && info.ready;
  const scopeWaiting = info?.installed && (info.unified ? !shared : info.sharedLive);
  const scopeIssue = info?.sharedPartial || (info?.unified && info?.scopeError);
  const needsTakeover = !info?.enabled || !info?.active;
  const changed = dirty || !info?.matches || info?.needsMigration || info?.needsDomainUpdate || needsTakeover;
  const verified = !error && !info?.reason && !!info?.current && (info.active === false || (info.active && info.ready));
  const empty = verified && info.active && info.publishedCount === 0;
  const status = !verified ? '状态未确认' : empty ? '暂无可用线路' : info.active ? '已接管' : '未接管';
  const tone = !verified || empty ? 'warning' : info.active ? 'active' : 'idle';

  function handlePrimaryApply() {
    if (hasMobile) openMobile(valid ? 'sync' : 'manage');
    else if (hasNas) openNas(valid ? 'sync' : 'manage');
    else perform('publish');
  }

  const localOnlyDisabled = !hasMobile && !hasNas && (!valid || !changed || !!info?.reason || scopeWaiting || !!scopeIssue);
  const applyDisabled = busy || !hasAnyTarget || (!hasMobile && !hasNas ? localOnlyDisabled : !valid);

  return <>
    <header className="r-header ai-view-header">
      <h1>
        <strong>AI 主备</strong>
        <span>{ids.length} / 12</span>
      </h1>
      <div className="r-header-tools">
        <Segments label="统计时段" options={ranges} value={days} onChange={setDays}/>
        <SwitchHistory days={days} variant="secondary"/>
        <div className="ai-more-wrap" ref={moreRef}>
          <IB label="更多操作" icon={MoreHorizontal} variant="secondary"
            aria-expanded={moreOpen} aria-haspopup="menu"
            className={info?.needsDomainUpdate ? 'has-badge' : ''}
            onClick={() => setMoreOpen(v => !v)}/>
          {moreOpen && (
            <div className="ai-more-menu" role="menu">
              <button type="button" role="menuitem" disabled={busy} onClick={() => { setMoreOpen(false); setDomainsOpen(true); }}>
                <Globe2 size={14}/><span>AI 分流域名{info?.needsDomainUpdate ? ' (+)' : ''}</span>
              </button>
              <button type="button" role="menuitem" disabled={!info || busy || dirty || !!info.reason} onClick={() => { setMoreOpen(false); setVersions('list'); }}>
                <History size={14}/><span>配置版本与备份</span>
              </button>
              <button type="button" role="menuitem" disabled={busy} onClick={() => { setMoreOpen(false); setActionError(''); load(!info); setRefreshCount(c => c + 1); }}>
                <RefreshCw size={14}/><span>立即刷新</span>
              </button>
            </div>
          )}
        </div>
        <B variant="primary" icon={Check} isLoading={busy} isDisabled={applyDisabled} onClick={handlePrimaryApply}>
          保存并应用
        </B>
      </div>
    </header>

    <main className="r-main ai-main">
      {actionError && <div role="alert" className="ai-warning"><CircleAlert size={15}/>{actionError}</div>}
      {error && <div role="alert" className="ai-warning"><CircleAlert size={15}/>{error}</div>}
      {!info && !error && <p className="q-muted">正在读取 Clash…</p>}

      {info && (() => {
        const outOfSync = Boolean(info.active && info.ready && !info.pending && info.publishedCount >= 2 && !info.matches && !info.renameOnly);
        const syncTip = showSync ? [sync.state === 'independent' ? showSync : '订阅' + showSync, sync.text, sync.time].filter(Boolean).join(' · ') : '';
        const currentParsed = parseNodeName(info.current);
        return <>
        <section className="q-panel ai-summary">
          <div className="ai-summary-top">
            <div className="ai-route" role="status" aria-atomic="true">
              <strong className="ai-takeover" data-tone={tone} title={syncTip || undefined}>{status}</strong>
              {verified && !empty && <>
                <span className="ai-sep" aria-hidden="true">·</span>
                <span className="ai-current" aria-label="Clash 当前选线">
                  <RegionBadge cc={currentParsed.cc} size="xs"/>
                  <b title={info.current}>{currentParsed.title}</b>
                  {(info.source || !info.active) && <small>{info.source || info.target}</small>}
                </span>
              </>}
              {outOfSync && (
                <span className="ai-pill-warn" title="已保存方案与运行中顺序不一致，点右上角「保存并应用」同步">待同步</span>
              )}
            </div>
            <div className="q-segment" role="group" aria-label="主备范围">
              {[false, true].map(value => (
                <button key={String(value)} type="button" aria-pressed={!!unified === value}
                  disabled={busy || (!targets.local) || (info.installed && (dirty || !!info.reason || (value && !info.matches)))}
                  onClick={() => {
                    if (!!unified === value) return;
                    if (!info.installed) setInitialUnified(value);
                    else setConfirm(value ? 'unify' : 'separate');
                  }}>{value ? '统一主备' : '仅 AI'}</button>
              ))}
            </div>
          </div>

          {showSync && ['pending', 'error'].includes(sync.state) && (
            <p className="ai-sync" data-state={sync.state} role="status">
              <strong>{'订阅' + showSync}</strong>
              <span>{sync.text}</span>
              {sync.time && <time>{sync.time}</time>}
            </p>
          )}
          {info.reason && <p className="q-bad" style={{fontSize: 12.5}}>{info.reason}</p>}
          {scopeIssue && <p className="q-bad" style={{fontSize: 12.5}}>{info.scopeError || '部分代理组未同步，请检查 Clash 扩展脚本。'}</p>}
        </section>

        {metrics?.days === days && metrics.failed && <p role="alert" className="q-bad">监控数据暂时无法读取。</p>}

        <section className="q-panel ai-order">
          <div className="ai-order-title">
            <h2>顺位</h2>
            <div style={{display: 'flex', gap: 6, alignItems: 'center'}}>
              {dirty && <B variant="ghost" isDisabled={busy} onClick={() => setIds(info.ids)}>撤销</B>}
              {dirty && <B variant="secondary" isDisabled={busy || !canSave} onClick={() => perform('save')}>仅保存草稿</B>}
            </div>
          </div>
          <div className="ai-scroll">
            {!ids.length ? (
              <div className="ai-placeholder">暂无主备线路<br/>在线路卡片悬停点击分叉图标，或在监控页右键加入。</div>
            ) : <>
              <MetricHeader days={days}/>
              <DndContext sensors={sensors} collisionDetection={closestCenter}
                accessibility={{screenReaderInstructions: {draggable: '按空格开始排序，上下键移动，空格确认，Esc 取消。'}}}
                onDragStart={() => { generation.current++; setDragging(true); }}
                onDragCancel={() => setDragging(false)} onDragEnd={finishDrag}>
                <SortableContext items={ids} strategy={verticalListSortingStrategy}>
                  {ids.map((id, index) => (
                    <PriorityRow days={days} key={id} id={id} index={index}
                      line={byId.get(id)} row={rows?.get(byId.get(id)?.metricId)}
                      busy={busy} onRemove={removeLine}/>
                  ))}
                </SortableContext>
              </DndContext>
            </>}
          </div>
        </section>

        {/* 3 张独立设备开关卡（彻底取代 7 选 1 下拉框） */}
        <section className="ai-device-grid" aria-label="同步目标设备">
          <div className={`ai-device-card ${targets.local ? 'is-on' : ''}`}>
            <div className="ai-device-top">
              <Laptop size={16}/>
              <strong>本机 Clash</strong>
              <Toggle label="同步本机 Clash" checked={targets.local} disabled={busy}
                onChange={v => setTargets(t => ({...t, local: v}))}/>
            </div>
            <div className="ai-device-foot">
              <span>{info.installed ? `${info.publishedCount ?? info.ids.length} 条 · ${info.active ? '已接管' : '未接管'}` : '未写入'}</span>
              <div className="ai-device-actions">
                {info.enabled && <B variant="ghost" isDisabled={busy || dirty} onClick={() => setConfirm('disable')}>解除</B>}
                {info.installed && <B variant="ghost" isDisabled={busy || dirty || !!info.reason} onClick={() => setVersions('original')}>恢复原配</B>}
                {info.installed && !info.enabled && !info.active && <B variant="ghost" isDisabled={busy || dirty || !!info.reason} onClick={() => setConfirm('remove')}>移除</B>}
              </div>
            </div>
          </div>

          <div className={`ai-device-card ${targets.nas ? 'is-on' : ''}`}>
            <div className="ai-device-top">
              <Server size={16}/>
              <strong>QNAP NAS</strong>
              <Toggle label="同步 QNAP NAS" checked={targets.nas} disabled={busy}
                onChange={v => setTargets(t => ({...t, nas: v}))}/>
            </div>
            <div className="ai-device-foot">
              <span>{deviceMeta.nasHost ? `已配置 ${deviceMeta.nasHost}` : 'MetaCubeXD · AI 分流'}</span>
              <IB icon={Settings2} label="NAS 设置" isDisabled={busy} onClick={() => openNas('manage')}/>
            </div>
          </div>

          <div className={`ai-device-card ${targets.ios ? 'is-on' : ''}`}>
            <div className="ai-device-top">
              <Smartphone size={16}/>
              <strong>小火箭</strong>
              <Toggle label="同步小火箭" checked={targets.ios} disabled={busy}
                onChange={v => setTargets(t => ({...t, ios: v}))}/>
            </div>
            <div className="ai-device-foot">
              <span>{deviceMeta.iosTime ? `上次同步 ${deviceMeta.iosTime}` : 'iPhone / iPad 扫码导入'}</span>
              <B variant="secondary" icon={QrCode} isDisabled={busy} onClick={() => openMobile('manage')}>扫码与设置</B>
            </div>
          </div>
        </section>
      </>;
      })()}
    </main>

    {mobile && <Shadowrocket autoSync={mobile === 'sync'} info={info} ids={ids} valid={valid}
      destination={desktopTarget} unified={unified}
      continueNas={result => { setMobile(false); setMobileResult(result); openNas('sync'); }}
      close={saved => { setMobile(false); load(saved); loadDeviceMeta(); }}/>}

    {nas && <NasFailover autoSync={nas === 'sync'} info={info} ids={ids} destination={nas === 'manage' ? 'nas' : desktopTarget}
      mobileResult={mobileResult} unified={unified}
      close={saved => {
        setNas(false);
        setMobileResult(null);
        if (saved) load(true);
        else load();
        loadDeviceMeta();
      }}/>}

    {domainsOpen && <AiDomains initialDevice={hasMobile ? 'ios' : hasNas && !targets.local ? 'nas' : 'local'} close={() => setDomainsOpen(false)}/>}
    {versions && <ClashVersions revision={info.revision} original={versions === 'original'} notify={notify}
      close={restored => { setVersions(null); if (restored) setInitialUnified(false); load(true); }}/>}

    {confirm && <Dialog isOpen onOpenChange={open => !open && !busy && setConfirm(null)} padding={0} width={440}
      className="r-dialog production-dialog q-sheet" aria-labelledby="ai-title">
      <div className="r-dialog-head"><h2 id="ai-title">{actions[confirm][0]}</h2></div>
      <div className="r-dialog-body q-content">
        <p>{actions[confirm][1]}</p>
        {confirm === 'unify' && <p className="q-muted">代理出口 IP 可能变化，清单为空时将拦截代理请求以避免直连。</p>}
      </div>
      <div className="r-dialog-foot">
        <B variant="ghost" isDisabled={busy} onClick={() => setConfirm(null)}>取消</B>
        <B variant="primary" isLoading={busy} isDisabled={busy} onClick={() => perform(confirm)}>确认{actions[confirm][0]}</B>
      </div>
    </Dialog>}
  </>;
}
