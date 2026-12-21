"""Only local editing operations can be reopened. Never replay publication jobs."""
import json
import threading
from pathlib import Path
from recovery_files import write_checkpoint

_lock = threading.RLock()


def read_project(path, field):
    with _lock:
        for file in (path, path.with_suffix('.bak')):
            try:
                data=json.loads(file.read_text('utf-8-sig'))
                if not isinstance(data[field],dict):
                    continue
                if field=='state':
                    if not isinstance(data['sources'],dict) or not isinstance(data[field]['rows'],list) or 'step' not in data[field]:
                        continue
                elif not isinstance(data['paths'],dict) or 'layers' not in data[field] or 'clips' not in data[field]:
                    continue
                return data,file!=path
            except (ValueError,OSError,KeyError,TypeError):
                continue
    raise ValueError('Не удалось прочитать проект и резервную копию. Сохрани оба файла для восстановления.')


def save_project(path, data, field):
    with _lock:
        if path.is_file():
            try:
                prev,backup=read_project(path, field)
            except ValueError:
                raise ValueError('Проект повреждён. Перезапись заблокирована, сохрани копию проекта.')
            if not backup:
                write_checkpoint(path.with_suffix('.bak'),prev)
        write_checkpoint(path,data)


def begin(c,cmd,d):
    key=d.get('flowKey')
    if cmd not in ('renderMontage','flowReview','analyze','speech','burn','split'):
        return None
    if not key and cmd in ('analyze','flowReview'):
        return None
    if key and not c.auto_edit.project_path(key).is_file():
        raise ValueError('Сначала сохрани проект автомонтажа')
    data=dict(task=cmd,key=key,sample=bool(d.get('project',{}).get('sample')))
    if cmd in ('speech','burn') and not key:
        data.update(source=str(c.paths[d['id']]),id=d['id'])
    marker=c.home/'editing-active.json'
    write_checkpoint(marker,data)
    return marker


def interrupted(c):
    marker=c.home/'editing-active.json'
    try:
        data=json.loads(marker.read_text('utf8'))
        task=data['task']
        if task not in ('renderMontage','flowReview','analyze','speech','burn','split'):
            raise ValueError
    except FileNotFoundError:
        data={}
        task=None
    except (ValueError,TypeError,KeyError):
        raise ValueError('Повреждена запись о прерванной задаче. Проверь сохранённые проекты.')
    result=dict(task=task,key=data.get('key'),sample=data.get('sample',False))
    if task in ('speech','burn') and not result['key']:
        result['id']=data.get('id')
    if (c.home/'cut.json').exists():
        from split_recovery import SplitRecovery
        try:
            saved=SplitRecovery.load(c.home/'cut.json')
            result['split']=dict(folder=str(saved.output),parts=len(saved.data['parts']),token=saved.data['id'],
                                 key=saved.options.get('flowKey'))
        except (OSError,RuntimeError):
            result['splitError']=True
    return result


def restore_source(c,key):
    data=json.loads((c.home/'editing-active.json').read_text('utf8'))
    if data.get('task') not in ('speech','burn') or data.get('id')!=key:
        raise ValueError('Открой исходник заново')
    path=Path(data['source'])
    if not path.is_file() or c.register(path)['id']!=key:
        raise ValueError('Файл изменился или перемещён. Верни исходник на прежнее место.')
    c.library[key]=c.register(path)
    return key
