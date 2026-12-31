import React from 'react';
import {Dialog} from '@astryxdesign/core/Dialog';
import {DndContext, KeyboardSensor, PointerSensor, closestCenter, useSensor, useSensors} from '@dnd-kit/core';
import {SortableContext, arrayMove, horizontalListSortingStrategy, sortableKeyboardCoordinates, useSortable} from '@dnd-kit/sortable';
import {CSS} from '@dnd-kit/utilities';
import {Check, GripVertical, RotateCcw, X} from 'lucide-react';
import {B, IB, purityFromRisk} from './shared.jsx';

export const DEFAULT_CARD_METRICS = ['overall', 'rate', 'latency', 'claude'];
export const METRIC_STORAGE_KEY = 'clarity-card-metrics-v1';

export const CARD_METRIC_CATALOG = [
  {id: 'overall', label: '综合', desc: '（纯净度 × 2 + 质量）÷ 3 × 连通率'},
  {id: 'rate', label: '连通', desc: '近 7 天常规采样连通率（不含本机断网）'},
  {id: 'latency', label: '延迟', desc: '近 7 天平均延迟（未监控时为单次延迟）'},
  {id: 'claude', label: 'Claude', desc: 'Claude 出口信任度'},
  {id: 'purity', label: '纯净', desc: 'IPPure 出口纯净度'},
  {id: 'qscore', label: '质量', desc: '近 7 天综合稳定性'},
  {id: 'jitter', label: '波动', desc: '近 7 天延迟抖动幅度'},
  {id: 'speed', label: '下载', desc: '近 7 天测速中位数'},
  {id: 'ip_changes', label: 'IP 变', desc: '近 7 天出口 IP 变动次数'},
  {id: 'ping0', label: 'Ping0', desc: 'Ping0 参考纯净分'},
];

const CATALOG_BY_ID = Object.fromEntries(CARD_METRIC_CATALOG.map(m => [m.id, m]));

export function loadCardMetrics() {
  try {
    const raw = JSON.parse(localStorage.getItem(METRIC_STORAGE_KEY) || 'null');
    if (Array.isArray(raw)) {
      const valid = [...new Set(raw)].filter(id => CATALOG_BY_ID[id]);
      if (valid.length >= 3 && valid.length <= 4) return valid;
    }
  } catch { /* ignore */ }
  return DEFAULT_CARD_METRICS;
}

export function saveCardMetrics(ids) {
  try { localStorage.setItem(METRIC_STORAGE_KEY, JSON.stringify(ids)); }
  catch { /* ignore */ }
}

/** 计算某个指标在指定节点上的极简 2 行展示值：{ label, value, tone, desc } */
export function resolveCardMetric(id, {node, qRow, conn, queued}) {
  const meta = CATALOG_BY_ID[id] || {label: id, desc: ''};
  const out = resolveRawMetric(id, meta, {node, qRow, conn, queued});
  return {...out, desc: meta.desc || ''};
}

function resolveRawMetric(id, meta, {node, qRow, conn, queued}) {
  const stats = qRow?.stats;
  const rating = qRow?.rating;
  const purity = (node.rating_state === 'ip_changed' || node.rating_state === 'connection_failed')
    ? null : purityFromRisk(node.latest?.score);

  switch (id) {
    case 'overall': {
      const val = rating?.overall ?? (purity != null ? purity : null);
      const label = rating?.overall != null ? '综合' : '纯净';
      const display = val == null ? '—' : Number.isInteger(val) ? String(val) : String(Math.round(val));
      const tone = val == null ? 'muted' : val >= 80 ? 'good' : val < 60 ? 'bad' : '';
      return {label, value: display, tone};
    }
    case 'purity': {
      const val = rating?.purity ?? purity;
      const display = val == null ? '—' : String(Math.round(val));
      const tone = val == null ? 'muted' : val >= 85 ? 'good' : val < 60 ? 'bad' : '';
      return {label: meta.label, value: display, tone};
    }
    case 'qscore': {
      const val = stats?.score;
      const display = val == null ? '—' : String(Math.round(val));
      const tone = val == null ? 'muted' : val >= 80 ? 'good' : val < 50 ? 'bad' : '';
      return {label: meta.label, value: display, tone};
    }
    case 'rate': {
      const val = stats?.rate;
      const display = val == null ? '—' : `${val}%`;
      const tone = val == null ? 'muted' : val >= 99 ? 'good' : val < 90 ? 'bad' : '';
      return {label: meta.label, value: display, tone};
    }
    case 'latency': {
      if (queued) return {label: meta.label, value: '测速中', tone: 'muted'};
      if (stats?.mean != null) {
        return {label: meta.label, value: `${Math.round(stats.mean)}ms`, tone: stats.mean > 1500 ? 'warn' : ''};
      }
      if (conn?.status === 'ok' && conn.delay_ms != null) {
        return {label: meta.label, value: `${Math.round(conn.delay_ms)}ms`, tone: conn.delay_ms > 1500 ? 'warn' : ''};
      }
      if (conn?.status === 'timeout') return {label: meta.label, value: '超时', tone: 'bad'};
      if (node.latency?.status === 'error') return {label: meta.label, value: '失败', tone: 'bad'};
      return {label: meta.label, value: '—', tone: 'muted'};
    }
    case 'jitter': {
      const val = stats?.jitter;
      return {
        label: meta.label,
        value: val == null ? '—' : `±${Math.round(val)}ms`,
        tone: val == null ? 'muted' : val > 300 ? 'warn' : ''
      };
    }
    case 'speed': {
      const val = stats?.speed_median;
      return {
        label: meta.label,
        value: val == null ? '—' : `${val}M`,
        tone: val == null ? 'muted' : val >= 5 ? 'good' : ''
      };
    }
    case 'claude': {
      const ct = node.last_attempt?.claude_trust;
      if (!ct) return {label: meta.label, value: '—', tone: 'muted'};
      if (ct.status !== 'ok') return {label: meta.label, value: '未取得', tone: 'muted'};
      if (ct.score === 0) return {label: meta.label, value: '受限', tone: 'bad'};
      return {label: meta.label, value: String(ct.score), tone: ct.score >= 85 ? 'good' : ''};
    }
    case 'ip_changes': {
      if (!stats || !(stats.comparisons > 0)) return {label: meta.label, value: '—', tone: 'muted'};
      return {
        label: meta.label,
        value: stats.changes === 0 ? '稳定' : `${stats.changes}次`,
        tone: stats.changes === 0 ? 'good' : stats.changes >= 10 ? 'warn' : ''
      };
    }
    case 'ping0': {
      const prev = node.latest?.ping0_latest;
      const score = prev?.status === 'ok' && prev.ip === node.latest?.ip ? purityFromRisk(prev.score) : null;
      return {
        label: meta.label,
        value: score == null ? '—' : String(Math.round(score)),
        tone: score == null ? 'muted' : score >= 80 ? 'good' : score < 60 ? 'bad' : ''
      };
    }
    default:
      return {label: meta.label, value: '—', tone: 'muted'};
  }
}

function SortableMetricSlot({id, label, canRemove, onRemove}) {
  const {attributes, listeners, setNodeRef, transform, transition, isDragging} = useSortable({id});
  const style = {
    transform: CSS.Transform.toString(transform),
    transition,
  };
  return <div ref={setNodeRef} style={style}
    className={`cl-metric-slot ${isDragging ? 'is-dragging' : ''}`}
    {...attributes} {...listeners}>
    <GripVertical size={13} className="cl-slot-grip" aria-hidden="true"/>
    <strong>{label}</strong>
    <button type="button" className="cl-slot-rm" aria-label={`移除 ${label}`}
      disabled={!canRemove}
      onPointerDown={e => e.stopPropagation()}
      onClick={e => { e.stopPropagation(); onRemove(id); }}>
      <X size={12}/>
    </button>
  </div>;
}

export function CardMetricsDialog({metrics, onChange, onClose}) {
  const count = metrics.length;
  const sensors = useSensors(
    useSensor(PointerSensor, {activationConstraint: {distance: 4}}),
    useSensor(KeyboardSensor, {coordinateGetter: sortableKeyboardCoordinates})
  );

  function toggleMetric(id) {
    if (metrics.includes(id)) {
      if (count <= 3) return;
      onChange(metrics.filter(m => m !== id));
    } else {
      if (count >= 4) return;
      onChange([...metrics, id]);
    }
  }

  function handleDragEnd({active, over}) {
    if (!over || active.id === over.id) return;
    const oldIndex = metrics.indexOf(active.id);
    const newIndex = metrics.indexOf(over.id);
    if (oldIndex !== -1 && newIndex !== -1) {
      onChange(arrayMove(metrics, oldIndex, newIndex));
    }
  }

  return <Dialog isOpen onOpenChange={open => !open && onClose()} padding={0} width={500}
    className="r-dialog production-dialog cl-metrics-dialog" aria-labelledby="card-metrics-title">
    <div className="r-dialog-head">
      <div>
        <h2 id="card-metrics-title">自定义卡片指标</h2>
        <p className="cl-dialog-sub">选择 3 或 4 列展示在卡片中，按住拖拽调整顺序</p>
      </div>
      <IB label="关闭" icon={X} onClick={onClose}/>
    </div>

    <div className="r-dialog-body cl-metrics-body">
      <div className="cl-metrics-selected-wrap">
        <div className="cl-metrics-sec-head">
          <span>当前显示（{count} / 4 列）</span>
          <small>{count === 3 ? '拖拽排序 · 还可再选 1 项' : '拖拽排序 · 点 × 替换'}</small>
        </div>
        <DndContext sensors={sensors} collisionDetection={closestCenter} onDragEnd={handleDragEnd}>
          <SortableContext items={metrics} strategy={horizontalListSortingStrategy}>
            <div className="cl-metrics-order" style={{gridTemplateColumns: `repeat(${count}, minmax(0, 1fr))`}}>
              {metrics.map(id => (
                <SortableMetricSlot key={id} id={id} label={CATALOG_BY_ID[id]?.label || id}
                  canRemove={count > 3} onRemove={toggleMetric}/>
              ))}
            </div>
          </SortableContext>
        </DndContext>
      </div>

      <div className="cl-metrics-pool-wrap">
        <div className="cl-metrics-sec-head">
          <span>全部可选指标</span>
          <small>支持 3–4 项自由组合</small>
        </div>
        <div className="cl-metrics-pool">
          {CARD_METRIC_CATALOG.map(item => {
            const active = metrics.includes(item.id);
            const disabled = (!active && count >= 4) || (active && count <= 3);
            return <button key={item.id} type="button"
              className={`cl-metric-option ${active ? 'is-active' : ''}`}
              aria-pressed={active}
              disabled={disabled}
              onClick={() => toggleMetric(item.id)}>
              <div className="cl-metric-option-head">
                <strong>{item.label}</strong>
                {active && <Check size={13} strokeWidth={2.4}/>}
              </div>
              <span>{item.desc}</span>
            </button>;
          })}
        </div>
      </div>
    </div>

    <div className="r-dialog-foot">
      <B variant="ghost" icon={RotateCcw} onClick={() => onChange(DEFAULT_CARD_METRICS)}>恢复默认</B>
      <div style={{flex: 1}}/>
      <B variant="primary" onClick={onClose}>完成</B>
    </div>
  </Dialog>;
}
