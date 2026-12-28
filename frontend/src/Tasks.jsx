import React, {useEffect, useState} from 'react';
import {Dialog} from '@astryxdesign/core/Dialog';
import {ProgressBar} from '@astryxdesign/core/ProgressBar';
import {Activity, History, X, LoaderCircle, CircleCheck, CircleAlert, Clock3} from 'lucide-react';
import {api} from './api.js';
import {B, IB, fmt} from './shared.jsx';

const STAGES = {
  retry_wait: '首次连接超时，等待重试',
  network: '准备连接', starting: '启动检测引擎', connectivity: '测试连接',
  connectivity_retry: '测试备用网站', node_dns: '查找线路服务器地址', dns: '查找检测网站地址', risk_wait: '等待评分查询',
  claude_trust: '查询 Claude 信用', risk: '查询 IP 和风险', diagnosis: '诊断连接问题', cleanup: '结束检测',
};
const OUTCOMES = {
  ok: '取得评分', entry_dns: '未能检测：未取得服务器真实地址',
  not_checked: '未能检测：请查看日志', connection_timeout: '连接超时',
  score_timeout: '已连通，评分超时', score_unavailable: '已连通，未取得评分',
  other: '检测未通过：请查看日志',
};
const logTime = new Intl.DateTimeFormat('zh-CN', {
  month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false,
});

function TaskLog({entries, error}) {
  return <section aria-label="检测日志" className="task-log">
    {error && <p className="production-service-note" role="status">{error}</p>}
    {entries === null && !error && <p className="r-note">正在读取日志…</p>}
    {entries?.length === 0 && <p className="r-note">暂无日志。开始检测后可在这里查看。</p>}
    {entries?.length > 0 && <ol>{entries.map((entry, index) =>
      <li key={`${entry.at}:${index}`}>
        <header><time>{logTime.format(entry.at * 1000)}</time>
          <span>{[entry.profile, entry.line].filter(Boolean).join(' · ')}</span></header>
        <p className={`task-log-${entry.level}`}>{entry.message}{entry.elapsed > 0 && ` · ${Math.round(entry.elapsed)} 秒`}</p>
      </li>
    )}</ol>}
  </section>;
}

export default function Tasks({state, error, receivedAt, refresh, onClear, pendingRequest, onViewSource}) {
  const [open, setOpen] = useState(false);
  const [showLog, setShowLog] = useState(false);
  const [entries, setEntries] = useState(null);
  const [logError, setLogError] = useState('');
  const [action, setAction] = useState('');
  const [feedback, setFeedback] = useState('');
  const activity = state.activity;
  const lists = activity.lists || [];
  const pending = row => row.active || row.queued > 0 || row.syncing || row.sync_queued ||
    (!state.settings.paused && row.enabled && row.remaining > 0);
  const busy = lists.some(pending) || !!activity.active_id || !!activity.updating;
  const elapsedSincePoll = Math.max(0, (Date.now() - receivedAt) / 1000);
  const elapsed = Math.floor((activity.elapsed_seconds || 0) + elapsedSincePoll);
  const syncingFor = Math.floor((activity.sync_elapsed_seconds || 0) + elapsedSincePoll);
  const coolingFor = Math.max(0, Math.ceil(activity.cooldown_until - Date.now() / 1000));
  const cooling = coolingFor > 0;
  const coolingTime = `${Math.floor(coolingFor / 60)}:${String(coolingFor % 60).padStart(2, '0')}`;
  const counts = activity.round_counts || {};
  const issueAt = Math.max(activity.issue_at || 0, activity.other_issue_at || 0);
  const unread = issueAt > (state.settings.issues_read_at || 0);
  const activeRow = lists.find(row => row.profile_id === activity.active_profile_id);
  const running = Boolean(!error && (activity.active_id || activity.updating));
  let title = '检测记录', icon = History, tone = 'idle';
  if (error) {
    title = '服务未响应'; icon = CircleAlert; tone = 'error';
  } else if (running) {
    title = activity.updating ? '同步中' : activity.stage?.retrying ? '重试中' : '检测中';
    icon = LoaderCircle; tone = 'running';
  } else if (cooling) {
    title = '等待重试'; icon = Clock3; tone = 'warning';
  } else if (busy) {
    title = '等待检测'; icon = Clock3;
  } else if (unread) {
    title = '检测有异常';
    icon = CircleAlert; tone = counts.ok ? 'warning' : 'error';
  } else if (counts.ok && !issueAt) {
    title = '检测完成'; icon = CircleCheck; tone = 'success';
  }
  const stageLabel = STAGES[activity.stage?.stage] || (activity.active_kind === 'latency' ? '复测延迟' : '检测中');
  const stage = activity.stage?.retrying && activity.stage.stage !== 'retry_wait' ? `第 2 次 · ${stageLabel}` : stageLabel;
  const profileName = id => state.profiles.find(profile => profile.id === id)?.name || '其他列表';
  const lastResult = lists.map(row => row.checked_at).filter(Boolean).sort((a, b) => Date.parse(b) - Date.parse(a))[0];
  const ordered = [...lists].sort((a, b) => Number(pending(b)) - Number(pending(a)));

  useEffect(() => {
    if (!open || !showLog) return;
    let alive = true;
    let loading = false;
    async function loadLogs() {
      if (loading) return;
      loading = true;
      try {
        const rows = await api('/api/task-log', undefined, {signal: AbortSignal.timeout(8000)});
        if (alive) { setEntries(rows); setLogError(''); }
      } catch {
        if (alive) setLogError('日志暂时无法读取，正在重试。');
      } finally {
        loading = false;
      }
    }
    loadLogs();
    const timer = setInterval(loadLogs, 2000);
    return () => { alive = false; clearInterval(timer); };
  }, [open, showLog]);

  function status(row) {
    if (error) return '暂未更新';
    if (row.syncing) return '同步中';
    if (row.active) return stage;
    if (row.sync_queued) return '等待同步';
    if (pending(row) && cooling) return '等待重试';
    if (row.queued) return `${row.queued} 条排队`;
    if (pending(row)) return '等待检测';
    if (!row.checked_at) return '尚未检测';
    return row.remaining ? '有待检测线路' : '检测完成';
  }

  async function handleIssues(row) {
    if (action) return;
    setAction(row?.profile_id || 'ack');
    setFeedback('');
    try {
      if (row) {
        const {queued} = await api('/api/retry-issues', {profile_id: row.profile_id, node_ids: row.issues.map(issue => issue.id)});
        setFeedback(queued ? `${row.name}：${queued} 条线路已排队重试。` : '没有需要重复排队的线路。');
      } else {
        await api('/api/settings', {issues_read_at: issueAt});
        setOpen(false);
      }
      await refresh();
    } catch (err) {
      setFeedback(err.message);
    } finally {
      setAction('');
    }
  }

  return <>
    <IB label="检测记录" variant="secondary" className={`production-task-trigger task-${tone}`}
       icon={icon} onClick={() => { setShowLog(false); setFeedback(''); setOpen(true); }} aria-haspopup="dialog" aria-description={title} title={running && activeRow ? `检测记录 · ${activeRow.name} · ${stage}` : title==='检测记录'?title:`检测记录 · ${title}`}/>
    <Dialog isOpen={open} onOpenChange={setOpen} padding={0} width={560}
            className="r-dialog production-dialog" aria-labelledby="task-title">
      <div className="r-dialog-head"><h2 id="task-title">{busy ? '检测任务' : '检测记录'}</h2>
        <IB label="关闭任务" icon={X} onClick={() => setOpen(false)}/></div>
      <div className="r-dialog-body production-tasks">
        {error && <p role="status" className="production-service-note">{error} 最近响应 {String(logTime.format(receivedAt))}。</p>}
        {!error && activity.updating && <div className="production-task-now">
          <strong>{profileName(activity.updating)}</strong><span>同步中 · {syncingFor} 秒</span>
          {syncingFor >= 60 && <p>这次同步耗时较长，可查看日志确认开始时间。</p>}
        </div>}
        {!error && activity.active_id && <div className="production-task-now">
          <strong>{profileName(activity.active_profile_id)}</strong><span>{stage} · {elapsed} 秒</span><p>{activity.active_name}</p>
        </div>}
        {!error && cooling && <p className="production-service-note">{activity.message || '等待自动重试。'} 剩余 {coolingTime}。</p>}
        {!cooling && activity.message && <p className="production-service-note">{activity.message}</p>}
        {!showLog && lists.length > 0 && <p>近 24 小时 · 已检查 {lists.reduce((sum, row) => sum + row.completed, 0)} 条线路</p>}
        {lastResult && <p className="task-last-result">最近一次检查 {logTime.format(Date.parse(lastResult))}</p>}
        {showLog ? <TaskLog entries={entries} error={logError}/> : <>
          {!lists.length && <p className="r-note">添加列表后，可在这里查看检测进度。</p>}
          {ordered.map(row => <article key={row.profile_id} className="production-task-list" data-task-profile={row.profile_id}>
            <header><button onClick={() => { setOpen(false); onViewSource(row.profile_id); }}>{row.name}</button><span>{status(row)}</span></header>
            <div className="production-coverage">
              <span>{row.checked_at || pending(row) ? `已检查 ${row.completed} / ${row.total}` : '尚无检测记录'}</span>
            </div>
            {Object.entries(OUTCOMES).filter(([key]) => row.outcomes?.[key] > 0).map(([key, label]) =>
              <p className="task-outcome" key={key}>{row.outcomes[key]} 条{label}</p>)}
            {row.issues?.length > 0 && <div className="task-issue-actions">
              <details>
                <summary>查看异常线路（{row.issues.length}）</summary>
                <ul>{row.issues.map(issue => <li key={issue.id}><strong>{issue.name}</strong><span>{issue.reason}</span></li>)}</ul>
              </details>
              <B variant="secondary" isDisabled={!!action || !!error} onClick={() => handleIssues(row)}>重试 {row.issues.length} 条</B>
            </div>}
            {!error && pending(row) && !row.syncing && !row.sync_queued && row.remaining > 0 &&
              <ProgressBar label={`${row.name}检测进度`} isLabelHidden value={row.completed} max={Math.max(1, row.total)}/>}
            {row.checked_at && <small>最近检查 {fmt(row.checked_at)}</small>}
            {row.skipped > 0 && <small> · {row.skipped} 条不支持检测</small>}
          </article>)}
        </>}
      </div>
      <div className="r-dialog-foot task-dialog-actions">
        {feedback && <p className="task-action-feedback" role="status">{feedback}</p>}
        <B variant="secondary" icon={showLog ? Activity : History} onClick={() => setShowLog(value => !value)}>{showLog ? '查看进度' : '查看日志'}</B>
        {(activity.queued.length > 0 || activity.batch_profiles?.length > 0) &&
          <B variant="ghost" isDisabled={pendingRequest || !!error} onClick={onClear}>清空排队</B>}
        {unread && !error ? <B variant="primary" isDisabled={!!action} onClick={() => handleIssues(null)}>标记已读</B>
          : <B variant="primary" onClick={() => setOpen(false)}>完成</B>}
      </div>
    </Dialog>
  </>;
}
