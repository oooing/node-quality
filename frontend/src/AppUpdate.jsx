import React, {useState} from 'react';
import {ArrowUpRight, CheckCircle2, CircleAlert, Download, RefreshCw, RotateCw} from 'lucide-react';
import {api} from './api.js';
import {B, Toggle} from './shared.jsx';
import './app-update.css';

const repository = 'https://github.com/oooing/node-quality';

export function GitHubLink({desktop, releases = false}) {
  const [failed, setFailed] = useState(false);
  const url = releases ? repository + '/releases' : repository;
  async function open(event) {
    if (!desktop) return;
    event.preventDefault();
    setFailed(false);
    try {
      await api('/api/app-update', {action: releases ? 'releases' : 'repository'});
    } catch {
      setFailed(true);
    }
  }
  return <>
    <a className="app-github" href={url} target="_blank" rel="noopener noreferrer"
      title={url} onClick={open}>
      {releases ? '发布记录' : <>
        <svg width="15" height="15" viewBox="0 0 16 16" fill="currentColor" aria-hidden="true">
          <path d="M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82a7.65 7.65 0 0 1 2-.27c.68 0 1.36.09 2 .27 1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07-.01 1.93-.01 2.2 0 .21.15.46.55.38A8.013 8.013 0 0 0 16 8c0-4.42-3.58-8-8-8z"/>
        </svg>
        GitHub
      </>}
      {releases && <ArrowUpRight size={13}/>}
    </a>
    {failed && <span className="app-update-url" role="alert">请复制到浏览器打开 {url}</span>}
  </>;
}

function percent(update) {
  return update.size ? Math.min(100, Math.floor(100 * update.downloaded / update.size)) : 0;
}

export function UpdateNotice({update, open}) {
  if (!update) return null;
  const message = update.error ? '更新未完成，查看原因' : {
    available: '发现新版 V' + update.version,
    downloading: '正在下载更新 ' + percent(update) + '%',
    ready: 'V' + update.version + ' 已就绪',
    installing: '正在重启更新',
  }[update.phase];
  if (!message) return null;
  const Icon = update.error ? CircleAlert : update.phase === 'ready' ? CheckCircle2 : Download;
  return <button type="button" className={'update-notice' + (update.error ? ' has-error' : '')}
    onClick={open} aria-haspopup="dialog">
    <Icon size={14}/><span>{message}</span>
  </button>;
}

export function AppUpdatePanel({state, refresh, unsaved}) {
  const [pending, setPending] = useState(false);
  const [error, setError] = useState('');
  const update = state.app_update;
  if (!update) return <div className="app-update">
    <p>请使用 Windows 安装版检查更新。</p>
    <GitHubLink releases desktop={state.desktop}/>
  </div>;

  const {phase, automatic, version, notes, checked} = update;
  const working = pending || ['checking', 'downloading', 'installing'].includes(phase);
  const ready = phase === 'ready';
  const available = phase === 'available';
  const status = {
    idle: '尚未检查更新',
    checking: '正在检查更新…',
    unpublished: 'GitHub 暂无正式发布版',
    installed: '已更新至 V' + state.version,
    current: version === state.version ? '已是最新版本' : '当前版本高于发布版 V' + version,
    available: '发现新版 V' + version,
    downloading: '正在下载 V' + version + ' · ' + percent(update) + '%',
    ready: 'V' + version + ' 已就绪',
    installing: '正在重启云鉴…',
    error: '更新未完成',
  }[phase];
  const checkedAt = checked && new Date(checked * 1000).toLocaleString('zh-CN', {
    month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hour12: false,
  });
  async function change(action, enabled) {
    setPending(true);
    setError('');
    try {
      await api('/api/app-update', {action, enabled});
      await refresh();
    } catch (e) {
      setError(e.message);
    } finally {
      setPending(false);
    }
  }
  return <section className="app-update">
    <div className="update-row">
      <div role="status">
        <h3>{status}</h3>
        {ready ? <p>退出云鉴时自动安装，收进托盘不会安装。</p>
          : checkedAt && <p>上次检查 {checkedAt}</p>}
      </div>
      {ready ? <B variant="primary" icon={RotateCw} isDisabled={pending || unsaved}
        onClick={() => change('install')}>立即更新并重启</B>
        : available ? <B variant="primary" icon={Download} isDisabled={working}
          onClick={() => change('download')}>{update.error ? '重试下载' : '下载更新'}</B>
        : <B variant="secondary" icon={RefreshCw} isDisabled={working}
          onClick={() => change('check')}>{phase === 'error' ? '重新检查' : '检查更新'}</B>}
    </div>
    {ready && unsaved && <p>请先保存更改或等待当前操作完成，再重启更新。</p>}
    {phase === 'downloading' && <progress aria-label="下载进度" value={update.downloaded} max={update.size}/>}
    {(error || update.error) && <div className="production-error" role="alert">{error || update.error}</div>}
    {notes && <details><summary>更新说明</summary><p className="app-release-notes">{notes}</p></details>}
    <div className="update-row update-pref">
      <div>
        <h3>自动更新</h3>
        <p>{automatic ? '启动时和每天自动检查，后台下载并校验，退出时安装。'
          : '仅手动检查。下载完成后，退出云鉴时安装。'}</p>
      </div>
      <Toggle label="自动更新" checked={automatic} disabled={working}
        onChange={enabled => change('automatic', enabled)}/>
    </div>
    <GitHubLink desktop={state.desktop} releases/>
  </section>;
}
