import React, {useEffect, useRef, useState} from 'react';
import {Tooltip} from '@astryxdesign/core/Tooltip';
import {Dialog} from '@astryxdesign/core/Dialog';
import {ContextMenu} from '@astryxdesign/core/ContextMenu';
import {Activity, ChevronRight, Gauge, GitBranch, Pause, Play, RefreshCw, Search, Settings, Heart, X} from 'lucide-react';
import {api} from './api.js';
import {useFailoverEntry} from './useFailoverEntry.js';
import {B, IB, fmt, purityHint} from './shared.jsx';
import './quality.css';

export const ranges = [[1,'24 小时'],[7,'7 天'],[30,'30 天']];
const presets = [['省流',60,12],['均衡',30,6],['精细',5,1]];
const statuses = {up:'连通', down:'未连通', unknown:'未确认'};
export const units = (value, unit='') => value == null ? '—' : value + unit;
const toggle = (ids,id) => ids.includes(id) ? ids.filter(k=>k!==id) : [...ids,id];
function period(plan,row){
  if(row.unsupported || plan.exclude.includes(row.id)) return null;
  const intervals=[];
  if(plan.all || plan.profiles.includes(row.profile_id)) intervals.push(plan.minutes);
  if(row.favorite && plan.favorites) intervals.push(plan.favorite_minutes);
  if(plan.nodes.includes(row.id)) intervals.push(plan.focus_minutes);
  return intervals.length ? Math.min(...intervals) : null;
}

export function Segments({options,value,onChange,label}){
  return <div className="q-segment" role="group" aria-label={label}>{options.map(([id,text])=>
    <button type="button" key={id} aria-pressed={value===id} onClick={()=>onChange(id)}>{text}</button>)}</div>;
}

const trendLabels = ['无记录', '正常', '重试成功', '偶发失败', '连续失败'];
const clock = new Intl.DateTimeFormat('zh-CN', {hour:'2-digit',minute:'2-digit',second:'2-digit',hour12:false});
const weekDate = new Intl.DateTimeFormat('zh-CN', {timeZone:'Asia/Shanghai',month:'2-digit',day:'2-digit'});
const weekClock = new Intl.DateTimeFormat('zh-CN', {...clock.resolvedOptions(),timeZone:'Asia/Shanghai'});

function TrendLegend() {
  return <div className="q-legend">{[1,2,3,4,0].map(level=>
    <span key={level} data-level={level}>{trendLabels[level]}</span>)}</div>;
}

function TrendInfo({stats, weekly, start, end, index, level, keepOpen, hide}) {
  const dateOf = at => weekly ? weekDate.format(at*1000) : fmt(at).split(' ')[0];
  const day = dateOf(start);
  function time(at, seconds=true) {
    const date = dateOf(at);
    const value = (weekly ? weekClock : clock).format(at*1000);
    return (date===day ? '' : date+' ') + (seconds ? value : value.slice(0,5));
  }
  const [normal,retry,failed,unknown] = stats?.trend_counts?.[index] || [0,0,0,0];
  const events = stats?.trend_events?.[index] || [];
  return <span className="q-trend-info" onPointerEnter={keepOpen} onPointerLeave={hide}
    onClick={event=>event.stopPropagation()}>
    <strong>{day} {time(start,false)} – {time(end,false)}</strong>
    {normal+retry+failed>0 && <span>正常 {normal} · 重试成功 {retry} · 失败 {failed}</span>}
    {unknown>0 && <span>未确认 {unknown} 次</span>}
    {!level && !unknown && <span>这段时间没有检测记录</span>}
    {events.map(({times,recovered,consecutive},i)=><span className="q-incident" key={i}>
      <span><b>{consecutive?'连续失败':'偶发失败'}</b>{times.map(at=>time(at)).join('、')}</span>
      <span>{recovered ? '测到恢复　'+time(recovered) : '尚未测到恢复'}</span>
    </span>)}
  </span>;
}

function Trend({stats, days, data, showDates=false}) {
  const [index, setIndex] = useState(null);
  const anchor = useRef(null);
  const hideTimer = useRef(null);
  const keepOpen = () => clearTimeout(hideTimer.current);
  function hide() {
    keepOpen();
    hideTimer.current = setTimeout(()=>setIndex(null), 160);
  }
  useEffect(()=>()=>clearTimeout(hideTimer.current), []);
  const weekly = days===7;
  const levels = stats?.trend || Array(days===1?24:weekly?28:30).fill(0);
  const width = days * 86400 / levels.length;
  const end = stats?.trend_end ?? data.trend_end ?? data.now;
  const startOf = i => end - (levels.length-i)*width;
  const active = index !== null && index < levels.length && startOf(index)<=data.now;
  const cells = levels.map((level,i)=>{
    if(weekly && startOf(i)>data.now) return <i key={i} className="q-future" aria-hidden="true"/>;
    return <i key={i} ref={index===i ? anchor : null} data-level={level}
      aria-label={trendLabels[level]} onPointerEnter={()=>{keepOpen(); setIndex(i);}}
      onPointerDown={()=>setIndex(null)}/>;
  });
  return <span className={weekly?'q-trend q-week':'q-trend'} aria-label="连通记录" onPointerLeave={hide}>
    {weekly ? Array.from({length:7},(_,day)=>
      <span className="q-day" key={day}>
        {cells.slice(day*4,day*4+4)}
        {showDates && <span className="q-day-date">{weekDate.format(startOf(day*4)*1000)}</span>}
      </span>) : cells}
    {active && <Tooltip key={index} isOpen anchorRef={anchor} delay={0}
      content={<TrendInfo stats={stats} weekly={weekly} start={startOf(index)} end={startOf(index+1)} index={index} level={levels[index]}
        keepOpen={keepOpen} hide={hide}/>}/>}
  </span>;
}

function Sheet({title,children,onClose,busy,actions}){
  return <Dialog isOpen onOpenChange={open=>!open&&!busy&&onClose()} padding={0} width={650}
      className="r-dialog production-dialog q-sheet" aria-labelledby="quality-title">
    <div className="r-dialog-head"><h2 id="quality-title">{title}</h2><IB label="关闭" icon={X} isDisabled={busy} onClick={onClose}/></div>
    <div className="r-dialog-body q-content" role="region" aria-labelledby="quality-title" tabIndex={0}>{children}</div>
    <div className="r-dialog-foot">{actions}</div>
  </Dialog>;
}

function Plan({data,profiles,onClose,onSave,busy,error}){
  const [draft,setDraft]=useState(data.plan);
  const [text,setText]=useState('');
  const update=patch=>setDraft(d=>({...d,...patch}));
  const selected=data.rows.filter(r=>period(draft,r));
  const invalid=Object.entries({minutes:1440,favorite_minutes:1440,focus_minutes:1440,ip_hours:24,daily_mb:5000})
    .some(([key,max])=>!Number.isInteger(draft[key])||draft[key]<(key.endsWith('minutes')?5:1)||draft[key]>max);
  const focusCount=selected.filter(r=>draft.nodes.includes(r.id)||(draft.favorites&&r.favorite)).length;
  const speedTests=draft.auto_speed?Math.min(focusCount,data.auto_speed_limit):0;
  const estimate=invalid?0:Math.ceil(selected.reduce((total,row)=>total+0.02*(1440/period(draft,row)+24/draft.ip_hours),0)+speedTests*1.02);
  function field(key,label,unit,max=1440){
    return <label className="q-field">{label}<span><input type="number" aria-label={label} min={unit==='分钟'?5:1} max={max} value={draft[key]} onChange={e=>update({[key]:e.target.value===''?'':Number(e.target.value)})}/>{unit}</span></label>;
  }
  return <Sheet title="监控设置" onClose={onClose} busy={busy} actions={<>
    <span className="q-summary">{selected.length} 条 · {invalid?'请检查间隔':'预计 '+estimate+' MB / 天'}</span>
    <B variant="ghost" isDisabled={busy} onClick={onClose}>取消</B>
    <B variant="primary" isDisabled={busy||invalid||(!selected.length&&draft.enabled)} onClick={()=>onSave(draft)}>保存</B></>}>
    <div className="q-flex"><h3>监控范围</h3><button className="q-link" onClick={()=>update({all:false,favorites:false,nodes:[],profiles:[],exclude:[]})}>清空选择</button></div>
    <div className="q-choices">
      <label><input type="checkbox" checked={draft.all} onChange={()=>update({all:!draft.all})}/>全部订阅</label>
      <label><input type="checkbox" checked={draft.favorites} onChange={()=>update({favorites:!draft.favorites})}/>收藏节点</label>
    </div>
    {!draft.all&&<div className="q-choices q-sources">{profiles.map(p=><label key={p.id}>
      <input type="checkbox" checked={draft.profiles.includes(p.id)} onChange={()=>update({profiles:toggle(draft.profiles,p.id)})}/>{p.name}</label>)}</div>}
    <details className="q-expand"><summary>指定线路 · 重点 {selected.filter(r=>draft.nodes.includes(r.id)).length} 条</summary>
      <input className="q-input" aria-label="查找指定线路" placeholder="按名称或订阅查找" value={text} onChange={e=>setText(e.target.value)}/>
      <div className="q-pick">{data.rows.filter(r=>[r.name,r.profile].join(' ').toLowerCase().includes(text.trim().toLowerCase())).map(r=>
        <label key={r.id}><span>{r.name}<small>{r.profile}</small></span>
          {r.unsupported?<small>暂不支持</small>:<select aria-label={'监控方式 '+r.name} value={draft.exclude.includes(r.id)?'off':draft.nodes.includes(r.id)?'focus':'default'}
            onChange={e=>update({nodes:[...draft.nodes.filter(id=>id!==r.id),...(e.target.value==='focus'?[r.id]:[])],
              exclude:[...draft.exclude.filter(id=>id!==r.id),...(e.target.value==='off'?[r.id]:[])]})}>
            <option value="default">跟随范围</option><option value="focus">重点监控</option><option value="off">不监控</option></select>}
        </label>)}</div>
    </details>
    <div className="q-flex"><h3>检查间隔</h3><Segments label="频率预设" options={presets.map(([name])=>[name,name])}
      value={presets.find(([,min,hours])=>min===draft.minutes&&hours===draft.ip_hours)?.[0]}
      onChange={id=>{const [,minutes,ip_hours]=presets.find(([key])=>id===key);update({minutes,ip_hours})}}/></div>
    <div className="q-fields">{field('minutes','订阅线路','分钟')}{field('ip_hours','出口 IP','小时',24)}
      {field('favorite_minutes','收藏线路','分钟')}{field('focus_minutes','重点线路','分钟')}</div>
    <p className="q-muted">重复选择时按最短间隔检查。云鉴退出或电脑休眠时暂停。</p>
    <div className="q-flex"><h3>流量预算</h3>{field('daily_mb','每天','MB',5000)}</div>
    <label className="q-check"><input type="checkbox" checked={draft.auto_speed} onChange={()=>update({auto_speed:!draft.auto_speed})}/>自动测速 · 收藏和重点线路</label>
    {draft.auto_speed&&<div className="q-muted">
      <p>{focusCount} 条参与轮测 · 近 24 小时已测 {data.auto_speed_count} / {data.auto_speed_limit} 次，每次约 1 MB。</p>
      <p>每条每天最多一次，间隔至少 {data.auto_speed_gap} 分钟。跳过使用中的线路，Clash 忙碌或状态不明时暂缓。</p>
    </div>}
    <p className="q-muted">按全天开机估算，重试会增加用量。达到预算后暂停，次日恢复。</p>
    {(error||invalid||estimate>draft.daily_mb||(!selected.length&&draft.enabled))&&<div className="q-warning" role="alert">
      {error||(invalid?'间隔为 5–1440 分钟，IP 为 1–24 小时，预算为 1–5000 MB，均填整数。':!selected.length?'请先选择线路或暂停监控。':'预计用量超过预算，部分线路可能来不及检查。')}</div>}
  </Sheet>;
}

const sortNames={
  quality:'质量优先', purity:'纯净优先', overall:'综合排名',
  issues:'异常优先', ip:'IP 变化多', recent:'最近检查'
};

function Calculation({row,days,order,rank}){
  const {stats:s,rating:r}=row;
  const b=s.breakdown;
  const period=ranges.find(([id])=>id===days)[1];
  const rules={
    quality:'按时段内的质量分从高到低排，纯净度不参与。',
    purity:'按最新纯净度从高到低排。切换时段不会重算纯净度。',
    overall:'按综合分从高到低排。时段影响质量，纯净度取最近一次有效评分。',
    issues:'按最近状态排列，未连通在前，其次未确认，再显示其他线路。',
    ip:'按时段内同一来源的 IP 变化次数从多到少排。没有对比记录按 0 次排。',
    recent:'按时段内最后一次检查时间从新到旧排。无记录排在最后。'
  };
  const contributions=[
    ['availability','连通表现','40 × ('+s.first_passed+' + '+s.retry_passed+' × '+s.retry_credit+') ÷ '+s.samples],
    ['jitter','延迟波动','20 × (1 − '+s.jitter+' ÷ 350)'],
    ['ip','IP 稳定','20 × (1 − '+s.changes+' ÷ '+s.comparisons+')'],
    ['latency','平均延迟','10 × (1200 − '+s.mean+') ÷ 1000'],
    ['outages','断线','10 × (1 − '+s.outages+' ÷ '+s.samples+' × 5)']
  ];
  const missingOverall=!r?'暂无有效纯净度':s.score==null?'质量采样不足':'最近监控未确认连通';
  const key={quality:s.score,purity:r?.purity,overall:r?.overall,issues:statuses[s.last?.status],
    ip:units(s.changes,' 次'),recent:s.last&&fmt(s.last.at)}[order];
  function revealCalculation(event){
    const section=event.currentTarget;
    if(!section.open)return;
    const body=section.closest('.q-content');
    const offset=section.getBoundingClientRect().top-body.getBoundingClientRect().top;
    body.scrollBy({top:offset});
  }
  return <details className="q-expand q-calc" onToggle={revealCalculation}>
    <summary>怎么算 <small>{sortNames[order]} · {key==null?'暂无排名':rank>0?'当前列表第 '+rank+' 条':'不在当前列表'}</small></summary>
    <p>{rules[order]}{order==='quality'||order==='overall'?'同分时，一次连通率高的排在前面。':'同值保持原顺序。'}</p>
    <div className="q-calc-row">
      <b>{period}</b><span>{s.start?fmt(s.start)+' 至 '+fmt(s.last.at):'无监控记录'}</span><strong>{s.samples} 次有效</strong>
    </div>
    {s.samples>0&&<p>一次连通 {s.first_passed} 次，重试成功 {s.retry_passed} 次，未连通 {s.samples-s.passed} 次。
      最终连通率 {s.passed} ÷ {s.samples} ≈ {s.rate}%。</p>}
    <p>连通表现满分 40 分。首次成功算 1 次，重试成功算 {s.retry_credit} 次，未连通算 0 次。</p>
    {b ? <>
      <p>每项最低 0 分，最高为该项满分。缺项不占权重。</p>
      {contributions.map(([id,name,formula])=>{
        const part=b.parts[id];
        return <div className="q-calc-row" key={id}>
          <b>{name}</b><span>{part?formula:'数据不足，不计分'}</span>
          <strong>{part?Number(part[0].toFixed(3))+' / '+part[1]:'—'}</strong>
        </div>;
      })}
      <div className="q-calc-row">
        <b>稳定性</b><span>{Number(b.points.toFixed(3))} ÷ {b.weight} × 100</span>
        <strong>{Number(b.base.toFixed(3))} / 100</strong>
      </div>
      <div className="q-calc-row">
        <b>下载速度</b>
        <span>{b.speed_score==null?'时段内暂无有效测速，不计分':s.speed_median+' ÷ '+s.speed_target+' × 100，最高 100 分'}</span>
        <strong>{b.speed_score==null?'—':Number(b.speed_score.toFixed(3))+' / 100'}</strong>
      </div>
      <div className="q-calc-row q-total">
        <b>质量</b><span>{b.speed_score==null?'只计稳定性':Number(b.base.toFixed(3))+' × 90% + '+Number(b.speed_score.toFixed(3))+' × 10%'}，上限 {b.cap}</span>
        <strong>{s.score} 分</strong>
      </div>
      <p>速度取时段内有效测速的中位数，达到 {s.speed_target} Mbps 得满分。质量按未舍入的分项加权后取整，上限为最终连通率取整值。</p>
    </> : <p>质量需至少 6 次有效采样，首末间隔满 30 分钟。</p>}
    <div className="q-calc-row">
      <b>纯净度</b><span>{r?'100 − '+r.risk+'（IPPure 风险）':'暂无有效评分'}</span><strong>{units(r?.purity,' 分')}</strong>
    </div>
    <div className="q-calc-row q-total">
      <b>综合分</b><span>{r?.overall!=null?'('+r.purity+' × 2 + '+s.score+') ÷ 3':missingOverall}</span>
      <strong>{units(r?.overall,' 分')}</strong>
    </div>
    <p>纯净度取最近一次有效的 IPPure 评分，不按时段平均。星号表示待复查。</p>
    <p>综合分取纯净度的 ⅔ 加质量的 ⅓，保留一位小数。三项分数均越高越好。</p>
    <p>每格代表{days===1?' 1 小时':days===7?' 6 小时':' 1 天'}。浅红表示偶发失败，深红表示相邻两次检测均失败且间隔不超过 1 小时。</p>
    <p>悬停可看实际检测时间，包含额外复查。灰色表示没有有效记录。</p>
    <p>连通率只统计定期有效采样。延迟取连通样本的平均值，波动取总体标准差，均按毫秒取整。连续未连通算一次断线，IP 只在同一来源内比较。</p>
    <p>晚间为北京时间 19–23 点。1 MB 测速包含连接时间，仅反映小文件下载表现。</p>
  </details>;
}

function Details({row,days,data,onClose,busy,error,probe,order,rank}){
  const [tab,setTab]=useState('events');
  const stats=row.stats || {};
  const running=data.active===row.id, pending=data.queued.includes(row.id);
  const waiting=running||pending||busy;
  const metrics=[
    ['质量',units(stats.score,' / 100')],['纯净度',units(row.rating?.purity,' / 100')],['综合分',units(row.rating?.overall,' / 100')],
    ['有效采样',units(stats.samples,' 次')],['连通率',units(stats.rate,'%')],['一次连通',units(stats.first,'%')],
    ['平均延迟',units(stats.mean,' ms')],['延迟波动',units(stats.jitter,' ms')],['晚间连通',units(stats.peak_rate,'%')],
    ['晚间延迟',units(stats.peak_ms,' ms')],['断线记录',units(stats.outages,' 次')],['IP 变化',stats.comparisons>0?units(stats.changes,' 次'):'—']
  ];
  return <Sheet title={row.name} onClose={onClose} busy={busy} actions={<>
    <span className="q-summary">{running?'正在检查…':pending?'已排队':row.next_at&&!data.limited?'预计 '+fmt(row.next_at):'计划已暂停'}</span>
    <B variant="secondary" icon={Gauge} isDisabled={waiting||data.limited} onClick={()=>probe(true)}>测速 1 MB</B>
    <B variant="primary" icon={RefreshCw} isDisabled={waiting||data.limited} isLoading={running} onClick={()=>probe(false)}>立即复测</B></>}>
    <div className="q-flex q-muted"><span>{row.profile}</span><span>{ranges.find(([id])=>id===days)[1]}</span></div>
    {error&&<div role="alert" className="q-warning">{error}</div>}
    <div className="q-metrics">{metrics.map(([name,value])=>
      <div key={name} title={name==='纯净度'?purityHint:undefined}>
        <small>{name}{name==='纯净度'&&' · 越高越好'}</small><strong>{value}</strong>
      </div>
    )}</div>
    <Trend stats={stats} days={days} data={data} showDates/>
    <TrendLegend/>
    <div className="q-facts">
      <div>评分 IP <strong>{row.rating?.ip || '—'}</strong>
        <small>{row.rating ? ['IPPure',fmt(row.rating.checked_at),row.rating.review?'待复查':''].filter(Boolean).join(' · ') : '请先在线路列表检测纯净度'}</small>
      </div>
      <div>出口 IP <strong>{stats.ip||'尚未获取'}</strong>{stats.ip&&<small>{fmt(stats.ip_at)}</small>}</div>
      {row.rating?.different_exit&&<p className="q-warning">评分 IP 与监控出口不同，可能是分流或 IP 变化。纯净度和综合分沿用上次评分，仅供参考。</p>}
      <div>下载中位数 <strong>{units(stats.speed_median,' Mbps')}</strong>
        <small>{stats.speed_count?stats.speed_count+' 次 · 最近 '+units(stats.speed,' Mbps')+' · '+fmt(stats.speed_at):'暂无测速，不影响质量分'}</small>
        {stats.speed_range&&<small> · 范围 {stats.speed_range.join(' – ')} Mbps</small>}
      </div>
      {stats.last&&<div>上次检查 <strong>{stats.last.note||statuses[stats.last.status]}</strong><small>{fmt(stats.last.at)}</small></div>}
    </div>
    {stats.last?.extra_error&&<p className="q-warning">{stats.last.extra_error}</p>}
    <Calculation row={row} days={days} order={order} rank={rank}/>
    <Segments label="监控记录" options={[[ 'events','变化记录'],['recent','最近检查']]} value={tab} onChange={setTab}/>
    <div className="q-history">{stats[tab]?.length?stats[tab].map(s=>
      <div key={s.at}><time>{fmt(s.at)}</time><span className={s.status==='down'?'q-bad':''}>
        {[s.recovered?'恢复连通':s.note||statuses[s.status],s.previous_ip?s.previous_ip+' → '+s.ip:s.ip,s.mbps!=null?s.mbps+' Mbps':'',s.extra_error].filter(Boolean).join(' · ')}
      </span><small>{units(s.ms,' ms')}</small></div>):<p className="q-muted">{tab==='events'?'暂无变化':'等待首次检查'}</p>}</div>
  </Sheet>;
}

function RouteMenu({id, notify, children}) {
  const [opened, setOpened] = useState(false);
  const entry = useFailoverEntry(opened ? id : null, notify);
  return <ContextMenu label="线路操作" menuWidth={244}
    onOpenChange={setOpened}
    items={[{
      label:entry.label,
      icon:<GitBranch size={16}/>,
      description:entry.description,
      isDisabled:entry.isDisabled,
      onClick:entry.add
    }]}>
    <div className="q-item">{children}</div>
  </ContextMenu>;
}

function QualityList({rows,data,days,open,onFavorite,favoritePending,empty,order,notify}){
  return <div className="q-table">
    <div className="q-cols q-labels">
      <span>线路</span>
      <span className={order==='quality'?'q-sorted':''}>质量</span>
      <span className={order==='purity'?'q-sorted':''} title={purityHint}>纯净度</span>
      <span className={order==='overall'?'q-sorted':''} title="纯净度占 ⅔，质量占 ⅓，越高越好">综合分</span>
      <span>连通率</span><span>延迟 / 波动</span><span>IP 变化</span><span>连通记录</span><span/>
    </div>
    {rows.map(r=>{
      const s=r.stats, last=s?.last, active=r.id===data.active;
      const status=active?'检查中':data.queued.includes(r.id)?'排队中':!last?'待采样':last.status==='down'?'未连通':last.status==='unknown'?'未确认':s.score==null?'观察中':'';
      const rating=r.rating;
      const purityTip=rating?.different_exit?'评分 IP 与监控出口不同，沿用上次评分':rating ? purityHint+' · '+fmt(rating.checked_at)+(rating.review?' · 待复查':'') : '尚无有效的 IPPure 评分';
      const favoriteLabel=(r.favorite?'取消收藏 ':'收藏 ')+r.name+' · '+r.profile;
      return <RouteMenu key={r.id} id={r.id} notify={notify}>
        <button type="button" className="q-heart" aria-pressed={r.favorite} title={favoriteLabel}
          aria-label={favoriteLabel} disabled={favoritePending(r.id)} onClick={()=>onFavorite(r)}>
          <Heart size={17} strokeWidth={1.8} fill={r.favorite?'currentColor':'none'} aria-hidden="true"/>
        </button>
        <button type="button" className="q-cols q-row" onClick={()=>open(r.id)} aria-label={'查看质量 '+r.name}>
        <span className="q-route" title={r.name+' · '+r.profile}><strong>{r.name}</strong>
          <small>{r.profile} · 每 {r.minutes} 分钟</small></span>
        <span className={(order==='quality'?'q-score ':'')+(active?'q-active':last?.status==='down'?'q-bad':status?'q-muted':'')}>{status||s.score}</span>
        <span className={order==='purity'?'q-score':''} title={purityTip}>
          {units(rating?.purity)}{rating?.review&&<sup aria-label="待复查">*</sup>}
        </span>
        <span className={order==='overall'?'q-score':''} title={rating?.overall==null?'需有质量分、纯净度，且最近监控已连通':'纯净度占 ⅔，质量占 ⅓'}>
          {units(rating?.overall)}
        </span>
        <span>{units(s?.rate,'%')}</span>
        <span>{units(s?.mean)} / {units(s?.jitter,' ms')}
          {s?.speed_median!=null&&<small className="q-download" title="时段内下载速度中位数">↓ {s.speed_median} Mbps</small>}
        </span>
        <span>{s?.comparisons>0?units(s.changes,' 次'):'—'}</span>
        <span className="q-graph"><Trend stats={s} days={days} data={data}/><small>{last?'最近 '+fmt(last.at):'尚未检查'}</small></span><ChevronRight size={15}/>
        </button>
      </RouteMenu>
    })}
    {!rows.length&&<div className="q-empty">{empty}</div>}
  </div>;
}

export default function Quality({days,setDays,refresh,notify,profiles,onFavorite,favoritePending}){
  const [data,setData]=useState(null);
  const [source,setSource]=useState('');
  const [query,setQuery]=useState('');
  const [order,setOrder]=useState('quality');
  const [metric,setMetric]=useState('all');
  const [editing,setEditing]=useState(false);
  const [selected,setSelected]=useState('');
  const [fetchError,setFetchError]=useState('');
  const [error,setError]=useState('');
  const [busy,setBusy]=useState(false);
  const [revision,reload]=useState(0);
  useEffect(()=>{
    const abort=new AbortController();
    let timer;
    async function load(){
      try {
        const get=key=>api('/api/quality?days='+days+(key?'&node='+encodeURIComponent(key):''),undefined,
          {signal:AbortSignal.any([abort.signal,AbortSignal.timeout(15000)])});
        const [overview,detail]=await Promise.all([get(),selected?get(selected):null]);
        if(abort.signal.aborted)return;
        setFetchError('');
        setData({...overview,days,detail:detail?.rows[0]});
        if(selected&&!detail?.rows[0]){setSelected('');notify('这条线路已移除')}
      }catch(e){if(!abort.signal.aborted)setFetchError(e.message)}
      if(!abort.signal.aborted)timer=setTimeout(load,selected?1800:5000);
    }
    load();
    return ()=>{abort.abort();clearTimeout(timer)};
  },[days,revision,selected,notify]);
  async function submit(path,body){
    setBusy(true);setError('');
    try{
      await api(path,body);
      if(body.quality){setEditing(false);notify(body.quality.enabled?'监控计划已开启':'已保存，监控已暂停');refresh()}
      reload(x=>x+1);
    }catch(e){setError(e.message)}
    finally{setBusy(false)}
  }
  async function changeFavorite(row){
    if(favoritePending(row.id))return;
    const saved=await onFavorite(row);
    if(!saved)return;
    setData(current=>({...current,rows:current.rows.map(item=>{
      if(item.id!==row.id)return item;
      const next={...item,favorite:!row.favorite};
      return {...next,minutes:period(current.plan,next)};
    })}));
    reload(x=>x+1);
  }
  const save=quality=>submit('/api/settings',{quality});
  const close=()=>{setEditing(false);setSelected('');setError('')};
  if(!data)return <main className="r-main" role="status">{fetchError||'正在读取监控记录…'}</main>;
  const {plan,active,limited}=data;
  const monitored=data.rows.filter(r=>r.minutes);
  const favorites=monitored.filter(r=>r.favorite);
  const favoriteSources=new Set(favorites.map(r=>r.profile_id));
  const onlyFavorites=source.startsWith('favorites:');
  const profileId=onlyFavorites?source.slice('favorites:'.length):source;
  const scope=(onlyFavorites?favorites:monitored).filter(r=>!profileId||r.profile_id===profileId);
  const empty=onlyFavorites&&!scope.length?'当前范围内暂无收藏，点击线路前的爱心即可收藏。':'没有匹配的线路';
  const sampled=scope.filter(r=>r.stats?.last);
  const failed=sampled.filter(r=>r.stats.last.status==='down');
  const working=data.rows.find(r=>r.id===active);
  const metrics=[['all','监控范围',scope],['sampled','已有记录',sampled],['down','最近未连通',failed],
    ['changed','IP 有变化',sampled.filter(r=>r.stats.changes>0)]];
  const subset=metrics.find(([key])=>key===metric)[2];
  const filtered=subset.filter(r=>[r.profile,r.name,r.stats?.ip].join(' ').toLowerCase().includes(query.trim().toLowerCase()));
  function sortValue(row){
    const stats=row.stats;
    switch(order){
      case 'overall': return row.rating?.overall ?? -1;
      case 'purity': return row.rating?.purity ?? -1;
      case 'issues': return stats?.last?.status==='down'?3:stats?.last?.status==='unknown'?2:0;
      case 'ip': return stats?.changes || 0;
      case 'recent': return stats?.last?.at || 0;
      default: return stats?.score ?? -1;
    }
  }
  filtered.sort((a,b)=>{
    const left=sortValue(a), right=sortValue(b);
    if(left!==right || left<0 || (order!=='quality' && order!=='overall'))return right-left;
    return b.stats.first-a.stats.first;
  });
  const starts=filtered.map(row=>row.stats?.start).filter(Boolean);
  const earliest=starts.length?Math.min(...starts):null;
  let coverage=earliest?'最早记录 '+fmt(earliest):'';
  if(earliest && data.days>1 && data.now-earliest<=86400)coverage='记录均在近 24 小时内';
  else if(earliest && data.days===30 && data.now-earliest<=7*86400)coverage='记录均在近 7 天内';
  const issue=error||fetchError||data.error;
  const progress=working?'正在检查 '+working.name:!plan.enabled?'已暂停':limited?'今日预算已用完':!monitored.length?'请选择线路':
    monitored.some(r=>!r.stats?.last)?'正在采样':'按计划检查';
  return <>
    <header className="r-header q-header"><h1>质量监控</h1>
      <div className="q-actions"><B icon={Settings} variant="ghost" onClick={()=>{setError('');setEditing(true)}}>监控设置</B>
      <B variant={plan.enabled?'secondary':'primary'} icon={plan.enabled?Pause:Play} isDisabled={busy||(!plan.enabled&&!monitored.length)}
         onClick={()=>save({...plan,enabled:!plan.enabled})}>{plan.enabled?'暂停监控':'开始监控'}</B></div>
    </header>
    <main className="r-main q-main">
      <div className="q-toolbar"><Segments label="统计时段" value={days} onChange={setDays} options={ranges}/>
        <div className="q-controls"><label className="q-search"><Search size={15}/><input aria-label="搜索监控线路" placeholder="搜索线路或 IP" value={query} onChange={e=>setQuery(e.target.value)}/></label>
          <select aria-label="筛选订阅" value={source} onChange={e=>{setSource(e.target.value);setMetric('all')}}>
            <option value="">全部订阅</option>
            <option value="favorites:">收藏节点（{favorites.length}）</option>
            <optgroup label="按订阅查看">{profiles.map(p=><option key={p.id} value={p.id}>{p.name}</option>)}</optgroup>
            <optgroup label="只看该订阅的收藏">{profiles.filter(p=>favoriteSources.has(p.id)||source==='favorites:'+p.id).map(p=>
              <option key={p.id} value={'favorites:'+p.id}>{p.name} · 收藏</option>)}</optgroup>
          </select>
          <label className="q-sort">排序
            <select aria-label="监控排序" value={order} onChange={e=>setOrder(e.target.value)}>
              {Object.entries(sortNames).map(([id,name])=><option key={id} value={id}>{name}</option>)}
            </select>
          </label>
        </div>
      </div>
      <section className="q-panel">
        <div className="q-flex q-status"><span role="status"><Activity size={17} className={working?'q-pulse':''}/>{progress}</span>
          <span className="q-muted">今日估算 {(data.used/1000000).toFixed(2)} / {plan.daily_mb} MB</span>
        </div>
        <div className="q-flex q-overview">{metrics.map(([key,label,rows])=>
          <button key={key} aria-pressed={metric===key} onClick={()=>{setMetric(key===metric?'all':key)}}>
            {label} <strong className={key==='down'&&rows.length?'q-bad':''}>{rows.length}</strong>
          </button>)}
        </div>
      </section>
      {issue&&<p className="q-warning" role="alert">{issue}</p>}
      {!plan.enabled&&!monitored.some(r=>r.stats?.last)&&<p className="q-muted">开启后按计划检查，退出云鉴后停止。不会切换当前线路。</p>}
      <div className="q-flex"><h2>监控线路 <small>{filtered.length}</small>
        <small>{days!==data.days?'正在更新…':coverage}</small></h2>
        <TrendLegend/>
      </div>
      <QualityList rows={filtered} order={order} empty={empty} notify={notify} onFavorite={changeFavorite} favoritePending={favoritePending} data={data} days={data.days} open={id=>{setSelected(id);setError('')}}/>
    </main>
    {editing&&<Plan data={data} profiles={profiles} onClose={close} busy={busy} error={error} onSave={save}/>}
    {selected&&data.detail?.id===selected&&<Details row={data.detail} order={order} rank={filtered.findIndex(r=>r.id===selected)+1} days={data.days} data={data} onClose={close}
      busy={busy} error={issue} probe={speed=>submit('/api/quality/check',{node_id:selected,speed})}/>}
  </>;
}
