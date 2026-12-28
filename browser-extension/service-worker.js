'use strict';

importScripts('parser.js');

chrome.runtime.onMessage.addListener((message, sender, sendResponse) => {
  if (!['PING0_CONNECTED', 'PING0_RESULT'].includes(message?.type)) return false;
  (async () => {
    try {
      const hello = message.type === 'PING0_CONNECTED';
      const task = ClashPanelPing0.readTask(sender.url);
      if (!task || sender.id !== chrome.runtime.id || sender.frameId !== 0 ||
          task.job_id !== message.job_id || task.ip !== message.ip || (hello && !task.port)) {
        throw new Error('网页与回填任务不匹配。');
      }
      const payload = hello ? {job_id:task.job_id, ip:task.ip} : ClashPanelPing0.resultPayload(message, sender, chrome.runtime.id);
      const response = await fetch(hello ? `http://127.0.0.1:${task.port}/api/ping0/connected` : ClashPanelPing0.callbackUrl(sender.url), {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify(payload),
        credentials: 'omit',
        redirect: 'error',
        signal: AbortSignal.timeout(10000)
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || `面板保存失败（${response.status}）。`);
      if (hello) { sendResponse({ok: data.connected === true}); return; }
      if (!data.record || typeof data.applied_to_current !== 'boolean') throw new Error('面板未确认保存结果，请重试。');
      sendResponse({ok: true, applied_to_current: data.applied_to_current});
    } catch (error) {
      sendResponse({ok: false, error: error.message || '暂时连不上云鉴，请确认应用已打开。'});
    }
  })();
  return true;
});
