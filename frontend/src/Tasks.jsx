import React, {useEffect, useState} from 'react';
import {ProgressBar} from '@astryxdesign/core/ProgressBar';
import {LoaderCircle, CircleAlert, Clock3} from 'lucide-react';
import {api} from './api.js';
import {B, fmt} from './shared.jsx';

const STAGES = {
  retry_wait: '等待重试', network: '准备连接', starting: '启动引擎', connectivity: '测试连接',
  connectivity_retry: '测试备用站', node_dns: '解析入口', dns: '解析检测站', risk_wait: '等待评分',
  claude_trust: '查 Claude 信用', risk: '查 IP 与纯净度', diagnosis: '诊断异常', cleanup: '收尾',
};
const OUTCOMES = {
  ok: '取得评分', entry_dns: '未取得服务器地址', not_checked: '未检测',
  connection_timeout: '连接超时', score_timeout: '评分超时', score_unavailable: '未取得评分', other: '异常',
};
const logTime = new Intl.DateTimeFormat('zh-CN', {
  month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false,
});

function TaskLog({entries, error}) {
  return <section aria-label="检测日志" className="task-log">
    {error && <p className="production-service-note" role="status">{error}</p>}
    {entries === null && !error && <p className="r-note">读取日志中…</p>}
    {entries?.length === 0 && <p className="r-note">暂无日志。</p>}
    {entries?.length > 0 && <ol>{entries.map((entry, index) => (
      <li key={`${entry.at}:${index}`}>
        <header>
          <span>{[entry.profile, entry.line].filter(Boolean).join(' · ')}</span>
          <time>{logTime.format(entry.at * 1000)}</time>
        </header>
        <p className={`task-log-${entry.level}`}>{entry.message}{entry.elapsed > 0 && ` · ${Math.round(entry.elapsed)}s`}</p>
      </li>
    ))}</ol>}
  </section>;
}

function isListPending(state, row) {
  return row.active || row.queued > 0 || row.syncing || row.sync_queued ||
    (!state.settings.paused && row.enabled && row.remaining > 0);
}

export function TasksPanel({state, error, receivedAt, refresh, onClear, pendingRequest, onViewSource, onClose}) {
  const [showLog, setShowLog] = useState(false);
  const [entries, setEntries] = useState(null);
  const [logError, setLogError] = useState('');
  const [action, setAction] = useState('');
  const [feedback, setFeedback] = useState('');

  const activity = state.activity;
  const lists = activity.lists || [];
  const isPending = row => isListPending(state, row);
  const elapsedSincePoll = Math.max(0, (Date.now() - receivedAt) / 1000);
  const elapsed = Math.floor((activity.elapsed_seconds || 0) + elapsedSincePoll);
  const syncingFor = Math.floor((activity.sync_elapsed_seconds || 0) + elapsedSincePoll);
  const coolingFor = Math.max(0, Math.ceil(activity.cooldown_until - Date.now() / 1000));
  const cooling = coolingFor > 0;
  const coolingTime = `${Math.floor(coolingFor / 60)}:${String(coolingFor % 60).padStart(2, '0')}`;
  const stageLabel = STAGES[activity.stage?.stage] || (activity.active_kind === 'latency' ? '复测延迟' : '检测中');
  const stage = activity.stage?.retrying && activity.stage.stage !== 'retry_wait' ? `第 2 次 · ${stageLabel}` : stageLabel;
  const profileName = id => state.profiles.find(p => p.id === id)?.name || '其他列表';
  const ordered = [...lists].sort((a, b) => Number(isPending(b)) - Number(isPending(a)));
  const hasQueue = activity.queued.length > 0 || activity.batch_profiles?.length > 0;

  useEffect(() => {
    if (!showLog) return;
    let alive = true, loading = false;
    async function loadLogs() {
      if (loading) return;
      loading = true;
      try {
        const rows = await api('/api/task-log', undefined, {signal: AbortSignal.timeout(8000)});
        if (alive) { setEntries(rows); setLogError(''); }
      } catch {
        if (alive) setLogError('日志暂时无法读取，正在重试。');
      } finally { loading = false; }
    }
    loadLogs();
    const timer = setInterval(loadLogs, 2000);
    return () => { alive = false; clearInterval(timer); };
  }, [showLog]);

  function status(row) {
    if (error) return '暂未更新';
    if (row.syncing) return '同步中';
    if (row.active) return stage;
    if (row.sync_queued) return '等待同步';
    if (isPending(row) && cooling) return '冷却中';
    if (row.queued) return `${row.queued} 条排队`;
    if (isPending(row)) return '待检测';
    if (!row.checked_at) return '未检测';
    return row.remaining ? '待复查' : '完成';
  }

  async function handleIssues(row) {
    if (action) return;
    setAction(row?.profile_id || 'ack');
    setFeedback('');
    try {
      const {queued} = await api('/api/retry-issues', {profile_id: row.profile_id, node_ids: row.issues.map(i => i.id)});
      setFeedback(queued ? `${row.name}：${queued} 条已排队重试` : '无需重复排队');
      await refresh();
    } catch (err) {
      setFeedback(err.message);
    } finally { setAction(''); }
  }

  return <div className="production-tasks">
    <div style={{display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 10, flexWrap: 'wrap'}}>
      <div className="q-segment">
        <button type="button" aria-pressed={!showLog} onClick={() => setShowLog(false)}>进度</button>
        <button type="button" aria-pressed={showLog} onClick={() => setShowLog(true)}>日志</button>
      </div>
      {hasQueue && (
        <B variant="ghost" isDisabled={pendingRequest || !!error} onClick={onClear}>清空排队</B>
      )}
    </div>

    {feedback && <p className="task-action-feedback" role="status">{feedback}</p>}
    {error && <p role="status" className="production-service-note">{error}</p>}
    {!error && activity.updating && <div className="production-task-now">
      <strong>{profileName(activity.updating)}</strong><span>同步中 · {syncingFor}s</span>
    </div>}
    {!error && activity.active_id && <div className="production-task-now">
      <strong>{profileName(activity.active_profile_id)}</strong><span>{stage} · {elapsed}s</span>
      <p>{activity.active_name}</p>
    </div>}
    {!error && cooling && <p className="production-service-note">{activity.message || '等待自动重试'} · 剩余 {coolingTime}</p>}

    {showLog ? <TaskLog entries={entries} error={logError}/> : <>
      {!lists.length && <p className="r-note">暂无列表。</p>}
      {ordered.map(row => (
        <article key={row.profile_id} className="production-task-list" data-task-profile={row.profile_id}>
          <header>
            <button type="button" onClick={() => { onClose?.(); onViewSource?.(row.profile_id); }}>{row.name}</button>
            <span>{status(row)}</span>
          </header>
          <div className="production-coverage">
            <span>{row.checked_at || isPending(row) ? `近 24h 已查 ${row.completed} / ${row.total}` : '尚未检测'}</span>
          </div>
          {Object.entries(OUTCOMES).filter(([key]) => row.outcomes?.[key] > 0).map(([key, label]) => (
            <p className="task-outcome" key={key}>{row.outcomes[key]} 条{label}</p>
          ))}
          {row.issues?.length > 0 && (
            <div className="task-issue-actions">
              <details>
                <summary>异常线路 ({row.issues.length})</summary>
                <ul>{row.issues.map(i => <li key={i.id}><strong>{i.name}</strong><span>{i.reason}</span></li>)}</ul>
              </details>
              <B variant="secondary" isDisabled={!!action || !!error} onClick={() => handleIssues(row)}>重试</B>
            </div>
          )}
          {!error && isPending(row) && !row.syncing && !row.sync_queued && row.remaining > 0 && (
            <ProgressBar label={`${row.name}检测进度`} isLabelHidden value={row.completed} max={Math.max(1, row.total)}/>
          )}
          {row.checked_at && <small>最近 {fmt(row.checked_at)}{row.skipped > 0 ? ` · ${row.skipped} 条不支持` : ''}</small>}
        </article>
      ))}
    </>}
  </div>;
}

export default function Tasks({state, error, onOpenLogs}) {
  const activity = state.activity;
  const lists = activity.lists || [];
  const busy = lists.some(row => isListPending(state, row)) || !!activity.active_id || !!activity.updating;
  const coolingFor = Math.max(0, Math.ceil(activity.cooldown_until - Date.now() / 1000));
  const cooling = coolingFor > 0;
  const coolingTime = `${Math.floor(coolingFor / 60)}:${String(coolingFor % 60).padStart(2, '0')}`;
  const running = Boolean(!error && (activity.active_id || activity.updating));

  const showPill = Boolean(error || running || cooling || busy);
  if (!showPill) return null;

  let pillText = '排队中', Icon = Clock3, tone = 'idle';
  if (error) {
    pillText = '未响应'; Icon = CircleAlert; tone = 'error';
  } else if (running) {
    pillText = activity.updating ? '同步中' : activity.stage?.retrying ? '重试中' : '检测中';
    Icon = LoaderCircle; tone = 'running';
  } else if (cooling) {
    pillText = `冷却 ${coolingTime}`; Icon = Clock3; tone = 'warning';
  }

  return (
    <button type="button" className={`cl-task-pill task-${tone}`}
      aria-label="检测进度" aria-haspopup="dialog" title={`查看检测进度与日志 · ${pillText}`}
      onClick={onOpenLogs}>
      <Icon size={14} strokeWidth={1.8}/>
      <span>{pillText}</span>
    </button>
  );
}
