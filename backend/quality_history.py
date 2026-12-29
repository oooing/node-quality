"""Attach non-secret, subscription-scoped identities to quality observations."""
from collections import defaultdict
import json

from catalog import digest, node_id, quality_route
from relink import matching_nodes
from subscriptions import mark_ambiguous


def archive_evidence(service):
    """Validate old catalog entries and the original evidence for legacy relinks."""
    items = service.subscriptions.items
    pending = {key for key, item in items.items() if not item.get('source_missing')
               and (item.get('link_note') or '').startswith('已关联原订阅')}
    links = defaultdict(set)
    entries = set()
    snapshots = service.directory / 'backups'
    for path in snapshots.glob('before-*/subscriptions.json'):
        try:
            if not path.resolve().is_relative_to(service.directory.resolve()) or path.stat().st_size > 32 * 1024 * 1024:
                continue
            saved = json.loads(path.read_bytes())
            for key in items.keys() & saved.keys():
                if items[key].get('removed_locally'):
                    continue
                nodes = saved[key].get('nodes', [])
                mark_ambiguous(nodes)
                for node in nodes:
                    proxy = node['config']
                    if (key == node['profile_id'] and node_id(key, proxy) == node['id']
                            and digest(proxy) == node['fingerprint']):
                        entries.add((node['id'], node['fingerprint'], key, quality_route(node)))
            for key in pending.intersection(saved):
                new = saved[key]
                if new.get('source_missing') or new.get('link_note') != items[key]['link_note']:
                    continue
                for old_id, old in saved.items():
                    if (not old.get('source_missing') or not old.get('url')
                            or not items.get(old_id, {}).get('source_missing')
                            or items[old_id].get('removed_locally') or old.get('detached')):
                        continue
                    matches = matching_nodes(old, new)
                    if matches and new['link_note'] == f'已关联原订阅 · {len(matches)} 条线路配置一致':
                        links[old_id].add(key)
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            # Missing/corrupt optional backups are never a reason to guess.
            continue
    verified = {old: next(iter(keys)) for old, keys in links.items()
                if len(keys) == 1 and sum(bool(keys & others) for others in links.values()) == 1}
    return verified, entries


def backfill(db, service):
    """Never infer an old subscription from a globally unique display name."""
    if not db.execute('SELECT 1 FROM quality_samples LIMIT 1').fetchone():
        return
    links, entries = archive_evidence(service)
    origins = defaultdict(set)
    exact = defaultdict(set)
    for key, fingerprint, source, route in entries:
        exact[key, fingerprint].add((links.get(source, source), route))
    current = {}
    for profile in service.subscriptions.items.values():
        for node in profile.get('nodes', []):
            profile_id = links.get(node['profile_id'], node['profile_id'])
            binding = (profile_id, quality_route(node))
            exact[node['id'], node['fingerprint']].add(binding)
            if not node.get('ambiguous_route') and 'node-id' not in node['config']:
                # The legacy ID contains the profile, name, protocol, host and port.
                # It still proves origin if only credentials changed.
                origins[node['id']].add(binding)
                if not profile.get('source_missing'):
                    current[profile_id, node['name'], node['type']] = binding
            for old_id, new_id in links.items():
                if profile_id == new_id and not profile.get('source_missing'):
                    # A temporarily missing node may never have been in the
                    # archived roster. Require its entire configuration to match.
                    exact[node_id(old_id, node['config']), node['fingerprint']].add(binding)

    saved = list(service.ai_failover.sources.bindings.items())
    for key, raw in db.execute('SELECT node_id, payload FROM favorites'):
        favorite = json.loads(raw)
        saved.append((key, [favorite['profile_id'], favorite['name'], favorite['type']]))
    for key, (profile_id, name, protocol) in saved:
        binding = current.get((links.get(profile_id, profile_id), name, protocol))
        if binding:
            origins[key].add(binding)

    updates = []
    for key, fingerprint in db.execute('SELECT DISTINCT node, fingerprint FROM quality_samples'):
        choices = exact.get((key, fingerprint)) or origins[key]
        if len(choices) == 1:
            updates.append((*next(iter(choices)), key, fingerprint))
    db.executemany('UPDATE quality_samples SET profile=?, route=? WHERE node=? AND fingerprint=?', updates)


def prepare_history(db, service):
    if 'route' not in {row[1] for row in db.execute('PRAGMA table_info(quality_samples)')}:
        db.execute('BEGIN IMMEDIATE')
        db.execute('ALTER TABLE quality_samples ADD COLUMN profile TEXT')
        db.execute('ALTER TABLE quality_samples ADD COLUMN route TEXT')
        backfill(db, service)
    db.execute('CREATE INDEX IF NOT EXISTS quality_route_time ON quality_samples(profile, route, at)')
