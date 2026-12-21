"""Post for Me v1 adapter. The upload host never receives the project key."""
from pathlib import Path
from urllib.parse import urlsplit
import requests
import bot

NAME = 'Post for Me'
BASE = 'https://api.postforme.dev/v1/'
PRIVACY = ('public', 'private', 'friends', 'followers')


class Client:
    def __init__(self, credentials, privacy=''):
        self.key = credentials.get('POSTFORME_API_KEY', '').strip()
        if not self.key:
            raise bot.BotError('Сохрани API-ключ Post for Me в «Подключениях»')
        bot._secrets.add(self.key)
        self.privacy = privacy
        self.platforms = {}

    def request(self, route, body=None, **params):
        try:
            r = requests.request('GET' if body is None else 'POST', BASE + route,
                headers={'Authorization': 'Bearer ' + self.key}, params=params,
                json=body, timeout=(12, 60), allow_redirects=False)
            if not 200 <= r.status_code < 300:
                reason = {401:'Проверь API-ключ',403:'Проверь доступ проекта и тариф',
                          429:'Лимит запросов, повтори позже',400:'Проверь канал, время и параметры публикации',
                          422:'Проверь подпись и формат видео'}.get(r.status_code,'Ошибка сервиса')
                error = bot.PostRejected if r.status_code in (400,401,403,422) else bot.BotError
                raise error(f'{NAME} · {reason} (HTTP {r.status_code})')
            data = r.json()
        except (requests.RequestException, ValueError):
            raise bot.BotError('Post for Me · не удалось получить ответ сервера') from None
        if not isinstance(data, dict):
            raise bot.BotError('Post for Me · неверный формат ответа')
        return data

    def pages(self, route, **params):
        offset = 0
        while True:
            page = self.request(route, limit=50, offset=offset, **params)
            rows, meta = page.get('data'), page.get('meta') or {}
            if not isinstance(rows,list) or not isinstance(meta.get('total'),int) or meta.get('offset',offset) != offset:
                raise bot.BotError('Post for Me · неполный список')
            yield from rows
            offset += len(rows)
            if not meta.get('next') and offset >= meta['total']:
                return
            if not rows or offset >= 50000:
                raise bot.BotError('Post for Me · не удалось прочитать всю очередь')

    def organizations(self):
        return [dict(id='pfm', name=NAME)]

    def channels(self, org='pfm'):
        result = []
        self.platforms.clear()
        for row in self.pages('social-accounts',status='connected'):
            if row['platform'] not in ('tiktok','tiktok_business') or row['status'] != 'connected':
                continue
            cid = 'pfm:' + row['id']
            self.platforms[cid] = row['platform']
            user = (row.get('username') or '').strip().lstrip('@')
            if user:
                result.append(dict(id=cid, name=user, displayName=user, service='tiktok'))
        return result

    def upload(self, path, part=None):
        if self.privacy not in PRIVACY:
            raise bot.BotError('Выбери видимость TikTok в параметрах профиля')
        data = self.request('media/create-upload-url', {})
        for field in ('upload_url','media_url'):
            u = urlsplit(data.get(field) or '')
            if u.scheme != 'https' or not u.hostname:
                raise bot.BotError('Post for Me · неверный адрес загрузки')
        mime = {'.mov':'video/quicktime','.webm':'video/webm'}.get(Path(path).suffix.lower(),'video/mp4')
        try:
            with Path(path).open('rb') as f:
                r = requests.put(data['upload_url'],data=f,headers={'Content-Type':mime},
                                 allow_redirects=False,timeout=(15,300))
            if not 200 <= r.status_code < 300:
                raise bot.BotError(f'Post for Me · загрузка отклонена (HTTP {r.status_code})')
        except requests.RequestException:
            raise bot.BotError('Post for Me · не удалось загрузить видео') from None
        return data['media_url'], ''

    def create_video_post(self, channel_id, text, url, due_at, thumb_ms):
        platform = self.platforms[channel_id]
        cfg = {'privacy_status':self.privacy}
        if platform == 'tiktok':
            cfg['is_draft'] = False
        payload = dict(caption=text, social_accounts=[channel_id.removeprefix('pfm:')],
                       media=[dict(url=url, thumbnail_timestamp_ms=int(thumb_ms or 0))],
                       platform_configurations={platform:cfg})
        if due_at:
            payload['scheduled_at'] = bot.iso_utc(due_at)
        row = self.request('social-posts', payload)
        if not row.get('id') or row.get('status') not in ('scheduled','processing','processed'):
            raise bot.BotError('Post for Me · нет подтверждения приёма')
        return dict(id='pfm:'+row['id'], status='scheduled' if row['status']=='scheduled' else 'sending',
                    dueAt=row.get('scheduled_at'))

    def posts(self, org_id, channel_id, statuses, include_metrics=False):
        if include_metrics:
            raise bot.BotError('Для Post for Me доступны статусы публикаций. Метрики пока доступны только для Buffer.')
        aid = channel_id.removeprefix('pfm:')
        rows = [r for r in self.pages('social-posts',social_account_id=aid)
                if aid in [a['id'] if isinstance(a,dict) else a for a in r['social_accounts']]]
        results = {}
        if any(r['status']=='processed' for r in rows):
            for rec in self.pages('social-post-results',social_account_id=aid):
                if rec['social_account_id']==aid:
                    results.setdefault(rec['post_id'],set()).add(rec.get('success'))
        posts = []
        for r in rows:
            state = {'scheduled':'scheduled','draft':'draft','processing':'sending','processed':'sending'}[r['status']]
            if r['status']=='processed':
                outcomes = results.get(r['id'])
                if outcomes == {True}: state='sent'
                elif outcomes == {False}: state='error'
            if state in statuses:
                posts.append(dict(id='pfm:'+r['id'],channelId=channel_id,status=state,
                                  dueAt=r.get('scheduled_at'),createdAt=r.get('created_at'),
                                  text=r.get('caption') or ''))
        return posts

    posts_paginated = posts
