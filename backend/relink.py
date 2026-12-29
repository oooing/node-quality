"""Reattach the local records of a removed Clash profile to its replacement."""
import json
from urllib.parse import urlsplit

from ai_failover import replace_file, supported


def matching_nodes(old, new):
    if not old.get('url') or not new.get('url') or old['source_root'] != new['source_root']:
        return {}
    # Names alone, shared server addresses and Cloudflare mirrors are not identities.
    prior = {n['fingerprint']: n for n in old['nodes']}
    current = {n['fingerprint']: n for n in new['nodes']}
    common = prior.keys() & current.keys()
    if old['url'] != new['url']:
        a, b = urlsplit(old['url']), urlsplit(new['url'])
        if (a.scheme != 'https' or a._replace(netloc='') != b._replace(netloc='')
                or a.hostname == b.hostname or old['name'] != new['name']
                or len(common) < 3 or len(common) < 0.8 * max(len(prior), len(current))):
            return {}
    return {prior[k]['id']: current[k] for k in common}


def move_history(db, old_id, node):
    """Move once, retaining newer samples already collected on the new ID."""
    key = node['id']
    db.execute("""UPDATE OR IGNORE checks SET node_id=?, payload=json_set(payload,'$.node_id',?)
                  WHERE node_id=?""", (key, key, old_id))
    db.execute("""UPDATE ping0_checks SET node_id=?, payload=json_set(payload,'$.node_id',?)
                  WHERE node_id=?""", (key, key, old_id))
    for table in ('latest', 'latency', 'ip_watch'):
        # Only the newest observation may become the current result.
        db.execute(f"""UPDATE OR REPLACE {table} SET node_id=? WHERE node_id=?
                   AND checked_at > coalesce((SELECT checked_at FROM {table} WHERE node_id=?),'')""",
                   (key, old_id, key))
        if table != 'ip_watch':
            db.execute(f"""UPDATE {table} SET payload=json_set(payload,'$.node_id',?)
                        WHERE node_id=? AND json_extract(payload,'$.node_id')=?""", (key, key, old_id))
    db.execute("""UPDATE OR IGNORE favorites SET node_id=?,
               payload=json_set(payload,'$.id',?,'$.profile_id',?,'$.profile_name',?)
               WHERE node_id=?""", (key, key, node['profile_id'], node['profile_name'], old_id))
    db.execute('DELETE FROM favorites WHERE node_id=?', (old_id,))
    db.execute('UPDATE quality_samples SET node=? WHERE node=? AND fingerprint=?',
               (key, old_id, node['fingerprint']))
    db.execute("""UPDATE OR REPLACE quality_timers SET node=? WHERE node=?
               AND json_extract(payload,'$.fingerprint')=?
               AND json_extract(payload,'$.last') > coalesce((SELECT json_extract(payload,'$.last')
               FROM quality_timers WHERE node=?),0)""", (key, old_id, node['fingerprint'], key))


def restore_order(ai, old, matches):
    # Never apply a draft to a controller or change a published route.
    raw = ai.draft.read_bytes() if ai.draft.exists() else None
    current = json.loads(raw) if raw else []
    proposed = list(current)
    restored = []
    # AI choices can keep an earlier key when the provider rotated its endpoint.
    identities = {(n['name'], n['type']): n for n in matches.values()}
    for index, key in enumerate(old['detached']['order']):
        node = matches.get(key)
        binding = ai.sources.bindings.get(key)
        if not node and binding and binding[0] == old['id']:
            node = identities.get(tuple(binding[1:]))
        if not node or not supported(node):
            continue
        if key in proposed:
            proposed.remove(key)
        if node['id'] in proposed or len(proposed) >= 12:
            continue
        proposed.insert(min(index, len(proposed)), node['id'])
        restored.append(node)
    if proposed != current:
        ai.sources.remember(restored)
        replace_file(ai.draft, raw, json.dumps(proposed).encode())


def restore(service, old, new, matches):
    quality = service.quality
    keys = {k: node['id'] for k, node in matches.items()}
    plan = dict(quality.plan)
    for field in ('profiles', 'nodes', 'exclude'):
        mapping = {old['id']: new['id']} if field == 'profiles' else keys
        plan[field] = [mapping.get(k, k) for k in plan[field]]
    with service.store.connect() as db:
        db.execute('BEGIN IMMEDIATE')
        for key, node in matches.items():
            move_history(db, key, node)
        # A verified profile replacement carries its logical quality history,
        # including previous endpoint versions and temporarily absent nodes.
        db.execute('UPDATE quality_samples SET profile=? WHERE profile=?', (new['id'], old['id']))
        db.execute('UPDATE task_events SET profile_id=? WHERE profile_id=?', (new['id'], old['id']))
        timers = {k: json.loads(v) for k, v in db.execute('SELECT node,payload FROM quality_timers')}
    quality.timers = timers
    quality.cache.clear()
    if plan != quality.plan:
        service.save_settings({'quality': plan})
    restore_order(service.ai_failover, old, matches)
    new['enabled'] = new['enabled'] or old['detached']['enabled']
    new['link_note'] = f"已关联原订阅 · {len(matches)} 条线路配置一致"
    old.pop('detached')


def relink(service):
    """Only consider newly discovered profiles. Never merge two live sources."""
    items = service.subscriptions.items.values()
    pending = [p for p in items if p.get('check_link') and not p.get('source_missing')]
    if not pending:
        return
    archived = [p for p in items if p.get('source_missing') and p.get('detached')]
    live = [p for p in items if p.get('source_root') and not p.get('source_missing')]
    for new in pending:
        if archived and not new['nodes']:
            continue  # The client may still be writing the cache.
        choices = [(p, matching_nodes(p, new)) for p in archived if p.get('detached')]
        candidates = [(p, nodes) for p, nodes in choices if nodes]
        unique = len(candidates) == 1 and not any(
            p is not new and (p.get('url') == new['url'] or matching_nodes(candidates[0][0], p))
            for p in live if p['source_root'] == new['source_root'])
        if unique:
            old, matches = candidates[0]
            restore(service, old, new, matches)
            service.log_task(new['link_note'], new['id'])
        elif candidates or any(p['name'] == new['name'] for p in archived):
            new['link_note'] = '无法唯一确认原订阅，未合并记录'
        new.pop('check_link')
    service.subscriptions.save()
