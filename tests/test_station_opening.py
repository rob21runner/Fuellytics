from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from station_opening import opening_status


def station(intervals=None, **overrides):
    days = [{'@id': str(i), '@ferme': '1'} for i in range(1, 8)]
    if intervals:
        for weekday, ranges in intervals.items():
            days[weekday-1] = {'@id': str(weekday), '@ferme': '0', 'horaire': ranges}
    return SimpleNamespace(opening_hours={'jour': days}, automate_24_24=False, **overrides)


def hours(start, end):
    return {'@ouverture': start, '@fermeture': end}


@pytest.mark.parametrize('utc_hour,state', [(7,'closed'),(8,'open'),(11,'closed'),(13,'open'),(17,'closed')])
def test_split_hours_and_boundaries_in_paris(utc_hour, state):
    s = station({1:[hours('09.00','12.00'),hours('14:00','18:00')]})
    assert opening_status(s,datetime(2026,10,26,utc_hour,tzinfo=timezone.utc))['opening_state'] == state


def test_overnight_hours_from_previous_day_even_if_today_is_closed():
    s = station({7:hours('22.00','02.00')})
    assert opening_status(s,datetime(2026,10,26,0,30,tzinfo=timezone.utc))['opening_state'] == 'open'
    assert opening_status(s,datetime(2026,10,26,1,tzinfo=timezone.utc))['opening_state'] == 'closed'


def test_automate_keeps_pumps_open_when_counter_is_closed():
    s = station()
    s.automate_24_24 = True
    assert opening_status(s)['opening_state'] == 'open'
    s.automate_24_24 = False
    s.opening_hours['@automate-24-24'] = '1'
    assert opening_status(s)['opening_state'] == 'open'


@pytest.mark.parametrize('raw',[None,{},'bad json',{'jour':[]},{'jour':{'@id':'1','horaire':hours('bad','18.00')}},{'jour':{'@id':'1','horaire':hours('00.00','00.00')}}])
def test_missing_or_malformed_hours_never_mean_closed(raw):
    s = SimpleNamespace(opening_hours=raw, automate_24_24=False)
    assert opening_status(s,datetime(2026,10,26,12,tzinfo=timezone.utc))['opening_state'] == 'unknown'


def test_summer_time_and_midnight_end():
    s = station({1:hours('09.00','24.00')})
    assert opening_status(s,datetime(2026,7,6,7,tzinfo=timezone.utc))['opening_state'] == 'open'
    assert opening_status(s,datetime(2026,7,6,22,tzinfo=timezone.utc))['opening_state'] == 'closed'


def test_overseas_stations_use_their_local_time_and_local_day():
    intervals = {7: hours('22.00', '02.00')}
    when = datetime(2026, 10, 26, 2, 30, tzinfo=timezone.utc)
    assert opening_status(station(intervals, cp='97110'), when)['opening_state'] == 'open'
    assert opening_status(station(intervals, cp='97400'), when)['opening_state'] == 'closed'
    assert opening_status(station(intervals, cp='13090'), when)['opening_state'] == 'closed'
