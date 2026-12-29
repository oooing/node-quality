import React, {useEffect, useRef, useState} from 'react';
import {Dialog} from '@astryxdesign/core/Dialog';
import {GripVertical, CircleAlert, Globe2, History, RefreshCw, Settings2, X} from 'lucide-react';
import {AiDomains} from './AiDomains.jsx';
import {SwitchHistory} from './SwitchHistory.jsx';
import {NasFailover} from './NasFailover.jsx';
import {Shadowrocket} from './Shadowrocket.jsx';
import {ClashVersions} from './ClashVersions.jsx';
import {DndContext, KeyboardSensor, PointerSensor, closestCenter, useSensor, useSensors} from '@dnd-kit/core';
import {SortableContext, arrayMove, sortableKeyboardCoordinates, useSortable, verticalListSortingStrategy} from '@dnd-kit/sortable';
import {CSS} from '@dnd-kit/utilities';
import {Segments, ranges, units} from './Quality.jsx';
import {api} from './api.js';
import {B, IB, purityHint} from './shared.jsx';
import './ai-failover.css';

const endpoint = '/api/ai-failover';
const syncLabels = {independent:'Clash 自动更新', working:'更新中', pending:'待更新', success:'更新成功', error:'更新失败'};

const actions = {
  unify: ['统一主备', 'Clash 下次加载配置时，AI 和其他需要代理的网站会共用主备线路。直连和拦截规则不变。'],
  separate: ['仅 AI', 'Clash 下次加载配置时，普通代理组恢复原来的选线方式，AI 继续使用主备。'],
  disable: ['解除固定', 'Clash 下次加载配置时恢复手动选线。当前连接和主备清单保持不变。'],
  remove: ['移除配置', '恢复原来的全局脚本。云鉴保留清单，Clash 重新加载后生效。']
};

function MetricHeader() {
  return <div className="ai-head">
    <span className="ai-rank-label">顺序</span><span>线路</span>
    <div className="ai-metrics">
      <span>质量</span><span title={purityHint}>纯净度</span><span>综合分</span><span>连通率</span><span>IP 变化</span>
    </div>
  </div>;
}

function Metrics({row}) {
  const {stats, rating} = row || {};
  if (stats?.score == null && rating?.purity == null && stats?.rate == null && !stats?.comparisons) {
    return <span className="ai-no-data">暂无评分</span>;
  }
  const review = rating?.different_exit ? '出口 IP 已变化，沿用上次评分' : '上次评分待复查';
  return <span className="ai-metrics">
    <b aria-label="质量">{units(stats?.score)}</b>
    <span aria-label="纯净度" title={rating?.review ? review : undefined}>
      {units(rating?.purity)}{rating?.review && <sup aria-label="待复查">*</sup>}
    </span>
    <span aria-label="综合分">{units(rating?.overall)}</span>
    <span aria-label="连通率">{units(stats?.rate, '%')}</span>
    <span aria-label="IP 变化">{stats?.comparisons > 0 ? stats.changes+' 次' : '—'}</span>
  </span>;
}

function LineName({line, row}) {
  if (!line) return <b className="q-bad">线路已失效，请移除</b>;
  return <>
    <b className="ai-name" title={line.name}>{line.name}</b>
    {line.issue && <small className="ai-down">{line.issue}</small>}
    {!line.issue && row?.stats?.last?.status === 'down' && <small className="ai-down">未连通</small>}
    <small className="ai-source" title={line.profile_name}>{line.profile_name}</small>
  </>;
}

function PriorityRow({id, index, line, row, busy, onRemove}) {
  const {attributes, listeners, setNodeRef, setActivatorNodeRef, transform, transition, isDragging} =
    useSortable({id, disabled: busy});
  const style = {transform: CSS.Translate.toString(transform && {...transform, x: 0}), transition};
  return <div ref={setNodeRef} className={'ai-row'+(isDragging ? ' ai-dragging' : '')} style={style}>
    <div className="ai-rank">
      <button type="button" className="ai-grip" ref={setActivatorNodeRef} {...attributes} {...listeners}
        disabled={busy} aria-label={'拖动排序 '+(line?.name || '第'+(index+1)+'条')}
        title="拖动排序，或按空格、上下键、空格调整顺序"><GripVertical size={16}/></button>
      <strong className={index === 0 ? 'ai-primary' : 'ai-secondary'}>{index === 0 ? '主线' : '备用 '+index}</strong>
    </div>
    <div className="ai-line"><LineName line={line} row={row}/></div>
    <Metrics row={row}/>
    <IB label={'移除第'+(index+1)+'条'} icon={X} isDisabled={busy} onClick={()=>onRemove(id)}/>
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
          const data = await api('/api/quality?days='+days+'&all=1', undefined, {signal});
          if (!signal.aborted) setMetrics({days, rows: new Map(data.rows.map(row=>[row.id, row]))});
        }
      } catch {
        if (!signal.aborted) setMetrics({days, failed: true});
      } finally {
        if (!signal.aborted) timer = setTimeout(read, 15000);
      }
    }
    read();
    return () => {controller.abort(); clearTimeout(timer);};
  }, [days, refreshCount]);
  const rows = metrics?.days === days ? metrics.rows : null;

  const [info, setInfo] = useState(null);
  const [ids, setIds] = useState([]);
  const [busy, setBusy] = useState(false);
  const [confirm, setConfirm] = useState(null);
  const [destination, setDestination] = useState('local');
  const [nas, setNas] = useState(false);
  const [mobile, setMobile] = useState(false);
  const [mobileResult, setMobileResult] = useState(null);
  const hasMobile = destination === 'ios' || destination.endsWith('-ios');
  const desktopTarget = destination === 'ios' ? '' : destination.replace('-ios', '');
  const hasNas = desktopTarget === 'nas' || desktopTarget === 'both';
  const [domainsOpen, setDomainsOpen] = useState(false);
  const [versions, setVersions] = useState(null);
  const [initialUnified, setInitialUnified] = useState(false);
  const [error, setError] = useState('');
  const [actionError, setActionError] = useState('');
  const generation = useRef(0);
  const dirty = info && ids.join() !== info.ids.join();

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
        setInfo(current => current && {...current, sync: {state:'working', text:'正在同步 Clash 订阅'}});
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

  useEffect(() => {
    load(true);
    return () => { generation.current++; };
  }, []);
  useEffect(() => {
    if (busy || dirty || confirm || dragging || nas || mobile || versions) return;
    const timer = setInterval(() => {
      if (!document.hidden) load();
    }, !info || info.sync?.state === 'working' ? 1000 : 10000);
    return () => clearInterval(timer);
  }, [info, busy, dirty, confirm, dragging, nas, mobile, versions]);

  async function perform(action) {
    setBusy(true);
    generation.current++;
    setActionError('');
    try {
      const result = await api(endpoint, {action, ids, revision: info.revision,
        unified: action === 'publish' && !!unified,
        reactivate: action === 'publish',
        confirm: action === 'publish' || confirm === action});
      notify(result.pending ? '本机 Clash 已写入，等待加载确认' :
        action === 'save' ? '方案已保存，当前线路未变' :
        action === 'publish' ? '已同步，云鉴主备已接管 AI 流量' :
        action === 'unify' || action === 'separate' ? '范围已保存，等待 Clash 加载' :
        action === 'disable' ? '下次加载后可手动选线' :
        action === 'remove' ? '已恢复原脚本，请重新加载 Clash' : '操作已完成');
      await load(true);
    } catch (e) {
      setActionError(e.message);
      // Read the actual route after a rollback, keeping unsaved ordering intact.
      await load();
    } finally {
      setBusy(false);
      setConfirm(null);
    }
  }

  function openNas(mode) {
    generation.current++;
    setActionError('');
    setNas(mode);
  }

  function openMobile(mode) {
    generation.current++;
    setActionError('');
    setMobile(mode);
  }

  function finishDrag({active, over}) {
    setDragging(false);
    if (!over || active.id === over.id) return;
    const from = ids.indexOf(active.id);
    const to = ids.indexOf(over.id);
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
  // A fallback can select a node even when its parent still points elsewhere.
  const verified = !error && !info?.reason && !!info?.current &&
    (info.active === false || (info.active && info.ready));
  const empty = verified && info.active && info.publishedCount === 0;
  const status = !verified ? '接管状态未确认' : empty ? '主备暂无可用线路' :
    info.active ? '已接管 AI 流量' : '未接管 AI 流量';
  const tone = !verified || empty ? 'warning' : info.active ? 'active' : 'idle';
  const nextStep = hasMobile ? '' : info?.sharedPartial ? '部分代理组未同步，请检查 Clash 的订阅扩展。' :
    unified && info?.scopeError ? info.scopeError :
    destination === 'nas' ? '仅更新 NAS 的 AI 分流，本机选线不变。' :
    needsTakeover && valid && !unified && !scopeWaiting ? '保存并应用后，云鉴主备会接管本机 AI 流量，普通代理不变。' :
    info?.needsDomainUpdate && valid && !scopeWaiting ? 'AI 分流规则待更新。保存并应用会重载本机订阅，可能短暂重连。' :
    info?.needsMigration && valid && !scopeWaiting ? '点「保存并应用」，之后 Clash 会自动更新主备节点。' :
    info?.pending ? '' :
    info?.installed && info.publishedCount === 0 ? '主备组已无可用线路，请补充线路并应用。' :
    info?.installed && info.publishedCount === 1 ? '仅剩一条线路，请补充备用线路并应用。' :
    scopeWaiting ? '范围已保存，等待加载。Clash 重新加载后点「刷新」核对。' :
    info?.installed && ids.length < 2 ? '清单不足两条，仅可保存到云鉴。' :
    info?.ready && changed && info.requiresReactivation ? (info.renameOnly && !dirty
      ? '保存并应用会重新激活当前订阅，更新节点名称，保留主备顺序。'
      : '保存并应用需要重新激活当前订阅，可能短暂重连。') :
    info?.renameOnly && !dirty ? '点「保存并应用」更新 Clash 中的节点名称，保留主备顺序。' :
    info?.ready && changed ? '保存并应用后，新连接将按新顺序选线，出口 IP 可能变化。' :
    shared && unified ? '统一主备已生效。直连和拦截规则不变。' :
    unified ? '启用后，AI 和其他代理网站共用同一条线路。直连和拦截规则不变。' :
    info?.enabled && info.active ? '切换订阅时保持此顺序。删除订阅后自动移除对应线路。' :
    '所有订阅共用一份清单。删除订阅后自动移除对应线路。';

  return <>
    <header className="r-header q-header ai-header">
      <h1>AI 主备</h1>
      <div className="q-flex">
        <SwitchHistory days={days}/>
        <B variant="ghost" icon={Globe2} isDisabled={busy} onClick={()=>setDomainsOpen(true)}>分流域名</B>
        <B variant="ghost" icon={History} isDisabled={!info || busy || dirty || !!info.reason}
          onClick={()=>setVersions('list')}>配置版本</B>
        <Segments label="统计时段" options={ranges} value={days} onChange={setDays}/>
        <B variant="ghost" icon={RefreshCw} isDisabled={busy} onClick={() => {
          setActionError('');
          load(!info);
          setRefreshCount(count=>count+1);
        }}>刷新</B>
      </div>
    </header>
    <main className="r-main q-main ai-main">
      {actionError && <div role="alert" className="ai-warning"><CircleAlert size={16}/>{actionError}</div>}
      {error && <div role="alert" className="ai-warning"><CircleAlert size={16}/>{error}</div>}
      {!info && !error && <p>正在读取 Clash…</p>}
      {info && <>
        <section className="q-panel ai-summary">
          <div className="q-flex">
            <div className="q-flex ai-route" role="status" aria-atomic="true">
              <span>本机</span><strong className="ai-takeover" data-tone={tone}>{status}</strong>
              {verified && !empty && <p className="ai-current" aria-label="Clash 当前选线">
                {shared ? 'AI 和普通代理' : 'AI-固定节点'} → {info.active && '云鉴主备 → '}
                <b>{info.current}</b>{(info.source || !info.active) && <small>（{info.source || info.target}）</small>}
              </p>}
            </div>
            <div className="q-segment" role="group" aria-label="主备范围">
              {[false,true].map(value=><button key={String(value)} type="button" aria-pressed={!!unified===value}
                disabled={busy || (hasMobile && (!desktopTarget || desktopTarget==='nas')) ||
                  (info.installed && (dirty || !!info.reason || (value && !info.matches)))}
                onClick={()=>{
                  if (!!unified===value) return;
                  if (!info.installed) setInitialUnified(value);
                  else setConfirm(value ? 'unify' : 'separate');
                }}>{value ? '统一主备' : '仅 AI'}</button>)}
            </div>
          </div>
          {showSync && <p className="ai-sync" data-state={sync.state} role="status">
            <strong>{sync.state === 'independent' ? showSync : '订阅'+showSync}</strong><span>{sync.text}</span>{sync.time && <time>{sync.time}</time>}
          </p>}
          {!error && (info.reason || nextStep) && (!showSync || info.needsDomainUpdate || info.needsMigration || info.reason || scopeIssue || scopeWaiting || unified || dirty || !info.active || info.publishedCount < 2) &&
            <p className={info.reason || scopeIssue || (unified && info.scopeError) ? 'q-bad' : 'q-muted'}>{info.reason || nextStep}</p>}
          {info.active && info.ready && !info.pending && info.publishedCount >= 2 && !info.matches && !info.renameOnly && <p className="q-bad">已保存的方案与运行中的线路不同。</p>}
        </section>
        {metrics?.days === days && metrics.failed &&
          <p role="alert" className="q-bad">监控数据暂时无法读取，请点「刷新」重试。</p>}
        <section className="q-panel ai-order">
            <div className="q-flex ai-order-title">
              <h2>主备顺序 <small>{ids.length} / 12</small></h2>
              {dirty ? <B variant="ghost" isDisabled={busy} onClick={()=>setIds(info.ids)}>撤销修改</B> :
                ids.length > 0 && <span className="q-muted">右键线路卡片或监控列表中的线路即可添加</span>}
            </div>
            <div className="ai-scroll">
              {!ids.length ? <div className="ai-placeholder">暂无主备线路<br/>在质量监控、收藏节点或订阅中右键线路，选择「加入 AI 主备」。</div> : <>
                <MetricHeader/>
                <DndContext sensors={sensors} collisionDetection={closestCenter}
                  accessibility={{screenReaderInstructions: {draggable: '按空格开始排序，上下键移动，空格确认，Esc 取消。'}}}
                  onDragStart={()=>{generation.current++; setDragging(true);}}
                  onDragCancel={()=>setDragging(false)} onDragEnd={finishDrag}>
                  <SortableContext items={ids} strategy={verticalListSortingStrategy}>
                    {ids.map((id,index)=><PriorityRow key={id} id={id} index={index} line={byId.get(id)}
                      row={rows?.get(byId.get(id)?.metricId)} busy={busy} onRemove={removeLine}/>)}
                  </SortableContext>
                </DndContext>
              </>}
            </div>
            <footer>
              <span className="q-muted">{ids.length < 2 ? '至少需要一条主线和一条备用线路。' :
                destination === 'ios' ? '仅发布小火箭配置，不切换电脑或 NAS 线路。' :
                hasMobile ? '先发布小火箭配置，再同步其他所选设备。' :
                destination !== 'local' ? '同步可能短暂重连，NAS 仅更新 AI 分流。' :
                '拖动排序 · 每分钟检查，主线恢复后优先使用。'}</span>
              {!hasMobile && info.enabled && <B variant="ghost" isDisabled={busy||dirty} onClick={()=>setConfirm('disable')}>解除固定</B>}
              {!hasMobile && info.installed && <B variant="ghost" isDisabled={busy||dirty||!!info.reason}
                onClick={()=>setVersions('original')}>恢复原配置</B>}
              {!hasMobile && info.installed && !info.enabled && !info.active && <B variant="ghost" isDisabled={busy||!!info.reason||dirty} onClick={()=>setConfirm('remove')}>移除配置</B>}
              <B variant={dirty&&!info.ready?'primary':'secondary'} isDisabled={!dirty||busy||!canSave} onClick={()=>perform('save')}>{info.ready?'仅保存':'保存方案'}</B>
              <label className="ai-target">同步到
                <select aria-label="同步目标" value={destination} disabled={busy}
                  onChange={event=>setDestination(event.target.value)}>
                  <option value="local">本机 Clash</option>
                  <option value="nas">仅 NAS</option>
                  <option value="both">本机 Clash + NAS</option>
                  <option value="ios">仅小火箭</option>
                  <option value="local-ios">本机 Clash + 小火箭</option>
                  <option value="nas-ios">NAS + 小火箭</option>
                  <option value="both-ios">本机 + NAS + 小火箭</option>
                </select>
              </label>
              {hasMobile ? <>
                {valid && <IB icon={Settings2} label="小火箭设置" isDisabled={busy} onClick={()=>openMobile('manage')}/>}
                <B variant="primary" isDisabled={busy} onClick={()=>openMobile(valid?'sync':'manage')}>
                  {valid?'保存并应用':'小火箭设置'}
                </B>
              </> : hasNas ? <>
                {valid && <IB icon={Settings2} label="NAS 设置" isDisabled={busy} onClick={()=>openNas('manage')}/>}
                <B variant="primary" isDisabled={busy} onClick={()=>openNas(valid?'sync':'manage')}>
                  {valid?'保存并应用':'查看 NAS'}
                </B>
              </> : <B variant="primary" isLoading={busy}
                isDisabled={!valid || busy || !changed || !!info.reason || scopeWaiting || !!scopeIssue}
                onClick={()=>perform('publish')}>保存并应用</B>}
            </footer>
        </section>
      </>}
    </main>
    {mobile && <Shadowrocket autoSync={mobile==='sync'} info={info} ids={ids} valid={valid}
      destination={desktopTarget} unified={unified}
      continueNas={result=>{
        setMobile(false);
        setMobileResult(result);
        openNas('sync');
      }}
      close={saved=>{setMobile(false); load(saved);}}/>}
    {nas && <NasFailover autoSync={nas==='sync'} info={info} ids={ids} destination={desktopTarget}
      mobileResult={mobileResult} unified={unified}
      close={saved=>{
        setNas(false);
        setMobileResult(null);
        if (saved) {
          if (destination === 'both') setDestination('local');
          load(true);
        } else load();
      }}/>}
    {domainsOpen && <AiDomains initialDevice={hasMobile ? 'ios' : destination==='nas' ? 'nas' : 'local'} close={()=>setDomainsOpen(false)}/>}
    {versions && <ClashVersions revision={info.revision} original={versions==='original'} notify={notify}
      close={restored=>{setVersions(null); if (restored) setInitialUnified(false); load(true);}}/>}
    {confirm && <Dialog isOpen onOpenChange={open=>!open&&!busy&&setConfirm(null)} padding={0} width={460}
      className="r-dialog production-dialog q-sheet" aria-labelledby="ai-title">
      <div className="r-dialog-head"><h2 id="ai-title">{actions[confirm][0]}</h2></div>
      <div className="r-dialog-body q-content"><b>全部订阅 · {confirm==='unify' ? '统一主备' : confirm==='disable' ? '恢复手动选择' : '仅 AI'}</b>
        <p>{actions[confirm][1]}</p>
        {confirm==='unify' && <p>代理出口 IP 可能变化。清单为空时，所有需要代理的请求都会被阻止。</p>}
      </div>
      <div className="r-dialog-foot"><B variant="ghost" isDisabled={busy} onClick={()=>setConfirm(null)}>取消</B>
        <B variant="primary" isLoading={busy} isDisabled={busy} onClick={()=>perform(confirm)}>确认{actions[confirm][0]}</B>
      </div>
    </Dialog>}
  </>;
}
