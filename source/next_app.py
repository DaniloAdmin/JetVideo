from next_core import Core,BASE,RES,bot,background
from http.server import ThreadingHTTPServer,BaseHTTPRequestHandler
from watch_log import parse_watch_event
import webview, threading, mimetypes, re, secrets, json, os, sys, ctypes
from pathlib import Path
from process_lock import exclusive_workspace
import updater, maintenance

class Local(BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def do_HEAD(self):self.do_GET()
    def do_GET(self):
        server=self.server
        if self.headers.get('Host')!=server.host or not self.path.startswith(server.route):
            return self.send_error(404)
        name=self.path[len(server.route):]
        try:
            match=re.fullmatch(r'(thumb|video)/([0-9a-f]{64})',name)
            if match:
                kind,key=match.groups()
                path=server.core.thumb(key) if kind=='thumb' else server.core.paths[key]
            elif re.fullmatch(r'[\w.-]+\.(html|js|css|woff2|svg)',name):
                path=RES/'web'/name
            else:return self.send_error(404)
            size=path.stat().st_size
            mime={'.js':'application/javascript','.mkv':'video/webm','.mov':'video/mp4','.svg':'image/svg+xml','.woff2':'font/woff2'}.get(path.suffix.lower()) or mimetypes.guess_type(path.name)[0] or 'application/octet-stream'
            start,end=0,size-1
            r=re.fullmatch(r'bytes=(\d+)-(\d*)',self.headers.get('Range',''))
            if r:
                start=int(r[1])
                if r[2]:end=min(end,int(r[2]))
                if start>end:return self.send_error(416)
            with path.open('rb') as f:
                f.seek(start)
                self.send_response(206 if r else 200)
                self.send_header('Content-Type',mime)
                self.send_header('X-Content-Type-Options','nosniff')
                self.send_header('Referrer-Policy','no-referrer')
                self.send_header('Content-Security-Policy',"default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; object-src 'none'; base-uri 'none'; form-action 'none'")
                self.send_header('Accept-Ranges','bytes')
                if r:self.send_header('Content-Range',f'bytes {start}-{end}/{size}')
                remaining=end-start+1
                self.send_header('Content-Length',str(remaining))
                self.end_headers()
                if self.command=='HEAD':return
                while remaining>0:
                    data=f.read(min(remaining,256*1024))
                    if not data:break
                    self.wfile.write(data)
                    remaining-=len(data)
        except ConnectionError:pass
        except Exception:self.send_error(404)

class Bridge:
    def __init__(self,c):
        self._core=c
        self._updates=updater.Updates(BASE)
    def call(self,cmd,data):
        c=self._core
        try:
            if self._updates.restart:
                return {'error':'JetVideo перезапускается'}
            if cmd=='updateCheck':
                ret=self._updates.check()
            elif cmd=='updateProgress':
                ret=self._updates.percent
            elif cmd=='updateDownload':
                ret=self._updates.download()
            elif cmd=='updatePage':
                os.startfile('https://github.com/DaniloAdmin/JetVideo/releases/latest')
                ret=True
            elif cmd=='updateInstall':
                if not self._updates.stage or c.jobs.locked() or c.watching or c.cut:
                    raise ValueError('Заверши обработку и останови WATCH перед обновлением.')
                self._updates.restart=True
                threading.Timer(.45,self._window.destroy).start()
                ret=True
            elif cmd=='state':ret=c.snapshot()
            elif cmd in ('pcState','pcChoice','pcEstimate','pcTest','pcApply'):
                from performance import handle
                ret=handle(c,cmd,data)
            elif cmd=='flowNotify':
                self._notify(data['stage'])
                ret=True
            elif cmd=='poll':ret=dict(lines=list(c.lines),status=c.status or ('WATCH · '+str(len(c.watching)) if c.watching else ''),progress=c.progress,watch=c.watching,cut=bool(c.cut))
            elif cmd=='links':
                addresses={'Zernio':'https://zernio.com/','Post for Me':'https://www.postforme.dev/','JetVideo':'https://go.jetvideo.workers.dev/','Cloudflare R2':'https://dash.cloudflare.com/','Buffer':'https://publish.buffer.com/channels','TikTok':'https://www.tiktok.com/tiktokstudio/content'}
                os.startfile(addresses[data['name']])
                ret=True
            elif cmd=='events':
                ret=[]
                for item in list(c.lines):
                    event=parse_watch_event(item)
                    ret.append(dict(time=event.time,kind=event.kind,tone=event.tone,profile=event.profile,message=event.message,
                                    queue=event.queue,repeat=bool(event.repeat_key)))
            elif cmd=='info':ret=c.info(data['id'])
            elif cmd=='pickCoverVideo':
                from media_files import video_number
                files = self._window.create_file_dialog(webview.FileDialog.OPEN,
                        file_types=('Видео (*.mp4;*.mov;*.webm)',))
                ret = None
                if files:
                    path = Path(files[0])
                    ret = dict(**c.register(path),part=video_number(path))
            elif cmd=='pickCover':
                import covers
                files = self._window.create_file_dialog(webview.FileDialog.OPEN,
                        file_types=('Обложка (*.png;*.jpg;*.jpeg;*.webp)',))
                ret = covers.import_image(c.store.get(data['pid']).root, Path(files[0])) if files else None
            elif cmd in ('pickSingle','pickBanner','pickSrt'):
                types={'pickSingle':'Видео (*.mp4;*.mov;*.webm)','pickBanner':'Баннеры (*.png;*.jpg;*.jpeg;*.mp4;*.mov;*.webm)','pickSrt':'Субтитры (*.srt)'}
                files=self._window.create_file_dialog(webview.FileDialog.OPEN,file_types=(types[cmd],))
                ret=None
                if files:
                    path=Path(files[0])
                    if cmd=='pickSrt':
                        from dataclasses import asdict
                        from subtitles import read_srt
                        ret=[asdict(cue) for cue in read_srt(path)]
                    elif cmd=='pickBanner':ret=c.features.banner(path)
                    else:ret=c.register(path)
            elif cmd in ('pickMontage','folderMontage'):
                if cmd=='folderMontage':
                    files=self._window.create_file_dialog(webview.FileDialog.FOLDER)
                else:
                    files=self._window.create_file_dialog(webview.FileDialog.OPEN,allow_multiple=True,file_types=('Медиа (*.mp4;*.mov;*.mkv;*.webm;*.avi;*.m4v;*.mp3;*.wav;*.ogg;*.m4a;*.flac;*.jpg;*.png;*.jpeg;*.webp)',))
                ret=c.montage.add(files or [])
            elif cmd in ('flowPick','flowFolderPick'):
                if cmd=='flowFolderPick':
                    paths=self._window.create_file_dialog(webview.FileDialog.FOLDER)
                else:
                    paths=self._window.create_file_dialog(webview.FileDialog.OPEN,allow_multiple=True,file_types=('Видео (*.mp4;*.mov;*.webm;*.mkv;*.m4v;*.avi)',))
                ret=c.auto_edit.add(paths or [],data['pid'])
            elif cmd=='pick':
                paths=self._window.create_file_dialog(webview.FileDialog.OPEN,allow_multiple=True,file_types=('Видео (*.mp4;*.mov;*.webm;*.mkv;*.m4v;*.avi)',))
                ret=c.ingest(paths or [],data['target'],data['pid'])
            elif cmd=='pickPath':
                paths=self._window.create_file_dialog(webview.FileDialog.FOLDER)
                ret=None
                if paths:
                    chosen=Path(paths[0]).resolve()
                    c.chosen.add(chosen)
                    ret=str(chosen)
            elif cmd=='pickFolder':
                paths=self._window.create_file_dialog(webview.FileDialog.FOLDER)
                ret=c.ingest(sorted(Path(paths[0]).iterdir()) if paths else [],'editor',data['pid'])
            else:ret=c.task(cmd,data)
            maintenance.record(c,cmd)
            return {'value':ret}
        except Exception as exc:
            maintenance.record(c,cmd,exc)
            msg=bot.redact(str(exc)) if cmd!='keys' else 'Проверь все ключи и адреса HTTPS'
            c.log('Ошибка · '+msg)
            return {'error':msg or type(exc).__name__}

def launch(c,test=None):
    server=ThreadingHTTPServer(('127.0.0.1',0),Local)
    server.core=c
    server.host=f'127.0.0.1:{server.server_port}'
    server.route='/'+secrets.token_urlsafe(28)+'/'
    url='http://'+server.host+server.route+'index.html'
    threading.Thread(target=server.serve_forever,daemon=True).start()
    api=Bridge(c)
    second=bool(test) or '--second' in sys.argv
    pos=dict(x=2570,y=174,width=1040,height=645) if second else dict(width=1420,height=890)
    w=webview.create_window('JetVideo Next',url,js_api=api,background_color='#0D0E12',min_size=(940,570),focus=not second,**pos)
    api._window=w
    def drop(e):
        paths=[v['pywebviewFullPath'] for v in e['dataTransfer']['files'] if v.get('pywebviewFullPath')]
        if not paths:return
        target=None
        try:
            target,pid,role=w.evaluate_js("[drawer.open?($('#flowLocal')&&!busyOp&&!flowBusy?'flow':''):page,S.selected,window.mxDropRole||'auto']")
            if target=='flow':
                ids=c.auto_edit.add(paths,pid)
                w.evaluate_js('flowAction("flowDropped",'+json.dumps(ids)+').catch(error);true')
                return
            if target=='montage':
                items=c.montage.add(paths)
                w.evaluate_js('mxDrop('+json.dumps(items)+','+json.dumps(role)+');true')
                return
            if target not in ('home','editor'):return
            n=c.ingest(paths,target,pid)
            w.evaluate_js(f'afterDrop({n})')
        except Exception as exc:
            c.log(exc)
            if target=='montage':w.evaluate_js('toast("Не удалось прочитать файлы. Проверь формат.");true')
    def navigation(sender,args):
        if str(args.Uri)!=url:args.Cancel=True
    tray=None
    def show_tray_window(*_):
        w.show()
        w.restore()
    def secure():
        nonlocal tray
        from System.Drawing import Icon
        w.native.Icon=Icon(str(RES/'icon.ico'))
        w.native.webview.NavigationStarting+=navigation
        from System.Windows.Forms import NotifyIcon,ContextMenuStrip
        tray=NotifyIcon()
        tray.Icon=w.native.Icon
        tray.Text='JetVideo Next'
        tray.DoubleClick+=show_tray_window
        tray.BalloonTipClicked+=show_tray_window
        menu=ContextMenuStrip()
        show_item=menu.Items.Add('Открыть JetVideo Next')
        show_item.Click+=show_tray_window
        quit_item=menu.Items.Add('Выход')
        def exit_tray(*_):
            show_tray_window()
            w.destroy()
        quit_item.Click+=exit_tray
        tray.ContextMenuStrip=menu
    def notify(stage):
        import winsound
        from System import Action
        from System.Windows.Forms import ToolTipIcon
        messages = {
            'review':'Проверь серии и точки склейки.',
            'mount':'Монтаж готов. Посмотри результат перед субтитрами.',
            'burn':'Субтитры наложены. Видео готово к экспорту.',
            'split':'Экспорт готов. Выбери папку для нарезки.',
            'done':'Нарезка завершена. Части сохранены.',
            'error':'Обработка остановлена. Проверь сообщение в окне автомонтажа.'
        }
        message = messages[stage]
        c.log('Автомонтаж · '+message)
        winsound.PlaySound('SystemNotification', winsound.SND_ALIAS | winsound.SND_ASYNC)
        def show():
            if tray:
                tray.Visible=True
                tray.ShowBalloonTip(8000, 'JetVideo · Автомонтаж', message, ToolTipIcon.Info)
        w.native.BeginInvoke(Action(show))
    api._notify=notify
    def minimized():
        if tray and background.preferences(c.home).get('tray'):
            tray.Visible=True
            w.hide()
    def restored():
        if tray:tray.Visible=False
    w.events.minimized+=minimized
    w.events.restored+=restored
    w.events.before_show+=secure
    def loaded():
        if not test and '--second' not in sys.argv:
            c.start_cleanup()
        w.dom.get_element('body').events.drop += drop
        w.evaluate_js("startNext().then(()=>render('montage'));true" if '--montage' in sys.argv else 'startNext();true')
        updated = len(sys.argv)==3 and sys.argv[1]=='--updated'
        if updated:
            threading.Thread(target=updater.cleanup,args=(BASE,sys.argv[2]),daemon=True).start()
        w.evaluate_js('startUpdates(...'+json.dumps([updater.VERSION,not second and bool(getattr(sys,"frozen",False)),updated])+');true')
        if test:test(w,c)
        elif '--second' not in sys.argv:
            ids=c.recovery.restore()
            if ids:
                def resume():
                    try:c.task('watch',dict(pid=ids[0],restore=ids))
                    except Exception as exc:c.log('WATCH · '+str(exc))
                threading.Thread(target=resume,daemon=True).start()
    def post_notice(message):
        # WebView2 cannot service synchronous JS while handling FormClosing.
        def later():
            try:w.evaluate_js("toast("+json.dumps(message)+")")
            except Exception:pass
        threading.Timer(.1,later).start()
    def closing():
        if api._updates.lock.locked() and api._updates.percent:
            post_notice("Дождись окончания загрузки обновления.")
            return False
        if c.jobs.locked() or c.watching:
            if api._updates.restart:
                api._updates.restart=False
                post_notice("Заверши задачу перед обновлением.")
                return False
            from System.Windows.Forms import MessageBox, MessageBoxButtons, MessageBoxIcon, DialogResult, MessageBoxDefaultButton
            answer=MessageBox.Show(w.native,
                'Да — свернуть в трей и продолжить.\nНет — остановить задачи и WATCH.\nОтмена — оставить окно открытым.',
                'JetVideo · задачи ещё выполняются',MessageBoxButtons.YesNoCancel,
                MessageBoxIcon.Question,MessageBoxDefaultButton.Button3)
            if answer==DialogResult.Yes and tray:
                tray.Visible=True
                threading.Timer(.1,w.hide).start()
            if answer!=DialogResult.No:
                return False
            c.stop.set()
            if c.cut:c.cut.cancel_event.set()
            post_notice("Завершаем задачу. Закрой окно после остановки.")
            return False
    w.events.closing+=closing
    w.events.loaded+=loaded
    try:webview.start(gui='edgechromium',private_mode=True,storage_path=str(c.home/'WebView'))
    finally:
        if tray is not None:tray.Dispose()
        c.cleanup_stop.set()
        server.shutdown()
        server.server_close()
        api._updates.finish()

if __name__=='__main__':
    if sys.argv[1:]==['--apply-update'] and getattr(sys,'frozen',False):
        updater.apply()
        sys.exit()
    home=BASE/'JetVideo Data'
    try:
        with exclusive_workspace(home/'next-instance'):launch(Core(home))
    except Exception as exc:
        ctypes.windll.user32.MessageBoxW(None,str(exc),'JetVideo Next',16)


