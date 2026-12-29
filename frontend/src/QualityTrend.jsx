import React, {useEffect, useRef, useState} from 'react';
import {Tooltip} from '@astryxdesign/core/Tooltip';
import './quality-trend.css';

const labels = ['无记录', '正常', '重试成功', '偶发失败', '连续失败'];
const zone = 'Asia/Shanghai';
const calendar = new Intl.DateTimeFormat('zh-CN', {timeZone: zone, month: '2-digit', day: '2-digit'});
const timestamp = new Intl.DateTimeFormat('zh-CN', {
  timeZone: zone, month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hourCycle: 'h23'
});
export const monitorTime = value => value
  ? timestamp.format(new Date(typeof value === 'number' ? value * 1000 : value))
  : '尚未检测';
const clock = new Intl.DateTimeFormat('zh-CN', {
  timeZone: zone, hour: '2-digit', minute: '2-digit', second: '2-digit', hourCycle: 'h23'
});
const date = at => calendar.format(at * 1000);
const time = at => clock.format(at * 1000);
const day = 86400;

export function TrendLegend({days}) {
  return <div className="q-legend">
    {[1, 2, 3, 4, 0].map(level => <span key={level} data-level={level}>{labels[level]}</span>)}
    {days === 30 && <span className="q-half-key" title="满格表示 24 个小时都有有效记录，半格表示只有部分小时有记录">部分时段</span>}
  </div>;
}

export function TrendHeader({data, days}) {
  if (days !== 30) return <span>连通记录</span>;
  const end = data.trend_end;
  return <span className="q-month-header" title="连通记录 · 北京时间，每格 1 天">
    <span>{date(end - 30 * day)}</span><span>连通记录</span><span>{date(end - day)}</span>
  </span>;
}

function TrendInfo({stats, start, end, now, monthly, index, level, keepOpen, hide}) {
  const dayLabel = date(start);
  function local(at, seconds = true) {
    const prefix = date(at) === dayLabel ? '' : date(at) + ' ';
    return prefix + (seconds ? time(at) : time(at).slice(0, 5));
  }
  const [normal, retry, failed, unknown] = stats?.trend_counts?.[index] || [0, 0, 0, 0];
  const span = stats?.trend_spans?.[index];
  const hours = stats?.trend_hours?.[index];
  const events = stats?.trend_events?.[index] || [];
  const coverage = hours === 24 ? '每小时有记录' : hours ? '部分时段' : '无有效记录';
  const period = monthly ? (end > now ? '今天 · 截至 ' + local(now, false) : coverage)
    : local(start, false) + ' – ' + local(end, false);
  return <span className="q-trend-info" onPointerEnter={keepOpen} onPointerLeave={hide}
    onClick={event => event.stopPropagation()}>
    <strong>{dayLabel}　{period}</strong>
    {monthly && hours > 0 && <span>{hours} 个小时有记录
      {span && (span[0] === span[1] ? ' · ' + local(span[0]) : ' · 首末 ' + local(span[0]) + ' – ' + local(span[1]))}
    </span>}
    {normal + retry + failed > 0 && <span>正常 {normal} · 重试成功 {retry} · 失败 {failed}</span>}
    {unknown > 0 && <span>未确认 {unknown} 次</span>}
    {!level && <span>{unknown ? '没有有效结果' : '这段时间没有检测记录'}</span>}
    {events.map(({times, recovered, consecutive}, i) => <span className="q-incident" key={i}>
      <span><b>{consecutive ? '连续失败' : '偶发失败'}</b>{times.map(at => local(at)).join('、')}</span>
      <span>{recovered ? '测到恢复　' + local(recovered) : '尚未测到恢复'}</span>
    </span>)}
  </span>;
}

export function Trend({stats, days, data, showDates = false, className = '', stopClick = false}) {
  const [index, setIndex] = useState(null);
  const anchor = useRef(null);
  const hideTimer = useRef(null);
  const keepOpen = () => clearTimeout(hideTimer.current);
  function hide() {
    keepOpen();
    hideTimer.current = setTimeout(() => setIndex(null), 160);
  }
  useEffect(() => () => clearTimeout(hideTimer.current), []);
  const weekly = days === 7;
  const monthly = days === 30;
  const levels = stats?.trend || Array(days === 1 ? 24 : weekly ? 28 : 30).fill(0);
  const width = days * day / levels.length;
  const now = data?.now ?? (Date.now() / 1000);
  const end = stats?.trend_end ?? data?.trend_end ?? now;
  const startOf = i => end - (levels.length - i) * width;
  const active = index !== null && index < levels.length && startOf(index) <= now;
  const cells = levels.map((level, i) => {
    if (weekly && startOf(i) > now) return <i key={i} className="q-future" aria-hidden="true"/>;
    const hours = stats?.trend_hours?.[i];
    const partial = monthly && hours > 0 && hours < 24;
    const label = date(startOf(i)) + ' ' + labels[level] + (partial ? ' · 部分时段' : '');
    return <i key={i} ref={index === i ? anchor : null} data-level={level}
      className={partial ? 'q-partial' : undefined} aria-label={label}
      onPointerEnter={() => { keepOpen(); setIndex(i); }}
      onPointerDown={() => setIndex(null)}/>;
  });
  return <>
    <span className={`${weekly ? 'q-trend q-week' : 'q-trend'}${className ? ' ' + className : ''}`}
      aria-label="连通记录" onPointerLeave={hide}
      onClick={stopClick ? e => e.stopPropagation() : undefined}>
      {weekly ? Array.from({length: 7}, (_, d) => <span className="q-day" key={d}>
        {cells.slice(d * 4, d * 4 + 4)}
        {showDates && <span className="q-day-date">{date(startOf(d * 4))}</span>}
      </span>) : cells}
      {active && <Tooltip key={index} isOpen anchorRef={anchor} delay={0}
        content={<TrendInfo stats={stats} start={startOf(index)} end={startOf(index + 1)}
          now={now} monthly={monthly} index={index} level={levels[index]} keepOpen={keepOpen} hide={hide}/>}/>}
    </span>
    {showDates && days === 1 && <span className="q-hour-dates">
      <span>{monitorTime(startOf(0))}</span><span>{monitorTime(end)}</span>
    </span>}
    {showDates && monthly && <span className="q-month-dates">
      {[0, 7, 14, 21, 29].map(i => <span key={i} style={{gridColumn: i + 1}}>{date(startOf(i))}</span>)}
    </span>}
  </>;
}
