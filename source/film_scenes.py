"""Local movie chapter detection and variable-length scene boundaries."""
from bisect import bisect_left, bisect_right
from itertools import groupby
import re

from episode_trim import Interval, validate_removals


def removals(rows, duration):
    if len(rows) > 40:
        raise ValueError('За один проход можно вырезать до 40 отрезков.')
    spans = {}
    for row in rows:
        if not row.get('checked'):
            continue
        start, end = float(row['start']), float(row['end'])
        if not 0 <= start < end <= duration+.001 or end-start < .1:
            raise ValueError('Проверь границы отмеченных вставок.')
        spans[str(len(spans))] = Interval(start, min(duration, end))
    validate_removals(spans, duration)
    return spans


def suggestions(media, duration, dark, black, cuts):
    rows = []
    def add(start, end, label):
        start, end = max(start, 0), min(end, duration)
        if end-start < 1 or any(start < x['end'] and end > x['start'] for x in rows):
            return
        rows.append(dict(start=round(start,3), end=round(end,3), label=label, checked=False))

    for ch in media.get('chapters', []):
        title = ch.get('tags', {}).get('title', '').strip()
        if re.search(r'\b(credits?|outro|opening|intro|logos?|advertisements?|commercials?|sponsor|заставка|титры|титри|реклама|вставка)\b', title, re.I):
            if not re.search(r'post[- ]?credits?|after credits?|после титров|після титрів',title,re.I):
                add(float(ch['start_time']),float(ch['end_time']),title)
    # Sustained bright lettering on a mostly dark background, with short gaps.
    tail = max(0, int(duration - min(duration*.3, 900)))
    runs = []
    for i in range(tail,len(dark)):
        if not dark[i]:
            continue
        if runs and i-runs[-1][-1] <= 3:
            runs[-1].append(i)
        else:
            runs.append([i])
    for run in runs:
        if len(run) >= 12 and len(run) >= .65*(run[-1]-run[0]+1):
            add(run[0],run[-1]+1,'Возможные титры')
    fades = [i for i in range(len(black)) if black[i]]
    transitions = []
    for _, group in groupby(enumerate(fades),lambda x:x[1]-x[0]):
        block = list(group)
        transitions.append((block[0][1],block[-1][1]+1))
    first = next((end for start,end in transitions if 4 <= start <= min(85, duration*.14)),None)
    if first:
        add(0,first,'Возможная заставка')
    for (_,begin),(end,_) in zip(transitions,transitions[1:]):
        if (duration*.1 < begin < duration*.92 and 6 <= end-begin <= 65
                and sum(v>.45 for v in cuts[begin:end]) >= max(3,(end-begin)*.18)):
            add(begin,end,'Возможная вставка между затемнениями')
        if len(rows)>=12:
            break
    return sorted(rows,key=lambda x:x['start'])[:40]


class SceneBoundaries:
    """Index pauses and visual transitions once for all search modes."""
    def __init__(self, motion, volume, lines, cuts, black, chapters, duration):
        self.events = {}
        self.lines = lines
        self.starts = [row[0] for row in lines]
        self.ends = []
        for a,b,_ in lines:
            self.ends.append(max(b,self.ends[-1] if self.ends else 0))

        def mark(t, strength):
            if 0 < t < duration:
                self.events[t] = max(self.events.get(t,0),strength)
        for chapter in chapters:
            for field in ('start_time','end_time'):
                t = float(chapter[field])
                mark(t,10)
        for i in range(2,len(motion)-2):
            if black[i]:
                mark(i+.5,9)
                continue
            silence = min(volume[i-1:i+2])
            change = abs(sum(volume[max(0,i-5):i])/min(i,5) - sum(volume[i:i+5])/len(volume[i:i+5]))
            still = max(0, .5-motion[i])
            score = 2.6*cuts[i] + 2.3*(1-silence) + 3*change + still
            if score >= 2.5 and (cuts[i] > .12 or change > .16 or silence < .12 <= max(volume[i-2:i+3])):
                mark(i,score)
        for i,(a,b,text) in enumerate(lines):
            after = lines[i+1][0] if i+1 < len(lines) else duration
            gap = after-b
            if gap >= .2:
                strength = 1.4 + min(gap,5) + int(text.rstrip().endswith(('.','!','…')))
                if text.rstrip().endswith('?') and gap < 5:
                    strength *= .35
                mark(b+min(.7,gap/2),strength)
                mark(after-min(.4,gap/2),strength)
        self.times = sorted(self.events)

    def speech(self,t):
        index = bisect_right(self.starts,t)-1
        return index>=0 and t < self.ends[index]

    def find(self, center, limit, lo, hi):
        # A quiet break after a reply or a change in location outweighs a single cut.
        left = max(lo,center-limit)
        right = min(hi,center+limit)
        edges = self.times[bisect_left(self.times,left):bisect_right(self.times,right)]
        def edge(bound, direction):
            distance = abs(center-bound)
            choices = [t for t in edges if 4 <= (t-center)*direction <= distance]
            def quality(t):
                score = self.events.get(t,0)
                if t==bound and bound in (lo,hi):
                    score = 8
                j = bisect_right(self.starts,t)
                if self.speech(t):
                    score -= 10
                elif j and j<len(self.lines):
                    pause = self.starts[j]-self.ends[j-1]
                    if pause < 2.5 and self.lines[j-1][2].strip().endswith('?'):
                        score -= 5
                    gap = self.starts[j]-t if direction<0 else t-self.ends[j-1]
                    if gap < .9:
                        score += .8
                d=abs(center-t)
                return score - d*.028 - max(0,12-d)*.32
            choices.append(bound)
            strong = [t for t in choices if self.events.get(t,0)>=8 and not self.speech(t)]
            if strong:
                closest = min(strong,key=lambda t:abs(t-center))
                choices = [t for t in choices if abs(t-center)<=abs(closest-center)]
            return max(choices,key=quality)
        a = edge(max(lo,center-limit+4),-1)
        b = edge(min(hi,center+limit-4),1)
        limited = b-a>limit
        if limited:
            if min(center-a,b-center) > limit*.45:
                # Keep room for a setup and a reaction even in a long continuous shot.
                a=edge(max(lo,center-limit*.58),-1)
                b=edge(min(hi,a+limit),1)
            elif center-a > b-center:
                a=edge(b-limit,-1)
            else:
                b=edge(a+limit,1)
        uncertain = (a>lo and self.events.get(a,0)<3) or (b<hi and self.events.get(b,0)<3)
        caution = uncertain or limited or self.speech(a) or self.speech(b) or b-a>=limit-1
        return round(a,3),round(b,3),caution

