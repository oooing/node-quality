import React, {useEffect, useState} from 'react';
import {Dialog} from '@astryxdesign/core/Dialog';
import {ArrowRight, ArrowRightLeft, X} from 'lucide-react';
import {api} from './api.js';
import {B, IB, parseNodeName} from './shared.jsx';
import {Segments, ranges} from './Quality.jsx';
import './switch-history.css';

const states = {
  starting: '正在读取本机 Clash…',
  inactive: '本机 AI 流量当前未使用云鉴主备',
  unavailable: '暂时无法读取本机 Clash，恢复后自动继续记录',
  empty: '本机主备组暂无可用节点',
  pending: '正在核对 Clash 的主备清单',
};
const descriptions = {
  down: '主线检测失败',
  up: '主线恢复',
  return: '回切主线',
  manual: '手动指定',
  selected: '选中主线',
  plan: '清单变更',
};

function dateText(at) {
  return new Date(at * 1000).toLocaleDateString('zh-CN', {year: 'numeric', month: 'long', day: 'numeric'});
}

function timeText(at) {
  return new Date(at * 1000).toLocaleTimeString('zh-CN', {hour12: false});
}

function duration(start, end) {
  const seconds = Math.max(0, Math.round(end - start));
  if (seconds < 60) return seconds + ' 秒';
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) return minutes + ' 分钟' + (seconds % 60 ? ' ' + seconds % 60 + ' 秒' : '');
  return Math.floor(minutes / 60) + ' 小时' + (minutes % 60 ? ' ' + minutes % 60 + ' 分钟' : '');
}

function ConnectionState({status}) {
  if (status.state !== 'active') return <p>{states[status.state]}</p>;
  const {title} = parseNodeName(status.current);
  return <div className="switch-current">
    <span>本机 Clash 当前选线</span>
    <b title={status.current}>{title}</b>
    {status.healthy === false && <span className="switch-warning">主线检测失败</span>}
    {status.healthy == null && <span>主线检测结果待确认</span>}
  </div>;
}

function Record({event}) {
  const title = event.kind === 'backup' ? '切至备用 ' + event.position : descriptions[event.kind];
  const prevTitle = event.previous ? parseNodeName(event.previous).title : '';
  const nodeTitle = parseNodeName(event.node).title;
  return <li data-kind={event.kind}>
    <time dateTime={new Date(event.at * 1000).toISOString()}>{timeText(event.at)}</time>
    <strong>{title}</strong>
    <div className="switch-path">
      {event.previous && <>
        <span title={event.previous}>{prevTitle}</span>
        <ArrowRight size={14} aria-label="切换到"/>
      </>}
      <b title={event.node}>{nodeTitle}</b>
      {event.down_at != null && <span>异常持续 {duration(event.down_at, event.at)}</span>}
    </div>
  </li>;
}

function Timeline({days, close}) {
  const [period, setPeriod] = useState(days);
  const [cursors, setCursors] = useState([]);
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  const cursor = cursors.at(-1);

  useEffect(() => {
    const controller = new AbortController();
    const {signal} = controller;
    let timer;
    async function read() {
      try {
        if (document.hidden) return;
        const path = '/api/ai-switches?days=' + period + (cursor ? '&before=' + cursor : '');
        const snapshot = await api(path, undefined, {signal});
        if (!signal.aborted) {
          setData(snapshot);
          setError('');
        }
      } catch (e) {
        if (!signal.aborted) setError(e.message);
      } finally {
        if (!signal.aborted) timer = setTimeout(read, 5000);
      }
    }
    read();
    return () => {controller.abort(); clearTimeout(timer);};
  }, [period, cursor]);

  function changePage(next, range = period) {
    if (range === period && next.at(-1) === cursor) return;
    setData(null);
    setError('');
    setCursors(next);
    setPeriod(range);
  }

  const dates = new Map();
  for (const event of data?.events || []) {
    const date = dateText(event.at);
    if (!dates.has(date)) dates.set(date, []);
    dates.get(date).push(event);
  }
  return <Dialog isOpen onOpenChange={open => !open && close()} padding={0} width={790}
    className="r-dialog production-dialog q-sheet switch-dialog" aria-labelledby="switch-title">
    <div className="r-dialog-head">
      <h2 id="switch-title">切换记录</h2>
      <IB icon={X} label="关闭" onClick={close}/>
    </div>
    <div className="switch-tools">
      <div role="status">{error ? <p className="q-bad">{error}</p> :
        data ? <ConnectionState status={data.status}/> : '正在读取…'}</div>
      <Segments label="记录时段" options={ranges} value={period} onChange={value => changePage([], value)}/>
    </div>
    <div key={period + '-' + cursor} className="r-dialog-body q-content switch-log">
      {data && !dates.size && <div className="switch-empty">
        <ArrowRightLeft size={23} strokeWidth={1.6} aria-hidden="true"/>
        <b>{cursor ? '没有更早的记录' : '本时段暂无记录'}</b>
        {data.status.since && <span>本次记录开始于 {dateText(data.status.since)} {timeText(data.status.since)}</span>}
      </div>}
      {Array.from(dates, ([date, items]) => <section key={date}>
        <h3>{date}</h3>
        <ol>{items.map(event => <Record key={event.id} event={event}/>)}</ol>
      </section>)}
    </div>
    <div className="r-dialog-foot">
      <small>失败和恢复按 Clash 检测时间显示，切换按云鉴观察时间显示。约每 5 秒读取一次，退出期间不补记。</small>
      {(cursor || data?.more) && <div className="switch-pages">
        <B variant="ghost" isDisabled={!cursor} onClick={() => changePage(cursors.slice(0, -1))}>上一页</B>
        <B variant="ghost" isDisabled={!data?.more} onClick={() => changePage([...cursors, data.events.at(-1).id])}>下一页</B>
      </div>}
    </div>
  </Dialog>;
}

export function SwitchHistory({days, variant = 'ghost'}) {
  const [open, setOpen] = useState(false);
  return <>
    <B variant={variant} icon={ArrowRightLeft} onClick={() => setOpen(true)}>切换记录</B>
    {open && <Timeline days={days} close={() => setOpen(false)}/>}
  </>;
}
