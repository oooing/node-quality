import {useEffect, useState} from 'react';
import {api} from './api.js';

const endpoint = '/api/ai-failover';

// Fetch the current draft revision only while a line's menu is open.
export function useFailoverEntry(id, notify) {
  const [result, setResult] = useState(null);
  const preview = id && result?.id === id ? result : null;

  useEffect(() => {
    setResult(null);
    if (!id) return;
    const controller = new AbortController();
    const {signal} = controller;
    api(endpoint, {action:'preview', node_id:id}, {signal})
      .then(data => { if (!signal.aborted) setResult({...data, id}); })
      .catch(error => { if (!signal.aborted) setResult({id, error:error.message}); });
    return () => controller.abort();
  }, [id]);

  async function add() {
    if (!preview?.revision) return false;
    try {
      const saved = await api(endpoint, {action:'append', node_id:id, revision:preview.revision});
      notify(saved.role === '主线' ? '已加入 AI 主备，首条为主线，请再添加备用线路' :
        '已加入 AI 主备 · ' + saved.role + '，尚未应用');
      return true;
    } catch (error) {
      notify(error.message);
      return false;
    }
  }

  return {
    label: preview?.error || '加入 AI 主备',
    description: preview?.role ? preview.target + ' · ' + preview.role + ' · 仅保存' : undefined,
    isDisabled: !preview?.revision,
    add
  };
}
