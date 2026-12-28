import React,{useState,useEffect,useRef,useCallback} from 'react';
import {Card} from '@astryxdesign/core/Card';
import {TextInput} from '@astryxdesign/core/TextInput';
import Quality from './Quality.jsx';
import {Activity, GitBranch, QrCode} from 'lucide-react';
import AIFailover from './AIFailover.jsx';
import {ShadowrocketLink} from './Shadowrocket.jsx';
import Tasks from './Tasks.jsx';
import {Search,Star,Folder,RefreshCw,Settings,ChevronDown,ChevronRight,X,Check,Radio,Plus,WifiOff,CircleAlert} from 'lucide-react';
import {B,IB,fmt,Score,ClaudeScore,PingAction,PingFeedback,purityFromRisk,invertLimit} from './shared.jsx';
import {api} from './api.js';
import Dialogs from './Dialogs.jsx';

function pendingIds(state){return new Set([...(state?.activity?.queued||[]),state?.activity?.active_id].filter(Boolean));}
function canDetect(n){return !n.missing&&!n.unsupported;}
function connection(n){return n.latency?.connectivity||n.last_attempt?.connectivity;}
function latestJob(s,n){return s.ping0_jobs?.filter(j=>j.node_id===n.id&&j.ip===n.latest?.ip).at(-1);}

function LineCard({node:n,best,state,selected,canSwitch,clashUnsynced,switching,onFavorite,onDetail,onCheck,onLatency,onSwitch,onMenu,onPing,pingPending,refresh}){
 const pending=pendingIds(state),active=state.activity.active_id===n.id,queued=pending.has(n.id),conn=connection(n),attempt=n.last_attempt;
 const note=n.rating_state==='score_pending'?'评分待更新':n.rating_state==='review'?'待复查':n.rating_state==='ip_changed'?'新 IP 待评分':'';
 const latencyFailure=n.latency?.status==='error' && (!attempt || Date.parse(n.latency.checked_at)>Date.parse(attempt.checked_at));
 const failure=latencyFailure?n.latency:attempt;
 const error=failure?.status==='error'?(failure.diagnosis?.message||failure.error||'检测未完成'):n.missing?'线路已移除':n.unsupported||'';
 const ip=n.rating_state==='ip_changed'?(n.observed_ip||attempt?.observed_ip):n.latest?.ip;
 const latency=queued?'…':conn?.status==='timeout'?'超时':n.latency?.status==='error'?'失败':conn?.status==='ok'?`${conn.delay_ms} ms`:'测速';
 const job=latestJob(state,n);
 const ping=<PingAction node={n} job={job} pending={pingPending} onPing={onPing}/>;
 return <Card padding={0} className={`r-card ${best?'r-best':''} ${selected?'r-current':''} ${active?'checking':''}`} data-node={n.id} data-line={n.id} tabIndex={0} aria-busy={active} onContextMenu={e=>{e.preventDefault();onMenu(n)}} onKeyDown={e=>{if(e.key==='ContextMenu'||(e.shiftKey&&e.key==='F10')){e.preventDefault();onMenu(n)}}}>
 {best&&<span className="r-corner" aria-label="首选"><Star size={11} fill="currentColor"/></span>}
 <div className="r-card-head"><h3 title={n.name}>{n.name}</h3><IB label={`${n.favorite?'取消收藏':'收藏'} ${n.name}`} icon={Star} aria-pressed={!!n.favorite} className={`r-favorite ${n.favorite?'is-favorite':''}`} onClick={()=>onFavorite(n)}/></div>
 <div className="r-address"><span>{ip||'尚未取得 IP'}</span>{n.ip_alert&&<button className="r-ip-change" onClick={()=>onDetail(n,'changes')}>IP 已变</button>}<button className="r-delay production-latency" aria-label={`复测延迟 ${n.name}`} disabled={queued||!canDetect(n)} onClick={()=>onLatency(n)}>{latency}</button></div>
 {error?<button className={failure?.status==='error'?'line-failure-alert':'production-failure'} onClick={()=>onDetail(n,'history')} aria-label={`查看失败原因 ${n.name}，${error}`}>{failure?.status==='error'?<><CircleAlert size={16} aria-hidden="true"/><span><strong>{error}</strong><small>{fmt(failure.checked_at)} · {latencyFailure?'延迟复测失败':'本次检测失败'}</small></span><ChevronRight size={14} aria-hidden="true"/></>:error}</button>:note?<span className="production-review">{note}</span>:null}
 {clashUnsynced&&<span className="production-review">Clash 未同步</span>}
 {n.latest&&n.rating_state==='connection_failed'?
   <div className="production-past-score">上次纯净度 {purityFromRisk(n.latest.score) ?? '—'} /100 {ping}</div>:
   n.latest&&n.rating_state!=='ip_changed'?<Score node={n} onExplain={()=>onDetail(n,'risk')}>{ping}</Score>:
   !error?<div className="production-unrated">{n.config_changed?'配置已变，等待检测':active?'正在检测':queued?'等待检测':'尚未检测'}</div>:null}
 {(attempt?.claude_trust||n.quality?.fresh)&&<div className="q-card-info">{attempt?.claude_trust&&<ClaudeScore compact result={attempt.claude_trust}/>}
 {n.quality?.fresh&&(n.quality.status==='down'||n.quality.score!=null)&&<span className={n.quality.status==='down'?'q-bad':''} title="近 7 天的质量，分数越高越稳定">{n.quality.status==='down'?'最近未连通':'质量 '+n.quality.score}</span>}</div>}
 {job && n.rating_state!=='ip_changed' && <PingFeedback key={job.job_id} job={job} onSaved={refresh}/>}
 <div className="r-card-foot"><B variant="ghost" data-action="history" onClick={()=>onDetail(n)}>详情<ChevronRight size={12}/></B><B variant="ghost" data-action="check" isDisabled={queued||!canDetect(n)} isLoading={active} onClick={()=>onCheck(n)}>{active?'检测中':queued?'排队中':attempt?.status==='error'?'重试':'检测'}</B>{selected?<span className="r-using"><span/>使用中</span>:<B variant="secondary" data-action="switch" isLoading={switching===n.id} isDisabled={!canSwitch||!!switching||!canDetect(n)} onClick={()=>onSwitch(n)}>换用</B>}</div>
 </Card>
}

export default function App(){
 const [state,setState]=useState(null),[profile,setProfile]=useState(null),[error,setError]=useState(''),[receivedAt,setReceivedAt]=useState(Date.now()),[tick,setTick]=useState(0);
 const [days,setDays]=useState(7);
 const [editingOrder,setEditingOrder]=useState(false);
 const [view,setView]=useState(()=>['favorites','quality','failover'].includes(localStorage.getItem('line-view'))?localStorage.getItem('line-view'):'lines'),[query,setQuery]=useState(''),[others,setOthers]=useState(false);
 const [modal,setModal]=useState(null),[toast,setToast]=useState(''),[pending,setPending]=useState(new Set()),[enqueuing,setEnqueuing]=useState(false),[controls,setControls]=useState({}),[groups,setGroups]=useState({}),[switching,setSwitching]=useState(null);
 const loader=useRef(null),controlLoader=useRef(null),pingSeen=useRef(new Map());
 const notify=useCallback(message=>setToast(message),[]),refresh=useCallback(()=>loader.current?.(),[]);
 useEffect(()=>{let alive=true,loading=false;async function load(){if(loading)return;loading=true;try{const s=await api('/api/state'+(profile?'?profile='+encodeURIComponent(profile):''),undefined,{signal:AbortSignal.timeout(8000)});if(alive){setState(s);setError('');setReceivedAt(Date.now());if(s.profile_id!==profile)setProfile(s.profile_id);}}catch(e){if(alive)setError(e.name==='TimeoutError'?'检测服务迟迟未响应，正在重试。':e.message)}finally{loading=false}}loader.current=load;load();const timer=setInterval(load,2000);return()=>{alive=false;clearInterval(timer)}},[profile]);
 useEffect(()=>{const t=setInterval(()=>setTick(t=>t+1),1000);return()=>clearInterval(t)},[]);
 useEffect(()=>{if(!toast)return;const t=setTimeout(()=>setToast(''),4500);return()=>clearTimeout(t)},[toast]);
 const controlIds=state?[...new Set([state.profile_id,...(view==='favorites'?state.favorites.filter(n=>!n.missing).map(n=>n.profile_id):[])].filter(Boolean))].sort().join(','):'';
 useEffect(()=>{let alive=true,loading=false;async function load(){if(loading||!controlIds)return;loading=true;const entries=await Promise.all(controlIds.split(',').map(async id=>{try{return [id,await api('/api/control?profile='+encodeURIComponent(id))]}catch(e){return [id,{profile_id:id,groups:[],can_switch:false,reason:e.message}]}}));if(alive){setControls(Object.fromEntries(entries));setGroups(old=>{const next={...old};for(const [id,c] of entries){const saved=old[id]||localStorage.getItem('clash-group:'+id);next[id]=c.groups.some(g=>g.name===saved)?saved:c.groups[0]?.name||'';}return next;});}loading=false;}controlLoader.current=load;load();const timer=setInterval(load,10000);return()=>{alive=false;clearInterval(timer)}},[controlIds]);
 useEffect(()=>{for(const j of state?.ping0_jobs||[]){const before=pingSeen.current.get(j.job_id);if(before&&before!==j.status){if(j.status==='completed')notify(j.applied_to_current?'Ping0 结果已保存':'IP 已变，结果已保存到原地址记录');if(j.status==='waiting')notify('已打开浏览器，等待网页助手回填');if(['error','expired'].includes(j.status))notify(j.error||'补测未完成，请重试');}pingSeen.current.set(j.job_id,j.status)}},[state?.ping0_jobs,notify]);
 async function operate(path,body,message){const key=path+':'+(body?.node_id||body?.profile_id||'');setPending(p=>new Set([...p,key]));try{await api(path,body);if(message)notify(message);await refresh();return true;}catch(e){notify(e.message);return false;}finally{setPending(p=>{const next=new Set(p);next.delete(key);return next})}}
 function canLeaveOrder(){
  if(view!=='failover'||!editingOrder)return true;
  notify('请先保存主备顺序，或点「撤销修改」');
  return false;
 }
 const viewSource=id=>{if(!canLeaveOrder())return;setProfile(id);setView('lines');localStorage.setItem('line-view','lines');setQuery('');setOthers(false);setModal(null)};
 const navigate=page=>{if(page!==view&&!canLeaveOrder())return;setView(page);localStorage.setItem('line-view',page);setQuery('');setModal(null);};
 const onFavorite=n=>operate('/api/favorite',{node_id:n.id,saved:!n.favorite},n.favorite?'已取消收藏':'已加入收藏');
 const onCheck=n=>operate('/api/check',{profile_id:n.profile_id,node_id:n.id},'已加入检测队列');
 const onLatency=n=>operate('/api/latency',{profile_id:n.profile_id,node_id:n.id},'已安排复测延迟');
 async function onPing(n,jobHint){const j=jobHint||latestJob(state,n),key='ping:'+n.id;if(pending.has(key))return;setPending(p=>new Set([...p,key]));try{const r=await api(j?.status==='waiting'?'/api/ping0/reopen':'/api/ping0/open',j?.status==='waiting'?{job_id:j.job_id}:{profile_id:n.profile_id,node_id:n.id});pingSeen.current.set(r.job_id,r.status);notify(r.status==='waiting'?'已打开验证页':'正在查询 Ping0');await refresh();}catch(e){notify(e.message);return false;}finally{setPending(p=>{const next=new Set(p);next.delete(key);return next})}}
 function controlFor(n){const c=controls[n.profile_id],group=c?.groups?.find(g=>g.name===groups[n.profile_id]);return {c,group,eligible:!error&&c?.profile_id===n.profile_id&&c.can_switch&&c.switchable_ids?.includes(n.id)&&group?.members?.includes(n.name)}}
 async function onSwitch(n){const {eligible,group}=controlFor(n);if(!eligible||switching)return;setSwitching(n.id);try{const r=await api('/api/switch',{profile_id:n.profile_id,node_id:n.id,group:group.name});if(!r.verified||!r.persisted)throw new Error('未能确认换用已保存');notify('已换用并保存：'+r.selected);}catch(e){notify(e.message)}finally{await controlLoader.current?.();setSwitching(null)}}
 if(!state)return <div className="production-loading"><img src="/logo.png" width="42" alt=""/><h1>云鉴</h1><p role="status">{error||'正在读取线路…'}</p>{error&&<B variant="primary" onClick={refresh}>重试</B>}</div>;
 const current=state.profiles.find(p=>p.id===state.profile_id),pool=view==='favorites'?state.favorites:state.nodes,search=query.trim().toLowerCase();
 const matches=n=>!search||`${n.name} ${n.latest?.ip||n.observed_ip||''} ${n.profile_name||''}`.toLowerCase().includes(search);
 const byId=new Map(state.nodes.map(n=>[n.id,n])),ranked=state.recommendations.items.filter(r=>byId.has(r.id));
 const clashControl=controls[state.profile_id];
 const syncedIds=new Set(clashControl?.switchable_ids||[]);
 const first=ranked.find(r=>!r.needs_review&&(!current?.current||(clashControl?.available&&syncedIds.has(r.id))));
 const best=first?.id;
 const ordered=first&&first!==ranked[0]?[first,...ranked.filter(r=>r!==first)]:ranked;
 const ids=new Set(ranked.map(n=>n.id)),recommended=ordered.filter(r=>matches(byId.get(r.id))).map(r=>({...byId.get(r.id),recommendation:r}));
 const rest=state.nodes.filter(n=>!ids.has(n.id)&&matches(n));
 const favoriteGroups = new Map();
 if(view==='favorites'){
  // The service returns favorites in the order they were saved.
  for(const node of [...state.favorites].reverse()){
   if(!favoriteGroups.has(node.profile_id))favoriteGroups.set(node.profile_id,[]);
   if(matches(node))favoriteGroups.get(node.profile_id).push(node);
  }
 }
 const visibleGroups=[...favoriteGroups.values()].filter(nodes=>nodes.length);
 const bestNote=!best&&ranked.length>0
  ? ranked.every(r=>r.needs_review)?'暂无首选 · 等待复查'
    : clashControl?.available?'暂无首选 · 等待 Clash 同步':'暂无首选 · Clash 状态未确认'
  : '';
 const targets=pool.filter(canDetect),pendingSet=pendingIds(state);
 const changes=pool.filter(n=>n.ip_alert),conditions=state.settings.recommendation;
 const sourceGroups=new Map();for(const p of state.profiles){const origin=p.origin||'其他来源';if(!sourceGroups.has(origin))sourceGroups.set(origin,[]);sourceGroups.get(origin).push(p)}
 const wholeList=view==='lines';
 const batchProfiles=new Set(state.activity.batch_profiles||[]);
 const requestedProfiles=wholeList?[state.profile_id]:targets.map(n=>n.profile_id);
 const batchPending=requestedProfiles.some(id=>batchProfiles.has(id));
 const batchSyncing=batchPending&&requestedProfiles.includes(state.activity.updating)&&batchProfiles.has(state.activity.updating);
 async function checkScope(){
  if(enqueuing||batchPending||(!wholeList&&!targets.length))return;
  setEnqueuing(true);
  try{
   const groups=wholeList?[{profile_id:state.profile_id}]:Object.entries(targets.reduce((out,n)=>{(out[n.profile_id]??=[]).push(n.id);return out},{})).map(([profile_id,node_ids])=>({profile_id,node_ids}));
   await api('/api/check-batch',{groups});
   notify('已安排，先同步列表再检测');
  }catch(e){notify(e.message)}finally{await refresh();setEnqueuing(false)}
 }

 const lineProps=n=>{const {eligible,group,c}=controlFor(n);return {node:n,state,best:view==='lines'&&n.id===best,selected:eligible&&group?.selected===n.name,canSwitch:eligible,clashUnsynced:c?.available&&!c.switchable_ids?.includes(n.id),switching,onFavorite,onCheck,onLatency,onSwitch,onPing,refresh,pingPending:pending.has('ping:'+n.id),onDetail:(n,tab='history')=>setModal({kind:'detail',id:n.id,tab}),onMenu:n=>setModal({kind:'menu',id:n.id})}};
 const regionNames=conditions.regions.map(id=>state.recommendations.regions.find(r=>r.id===id)?.name||({HK:'香港',TW:'台湾',JP:'日本',SG:'新加坡',US:'美国'}[id])||id);
 const purityRule=conditions.max_risk===100?'不限纯净度':`纯净度 ≥ ${invertLimit(conditions.max_risk)}`;
 const ruleSummary=`${purityRule} · ${regionNames.length?regionNames.join('、'):'不限地区'} · ${{stability:"稳定优先",purity:"纯净优先",balanced:"综合优先"}[conditions.preference]||"综合优先"}`;
 const changeButton=changes.length>0&&<B variant="ghost" icon={Radio} onClick={()=>setModal({kind:'changes'})}>{changes.length} 条 IP 变化</B>;
 return <div className="r-app r-h production-app"><aside className="r-sidebar"><div className="r-brand"><img src="/logo.png" width="30" height="30" alt=""/><span>云鉴</span></div>
 <nav className="production-source-scroll" aria-label="订阅">
   {[...sourceGroups].map(([client,profiles])=><section key={client}>
     <div className="r-source-heading"><span>{client}</span></div>
     <div className="r-sources">{profiles.map(p=><button key={p.id} aria-current={view==='lines'&&p.id===state.profile_id?'page':undefined}
       className={view==='lines'&&p.id===state.profile_id?'is-active':''} onClick={()=>viewSource(p.id)}>
       <Folder size={15}/><span title={p.name}>{p.name}</span><small>{p.node_count}</small>
     </button>)}</div>
   </section>)}
 </nav>
 <nav className="r-nav production-favorites-nav" aria-label="收藏节点">
   <B label="收藏节点" variant="ghost" icon={Star} aria-current={view==='favorites'?'page':undefined} onClick={()=>navigate('favorites')}>
     收藏节点<span className="r-nav-count">{state.favorites.length}</span>
   </B>
   <B label="质量监控" variant="ghost" icon={Activity} aria-current={view==='quality'?'page':undefined} onClick={()=>navigate('quality')}>
     质量监控{state.settings.quality?.enabled&&<span className="q-running" aria-label="已开启"/>}
   </B>
   <B label="AI 主备" variant="ghost" icon={GitBranch} aria-current={view==='failover'?'page':undefined} onClick={()=>navigate('failover')}>AI 主备</B>
   <B variant="ghost" icon={QrCode} aria-haspopup="dialog" onClick={()=>setModal({kind:'mobile-link'})}>小火箭配置</B>
 </nav>
 <div className="production-source-manage">
   <B variant="ghost" icon={Settings} onClick={()=>setModal({kind:'settings'})}>设置</B>
   {state.version && <span className="app-version" title="当前版本">v{state.version}</span>}
 </div></aside>
 <div className="r-workspace">{view==='failover'?<AIFailover days={days} setDays={setDays} onEditing={setEditingOrder} notify={notify}/>:view==='quality'?<Quality days={days} setDays={setDays} refresh={refresh} notify={notify} profiles={state.profiles}
   onFavorite={onFavorite} favoritePending={id=>pending.has('/api/favorite:'+id)}/>:<><header className="r-header"><h1><strong title={view==='favorites'?'收藏节点':current?.name}>{view==='favorites'?'收藏节点':current?.name||'添加线路'}</strong></h1><div className="r-header-tools"><div className="r-tools"><div className="r-find"><div className="r-search"><TextInput label="搜索线路" isLabelHidden placeholder="搜索线路或 IP" value={query} onChange={setQuery} hasClear size="sm" startIcon={<Search size={15}/>}/></div></div><div className="r-checks"><Tasks state={state} error={error} refresh={refresh} receivedAt={receivedAt} tick={tick} pendingRequest={pending.has('/api/clear-queue:')} onClear={()=>operate('/api/clear-queue',{},'已清空排队，正在检测的线路会完成')} onViewSource={viewSource}/>
 <B variant="primary" icon={RefreshCw} isLoading={enqueuing} isDisabled={!!error||enqueuing||batchPending||(wholeList?(!current||profile!==state.profile_id):!targets.length)} onClick={checkScope}>
   {batchPending?(batchSyncing?'同步中':'已排队'):wholeList?'检查当前线路':'检查收藏线路'}
 </B></div></div></div></header>
 <main className="r-main">{error&&<div className="production-offline" role="alert"><WifiOff size={16}/>{error}<B onClick={refresh} variant="ghost">重试</B></div>}{!state.profiles.length&&view==='lines'?<div className="r-empty"><Folder size={28}/><h2>添加线路</h2><p>同步 Clash，或导入服务商提供的链接。</p><B variant="primary" icon={Plus} onClick={()=>setModal({kind:'settings'})}>添加列表</B></div>:<>

 {view==='lines'&&<div className="r-section-head"><div className="production-recommendation-head"><h2>推荐线路<span>{recommended.length}</span></h2><div className="production-recommendation-rule"><span aria-label="当前推荐规则">{ruleSummary}</span><IB label="推荐设置" icon={Settings} onClick={()=>setModal({kind:'filter'})}/></div>{bestNote&&<span className="production-review">{bestNote}</span>}</div>{changeButton}</div>}
 {view==='favorites'?<div id="favorites-grid">
   {visibleGroups.map((nodes,index)=><section className="production-favorite-source" key={nodes[0].profile_id}>
     <header><h2>{nodes[0].client} · {nodes[0].profile_name}</h2>{index===0&&changeButton}</header>
     <div className="r-grid">{nodes.map(n=><LineCard key={n.id} {...lineProps(n)}/>)}</div>
   </section>)}
   {!visibleGroups.length&&changeButton}
 </div>:<div id="candidates" className="r-grid">{recommended.map(n=><LineCard key={n.id} {...lineProps(n)}/>)}</div>}
 {!(view==='favorites'?visibleGroups.length:recommended.length)&&<div className="r-empty"><Search size={22}/><h3>{view==='favorites'?'没有匹配的收藏':'暂无推荐线路'}</h3><p>{search?'试试其他名称，或清除搜索。':view==='favorites'?'点线路上的星标，即可收藏。':state.recommendations.message}</p>{query&&<B variant="secondary" onClick={()=>setQuery('')}>清除搜索</B>}</div>}
 {view==='lines'&&<section className="r-other"><B variant="ghost" icon={others?ChevronDown:ChevronRight} aria-expanded={others} onClick={()=>setOthers(x=>!x)}>其他线路<span>{rest.length}</span></B>{others&&<><div className="production-clash"><label>切换分组<select aria-label="选择要更换线路的分组" value={groups[state.profile_id]||''} disabled={!controls[state.profile_id]?.groups?.length||!!switching} onChange={e=>{setGroups(g=>({...g,[state.profile_id]:e.target.value}));localStorage.setItem('clash-group:'+state.profile_id,e.target.value)}}>{controls[state.profile_id]?.groups?.map(g=><option key={g.name}>{g.name}</option>)}</select></label><B variant="ghost" onClick={()=>controlLoader.current?.()}>刷新分组</B><p>{controls[state.profile_id]?.can_switch?'只更改所选分组，检测不会切换线路。':controls[state.profile_id]?.reason||'正在读取 Clash…'}</p></div><div id="other-grid" className="r-grid">{rest.map(n=><LineCard key={n.id} {...lineProps(n)}/>)}</div></>}</section>}
 </>}</main></>}</div>
 {modal?.kind==='mobile-link'
   ? <ShadowrocketLink close={()=>setModal(null)} onManage={()=>navigate('failover')}/>
   : <Dialogs modal={modal} setModal={setModal} state={state} api={api} refresh={refresh} notify={notify} operate={operate} onCheck={onCheck} onPing={onPing} onLatency={onLatency} onFavorite={onFavorite} onViewSource={viewSource}/>}
 {toast&&<div className="r-toast" role="status" id="toast"><Check size={16}/>{toast}<IB label="关闭提示" icon={X} onClick={()=>setToast('')}/></div>}
 </div>
}
