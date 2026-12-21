"""Regression tests for localized filenames and preview protection. No network."""
from pathlib import Path
import sys
from threading import Event
from unittest.mock import Mock, patch
sys.path.insert(0, 'source')
import episode_trim as t
from episode_trim import Interval

session = Mock()
session.get.return_value.status_code = 200
session.get.return_value.json.return_value = {'results': [
    {'skipType': 'ed', 'interval': {'startTime': 1317, 'endTime': 1414}, 'episodeLength': 1421}
]}
video = 'Неймовірні Пригоди Джоджо - 01.mp4'
ed = Interval(1317, 1414)
duration = 1423.547
assert t._catalog_intervals(session,video,duration)=={'ed': ed}
session.post.assert_not_called()
assert session.get.call_args.args[0].endswith('/14719/1')
t._catalog_intervals(session,'01.mp4',duration,mal_id=42)
assert session.get.call_args.args[0].endswith('/42/1')
with patch.object(t,'_find_anime',return_value=11) as lookup:
    t._catalog_intervals(session,'Неймовірні Пригоди Джоджо S02E01.mp4',duration)
    assert lookup.called
with patch.object(t,'_transitions',side_effect=[([1316.98],[]),([1409,1411],[Interval(1406.99,1407.448)])]):
    assert t._verify_interval('ffmpeg',video,duration,'ed',ed)==Interval(1316.98,1407.448)
with patch.object(t,'_transitions',return_value=([],[])):
    assert t._verify_interval('ffmpeg',video,duration,'ed',ed) is None
with patch.object(t,'_catalog_intervals',side_effect=AssertionError('offline')):
    a=t.analyse_episode('ffmpeg','ffprobe',video,Event(),inspected_media=({'streams':[]},duration),local_only=True)
    assert not a.confirmed
print('PASS · local names, manual MAL ID, season isolation, preview boundaries, offline mode')
