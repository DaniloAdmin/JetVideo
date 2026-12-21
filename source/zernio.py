"""Zernio v1. Keep the project key on the API origin only."""
import re
from pathlib import Path
from urllib.parse import urlsplit

import requests
import bot

NAME = 'Zernio'
BASE = 'https://zernio.com/api/v1/'
LEVELS = {'PUBLIC_TO_EVERYONE':'Все', 'MUTUAL_FOLLOW_FRIENDS':'Друзья',
          'FOLLOWER_OF_CREATOR':'Подписчики', 'SELF_ONLY':'Только я'}


def raw_id(channel):
    if not re.fullmatch(r'zernio:[a-fA-F0-9]{24}', channel or ''):
        raise bot.BotError('Выбери канал Zernio заново')
    return channel.split(':')[1]


class Client:
    def __init__(self, credentials):
        self.key = credentials.get('ZERNIO_API_KEY','').strip()
        if not self.key:
            raise bot.BotError('Сохрани API-ключ Zernio в «Подключениях»')
        bot._secrets.add(self.key)
        self.confirmation = None

    def request(self, route, body=None, **params):
        try:
            response = requests.request('GET' if body is None else 'POST', BASE+route,
                headers={'Authorization':'Bearer '+self.key}, json=body, params=params,
                timeout=(12,60), allow_redirects=False)
            code = response.status_code
            if not 200 <= code < 300:
                error = bot.PostRejected if code in (400,401,403,422) else bot.BotError
                reason = {401:'Проверь API-ключ',403:'Проверь права доступа',429:'Лимит запросов',
                          400:'Проверь формат, видимость TikTok и дату',422:'Проверь настройки публикации'}
                raise error(f"Zernio · HTTP {code} · {reason.get(code,'Ошибка сервиса')}")
            data = response.json()
        except (requests.RequestException,ValueError):
            raise bot.BotError('Zernio · не удалось получить ответ сервера') from None
        if not isinstance(data,dict):
            raise bot.BotError('Zernio · неверный формат ответа')
        return data

    def pages(self, route, **params):
        cursors=set()
        seen=set()
        while True:
            data=self.request(route,limit=100,platform='tiktok',**params)
            rows=data.get(route)
            if not isinstance(rows,list):
                raise bot.BotError('Zernio · не получен список '+route)
            for row in rows:
                if not row.get('_id'):
                    raise bot.BotError('Zernio · запись без идентификатора')
                if row['_id'] not in seen:
                    seen.add(row['_id'])
                    yield row
            page=data.get('pagination') or {}
            cursor=page.get('nextCursor')
            if not cursor:
                if page.get('hasMore') or len(seen)<(page.get('total') or 0) or (not page and len(rows)>=100):
                    raise bot.BotError('Zernio · очередь получена не полностью')
                return
            if cursor in cursors or not rows:
                raise bot.BotError('Zernio · ошибка загрузки следующей страницы')
            cursors.add(cursor)
            params['cursor']=cursor

    def organizations(self):
        return [dict(id='zernio',name=NAME)]

    def channels(self, org='zernio'):
        result=[]
        for r in self.pages('accounts',status='connected'):
            if r.get('platform')!='tiktok' or not r.get('isActive') or r.get('needsReconnection'):
                continue
            name=(r.get('username') or '').strip().lstrip('@')
            if name:
                result.append(dict(id='zernio:'+r['_id'],name=name,displayName=name,service='tiktok'))
        return result

    def options(self, channel):
        info=self.request('accounts/'+raw_id(channel)+'/tiktok/creator-info',mediaType='video')
        if info.get('creator',{}).get('canPostMore') is False:
            raise bot.BotError('TikTok временно не разрешает новые публикации для этого канала')
        levels=[v.get('value') if isinstance(v,dict) else v for v in info.get('privacyLevels',[])]
        if not any(v in LEVELS for v in levels):
            raise bot.BotError('Zernio · TikTok не вернул доступные варианты видимости')
        settings=info.get('postingLimits',{}).get('interactionSettings',{})
        return dict(channel=channel,levels=[[v,LEVELS[v]] for v in levels if v in LEVELS],
                    toggles=[k for k in ('allow_comment','allow_duet','allow_stitch')
                             if settings.get(k,{}).get('enabled')])

    def authorize(self, channel, choice):
        if not choice or choice.get('channel')!=channel or choice.get('preview') is not True or choice.get('consent') is not True:
            raise bot.BotError('Предпросмотр и согласие на отправку обязательны для Zernio')
        options=self.options(channel)
        privacy=choice.get('privacy')
        if privacy not in dict(options['levels']):
            raise bot.BotError('Обнови доступные варианты видимости TikTok')
        brand=choice.get('brand','none')
        if brand not in ('none','brand_organic','brand_content') or (brand=='brand_content' and privacy=='SELF_ONLY'):
            raise bot.BotError('Проверь настройки рекламного контента')
        settings=dict(privacyLevel=privacy,commercialContentType=brand,
                      contentPreviewConfirmed=True,expressConsentGiven=True)
        for toggle, field in [('allow_comment','allowComment'),('allow_duet','allowDuet'),('allow_stitch','allowStitch')]:
            settings[field]=toggle in options['toggles'] and choice.get(toggle) is True
        self.confirmation=(channel,settings)

    def upload(self,path,part=None):
        if not self.confirmation:
            raise bot.BotError('Zernio · требуется одобрение видео')
        path=Path(path)
        mime={'.mov':'video/quicktime','.webm':'video/webm'}.get(path.suffix.lower(),'video/mp4')
        data=self.request('media/presign',dict(filename=path.name,contentType=mime,size=path.stat().st_size))
        for key in ('uploadUrl','publicUrl'):
            u=urlsplit(data.get(key) or '')
            if u.scheme!='https' or not u.hostname:
                raise bot.BotError('Zernio · неверный адрес загрузки')
        try:
            with path.open('rb') as stream:
                r=requests.put(data['uploadUrl'],headers={'Content-Type':mime},data=stream,
                               allow_redirects=False,timeout=(15,300))
            if not 200<=r.status_code<300:
                raise bot.BotError(f'Zernio · загрузка отклонена (HTTP {r.status_code})')
        except requests.RequestException:
            raise bot.BotError('Zernio · не удалось загрузить файл') from None
        return data['publicUrl'],''

    def create_video_post(self,channel_id,text,url,due_at,thumb_ms):
        if not self.confirmation or self.confirmation[0]!=channel_id:
            raise bot.BotError('Zernio · требуется одобрение для выбранного канала')
        settings=self.confirmation[1]
        self.confirmation=None
        settings['videoCoverTimestampMs']=int(thumb_ms or 0)
        data=dict(content=text,mediaItems=[dict(type='video',url=url)],
                  platforms=[dict(platform='tiktok',accountId=raw_id(channel_id))],tiktokSettings=settings)
        if due_at:
            data.update(scheduledFor=bot.iso_utc(due_at),timezone='UTC')
        else:
            data['publishNow']=True
        post=self.request('posts',data).get('post') or {}
        if not post.get('_id') or not post.get('status'):
            raise bot.BotError('Zernio · нет подтверждения приёма')
        return self.normalize(post,channel_id)

    def normalize(self,row,channel):
        aid=raw_id(channel)
        def matches(p):
            ref=p.get('accountId')
            return p.get('platform')=='tiktok' and (ref.get('_id') if isinstance(ref,dict) else ref)==aid
        targets=[p for p in row.get('platforms',[]) if matches(p)]
        if len(targets)!=1:
            raise bot.BotError('Zernio · невозможно подтвердить канал поста')
        dest=targets[0]
        state={'draft':'draft','pending_approval':'needs_approval','scheduled':'scheduled',
               'failed':'error','cancelled':'error'}.get(row['status'],'sending')
        if dest.get('status')=='published':
            state='sent'
        elif dest.get('status') in ('failed','cancelled'):
            state='error'
        return dict(id='zernio:'+row['_id'],channelId=channel,status=state,
                    text=row.get('content') or '',dueAt=row.get('scheduledFor'),
                    sentAt=dest.get('publishedAt') or row.get('publishedAt'),createdAt=row.get('createdAt'))

    def posts(self,org_id,channel_id,statuses,include_metrics=False):
        if include_metrics:
            raise bot.BotError('Для Zernio доступны статусы публикаций без метрик')
        rows=self.pages('posts',accountId=raw_id(channel_id),sortBy='created-asc')
        return [p for p in (self.normalize(r,channel_id) for r in rows) if p['status'] in statuses]

    posts_paginated=posts

