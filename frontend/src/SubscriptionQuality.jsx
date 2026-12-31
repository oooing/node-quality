import React, {useState} from 'react';
import {ChevronDown, ChevronRight} from 'lucide-react';
import './subscription-quality.css';

const tabs = [['nodes', '节点'], ['subscriptions', '订阅']];

export function QualityTabs({value, onChange}) {
  function handleKey(event, index) {
    const next = {
      ArrowLeft: (index + tabs.length - 1) % tabs.length,
      ArrowRight: (index + 1) % tabs.length,
      Home: 0,
      End: tabs.length - 1,
    }[event.key];
    if (next == null) return;
    event.preventDefault();
    onChange(tabs[next][0]);
    event.currentTarget.parentElement.children[next].focus();
  }

  return <div className="q-segment q-view-tabs" role="tablist" aria-label="监控视图">
    {tabs.map(([id, label], index) => (
      <button key={id} type="button" role="tab" id={'quality-tab-' + id}
        aria-controls={'quality-panel-' + id} aria-selected={value === id}
        tabIndex={value === id ? 0 : -1} onKeyDown={event => handleKey(event, index)}
        onClick={() => onChange(id)}>{label}</button>
    ))}
  </div>;
}

export const scoreOrders = {quality: '质量优先', purity: '纯净度优先', overall: '综合排名'};
const labels = {quality: '质量分', purity: '纯净度', overall: '综合分'};
const method = {
  quality: '节点在所选时段内至少有 6 次有效采样，且首末相隔至少 30 分钟才有质量分。',
  purity: '节点纯净度 = 100 − IPPure 风险分。取最近一次有效评分，不随统计时段变化。',
  overall: '订阅综合分 =（质量分 + 纯净度 × 2）÷ 3 × 连通率。按表中数值计算，断线节点已有的分数照常计入。',
};
const missing = {quality: '采样不足', purity: '暂无纯净度', overall: '暂无综合分'};

function Coverage({item, order}) {
  if (!item.nodes) return '暂无节点';
  if (!item.monitored) return '未纳入监控';
  if (order === 'overall') return <>监控 {item.monitored} / {item.nodes} 个节点</>;
  return <>{item.metrics[order].scored} / {item.nodes} 个节点参评</>;
}

function overallFormula({metrics: {quality, purity, overall}, rate}) {
  if (quality.score == null && purity.score == null) return '暂无评分';
  if (quality.score == null) return '暂无质量分';
  if (purity.score == null) return '暂无纯净度';
  if (rate == null) return '暂无连通率';
  return '（' + quality.score.toFixed(1) + ' + ' + purity.score.toFixed(1) + ' × 2）÷ 3 × ' + rate.toFixed(1) + '% ≈ ' + overall.score.toFixed(1);
}

function Calculation({items, order}) {
  const label = labels[order];
  const combined = order === 'overall';
  return <div className="q-sub-method" id="subscription-method" data-order={order}>
    {!combined && <p>订阅{label} = 参评节点的{label}之和 ÷ 参评节点数。节点等权，0 分计入，缺分不计。</p>}
    <p>{method[order]}</p>
    <ul>
      {items.map(item => {
        if (combined) return <li key={item.profile_id}>
          <span>{item.name}</span>
          <strong>{overallFormula(item)}</strong>
          <span>
            <span>质量分 {item.metrics.quality.scored} / {item.nodes} 个节点</span>
            <span>纯净度 {item.metrics.purity.scored} / {item.nodes} 个节点</span>
          </span>
        </li>;
        const summary = item.metrics[order];
        return <li key={item.profile_id}>
          <span>{item.name}</span>
          <strong>{summary.scored ? summary.points + ' ÷ ' + summary.scored + ' ≈ ' + summary.score.toFixed(1) : '暂无评分'}</strong>
          <span>
            {item.nodes > item.monitored && <span>{item.nodes - item.monitored} 个未监控</span>}
            {item.monitored > summary.scored && <span>{item.monitored - summary.scored} 个{missing[order]}</span>}
            {summary.review > 0 && <span>含 {summary.review} 个待复查</span>}
          </span>
        </li>;
      })}
    </ul>
    {!combined && <p>{method.overall}</p>}
    <p>质量分和纯净度分别统计，各有至少一半节点得分才参与综合排名。缺一项不出综合分。星号表示纯净度含待复查的评分。</p>
    <p>两项连通率取有质量分的节点均值。连通率包含重试成功，一次连通率只计首次成功。</p>
  </div>;
}

function Percentage({value}) {
  return value == null ? '—' : value.toFixed(1) + '%';
}

function ScoreCell({item, metric, active}) {
  const summary = item.metrics[metric];
  if (summary.score == null) {
    return <td title={item.monitored ? missing[metric] : '暂无监控记录'}>—</td>;
  }
  const review = summary.review ? '，含 ' + summary.review + ' 个待复查' : '';
  const info = metric === 'overall'
    ? overallFormula(item)
    : labels[metric] + ' · ' + summary.scored + ' / ' + item.nodes + ' 个节点参评' + review;
  return <td title={info} data-metric={metric}>
    <div className={active ? 'q-sub-score' : 'q-sub-value'}>
      <strong>{summary.score.toFixed(1)}</strong>
      {metric === 'purity' && summary.review > 0 && <sup aria-label="含待复查评分">*</sup>}
      {active && summary.eligible && <span aria-hidden="true"><i style={{width: summary.score + '%'}}/></span>}
      {!summary.eligible && <small>仅供参考</small>}
    </div>
  </td>;
}

export function SubscriptionQuality({items = [], order, onOrder, onInspect}) {
  const [explain, setExplain] = useState(false);
  const ordered = [...items].sort((a, b) => a.metrics[order].position - b.metrics[order].position);
  const combined = order === 'overall';
  const scored = combined ? null : items.reduce((sum, item) => sum + item.metrics[order].scored, 0);
  const nodes = items.reduce((sum, item) => sum + item.nodes, 0);
  const hasScores = items.some(item => item.metrics[order].score != null);
  const partial = items.some(item => item.metrics[order].score != null && !item.metrics[order].eligible);

  if (!items.length) return <div className="q-sub-empty">请先在设置中添加订阅。</div>;
  return <section className="q-subscriptions" aria-label="订阅排名">
    <div className="q-sub-title">
      <h2>订阅排名 <small>{combined ? '共 ' + nodes + ' 个节点' : scored + ' / ' + nodes + ' 个节点参评'}</small></h2>
      <div className="q-sub-tools">
        <button type="button" aria-expanded={explain} aria-controls="subscription-method"
          onClick={() => setExplain(open => !open)}>
          怎么算 <ChevronDown size={15} aria-hidden="true"/>
        </button>
        <label className="q-sort">排序
          <select aria-label="订阅排序" value={order} onChange={e => onOrder(e.target.value)}>
            {Object.entries(scoreOrders).map(([key, name]) => <option key={key} value={key}>{name}</option>)}
          </select>
        </label>
      </div>
    </div>
    {explain && <Calculation items={ordered} order={order}/>}
    <table aria-label="订阅质量对比">
      <thead><tr>
        <th scope="col">排名</th>
        <th scope="col">订阅</th>
        {Object.entries(labels).map(([key, label]) =>
          <th key={key} scope="col" aria-sort={order === key ? 'descending' : undefined}>{label}</th>)}
        <th scope="col">连通率</th>
        <th scope="col">一次连通率</th>
        <th scope="col" title={labels[order] + '达到 80 分的节点数'}>{labels[order]}≥80</th>
        <th scope="col" aria-label="查看节点"/>
      </tr></thead>
      <tbody>
        {ordered.map(item => {
          const summary = item.metrics[order];
          return <tr key={item.profile_id} data-leading={summary.rank === 1}
            onClick={item.monitored ? () => onInspect(item.profile_id) : undefined}>
            <td className="q-sub-rank">{summary.rank ?? '—'}</td>
            <th scope="row"><span>{item.name}</span><small><Coverage item={item} order={order}/></small></th>
            {Object.keys(labels).map(key => <ScoreCell key={key} item={item} metric={key} active={order === key}/>)}
            <td><Percentage value={item.rate}/></td>
            <td><Percentage value={item.first}/></td>
            <td>{summary.score != null ? summary.high + ' 个' : '—'}</td>
            <td>{item.monitored > 0 &&
              <button type="button" className="q-sub-open" aria-label={'查看' + item.name + '的节点'}>
                <span>查看节点</span><ChevronRight size={16} aria-hidden="true"/>
              </button>}
            </td>
          </tr>;
        })}
      </tbody>
    </table>
    {partial && <p className="q-sub-note">
      {combined ? '质量分或纯净度' : '当前指标'}有分的节点不足订阅总数的一半时，只显示参考分，不参与排名。
    </p>}
    {!hasScores && <p className="q-sub-note">
      {items.some(item => item.monitored) ? method[order] : '在「监控设置」中选择需要监控的订阅或节点。'}
    </p>}
  </section>;
}
