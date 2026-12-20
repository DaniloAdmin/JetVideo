"""Reclaim JetVideo R2 objects only after live Buffer confirmation."""
import hashlib
import json
import re
import threading
from collections import defaultdict
from pathlib import Path

import bot
import credential_store

cleanup_lock = threading.Lock()
VIDEO_KEY = re.compile(r'multibott/[\w-]+/jojo_part_\d+_[a-f0-9]{12}\.(mp4|mov|webm)', re.I)


def histories(root):
    root = root.resolve()
    bases = [root]
    if root.parent.name == 'JetVideo Data':
        for name in ('JetVideo Modern', 'JetVideo TikTok Preview'):
            old = root.parents[2] / name / 'JetVideo Data' / 'data'
            if old != root and old.is_dir():
                bases.append(old)
    for base in bases:
        for path in [base/'state.json', *(base/'profiles').glob('*/state.json')]:
            if not path.exists():
                continue
            state = json.loads(path.read_text('utf-8-sig'))
            config = json.loads(path.with_name('config.json').read_text('utf-8-sig'))
            for row in state['items'].values():
                yield row, config.get('cleanup_r2_after_sent', True), base != root
        for path in (base/'.tiktok-preview-buffer').glob('*.json'):
            row = json.loads(path.read_text('utf-8-sig'))
            if row.get('r2_key'):
                yield row, row.get('stage') == 'accepted', base != root


def confirmed_posts(values, channels):
    confirmed = {}
    errors = 0
    for connection in credential_store.buffer_names(values):
        token = credential_store.buffer_key(values, connection)
        if not token:
            continue
        client = bot.BufferClient(token)
        try:
            for org in client.organizations():
                for channel in client.channels(org['id']):
                    cid = channel['id']
                    if cid not in channels or channel.get('service','').lower() != 'tiktok':
                        continue
                    try:
                        posts = client.posts(org['id'], cid, ['sent','scheduled','sending','error','draft','needs_approval'])
                    except bot.BotError:
                        errors += 1
                        continue
                    for post in posts:
                        if post.get('channelId') == cid and post.get('status') == 'sent' and post.get('sentAt'):
                            confirmed[cid,post['id']] = bot.parse_dt(post['sentAt'])
        except (bot.BotError, KeyError, TypeError, ValueError):
            errors += 1
    return confirmed, errors


def scan(root, storage, values):
    objects = {}
    pages = storage.s3.get_paginator('list_objects_v2').paginate(Bucket=storage.bucket)
    for page in pages:
        for obj in page.get('Contents', []):
            if VIDEO_KEY.fullmatch(obj['Key']):
                objects[obj['Key']] = obj
    refs = defaultdict(list)
    for row, enabled, legacy in histories(root):
        key = row.get('r2_key')
        if key not in objects:
            continue
        created = bot.parse_dt(row.get('created_at'))
        valid = (enabled and created and row.get('r2_url') == storage.public_url(key)
                 and abs((objects[key]['LastModified'] - created).total_seconds()) < 600)
        refs[key].append((row.get('channel_id'), row.get('buffer_post_id'), valid, legacy))
    channels = {cid for group in refs.values() for cid, pid, valid, _ in group if valid and cid and pid}
    sent, errors = confirmed_posts(values, channels) if channels else ({}, 0)
    candidates = {}
    for key, group in refs.items():
        obj = objects[key]
        if not all(valid and (cid,pid) in sent and sent[cid,pid] >= obj['LastModified']
                   for cid,pid,valid,_ in group):
            continue
        identity = [storage.bucket,storage.public_url(key),obj['ETag'],obj['Size'],str(obj['LastModified'])]
        token = hashlib.sha256(json.dumps(identity).encode()).hexdigest()
        candidates[token] = (obj, all(ref[3] for ref in group))
    return candidates, errors


def clean(root, storage, *, preview=False, selection=None):
    with cleanup_lock:
        values = credential_store.load_env(root/'.env')
        candidates, errors = scan(root, storage, values)
        result = dict(count=0, size=0, legacy=0, errors=errors, ids=[])
        for token, (obj, legacy) in candidates.items():
            if selection is not None and token not in selection:
                continue
            if not preview:
                try:
                    info = storage.s3.head_object(Bucket=storage.bucket, Key=obj['Key'])
                    if (info['ETag'] != obj['ETag'] or info['ContentLength'] != obj['Size']
                            or info['LastModified'] != obj['LastModified'].replace(microsecond=0)):
                        result['errors'] += 1
                        continue
                    storage.s3.delete_object(Bucket=storage.bucket, Key=obj['Key'], IfMatch=obj['ETag'])
                except (bot.ClientError, bot.BotoCoreError, OSError) as exc:
                    bot.log('R2 · ошибка удаления ' + (exc.response['Error']['Code'] if isinstance(exc, bot.ClientError) else type(exc).__name__))
                    result['errors'] += 1
                    continue
            result['ids'].append(token)
            result['count'] += 1
            result['size'] += obj['Size']
            result['legacy'] += int(legacy)
        return result


def summary(result):
    return (f"R2 · удалено {result['count']} облачных копий · "
            f"освобождено {result['size']/1e6:.1f} МБ · ошибок {result['errors']}")


def run_automatic(root, storage):
    try:
        result = clean(root, storage)
        bot.log(summary(result))
    except Exception as exc:
        bot.log('R2 · не удалось завершить очистку · ' + type(exc).__name__)
