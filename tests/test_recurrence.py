from datetime import date
from itertools import islice

import pytest

from google_tasks_to_todoist.recurrence import Rule, parse_interval


def schedule(interval, first='2026-01-01', end=None, tz='UTC'):
    result = {'first_instance_date': f'{first}T00:00:00Z', 'interval': interval, 'time_zone': tz}
    if end:
        result['end_condition'] = end
    return result


def parse(sched):
    return Rule.from_google({'id': 'r1', 'schedule': sched})


def dates(sched, n=4):
    return [d.isoformat() for d in islice(parse(sched).dates(), n)]


def todoist_recurrence(interval):
    return parse_interval(interval).todoist()


@pytest.mark.parametrize('interval, expected', [
    ({'daily': {}, 'interval_multiplier': 1}, 'every day'),
    ({'daily': {}, 'interval_multiplier': 2}, 'every 2 days'),
    ({'weekly': {'day_of_week': ['THURSDAY', 'MONDAY']}, 'interval_multiplier': 1}, 'every mon, thu'),
    ({'weekly': {'day_of_week': ['TUESDAY']}, 'interval_multiplier': 3}, 'every 3 weeks'),
    ({'monthly': {'day_of_month': 10}, 'interval_multiplier': 1}, 'every month'),
    ({'monthly': {'day_of_month': 1}, 'interval_multiplier': 6}, 'every 6 months'),
    ({'monthly': {'monthly_day_of_week': {'week_number': 1, 'day_of_week': 'SUNDAY'}}, 'interval_multiplier': 1}, 'every 1st sun'),
    ({'monthly': {'monthly_day_of_week': {'week_number': -1, 'day_of_week': 'FRIDAY'}}, 'interval_multiplier': 1}, 'every last fri'),
    ({'yearly': {'date_of_year': {'month': 3, 'day': 3}}, 'interval_multiplier': 1}, 'every year'),
    ({'yearly': {'date_of_year': {'month': 11, 'day': 1}}, 'interval_multiplier': 3}, 'every 36 months'),
])
def test_todoist_recurrence(interval, expected):
    recurrence = todoist_recurrence(interval)
    assert recurrence.every == expected
    assert not recurrence.approximate


def test_nth_weekday_every_few_months_is_approximate():
    recurrence = todoist_recurrence(
        {'monthly': {'monthly_day_of_week': {'week_number': -1, 'day_of_week': 'FRIDAY'}}, 'interval_multiplier': 6})
    assert recurrence.every == 'every 6 months'
    assert recurrence.approximate


def test_several_weekdays_every_few_weeks_is_unknown():
    assert todoist_recurrence({'weekly': {'day_of_week': ['MONDAY', 'FRIDAY']}, 'interval_multiplier': 2}) is None


def test_daily_dates():
    assert dates(schedule({'daily': {}, 'interval_multiplier': 2})) == ['2026-01-01', '2026-01-03', '2026-01-05', '2026-01-07']


def test_weekly_dates():
    # 2026-01-01 is a Thursday.
    sched = schedule({'weekly': {'day_of_week': ['MONDAY', 'THURSDAY']}, 'interval_multiplier': 1})
    assert dates(sched) == ['2026-01-01', '2026-01-05', '2026-01-08', '2026-01-12']


def test_monthly_dates_clamp_to_month_end():
    sched = schedule({'monthly': {'day_of_month': 31}, 'interval_multiplier': 1}, first='2026-01-31')
    assert dates(sched, 3) == ['2026-01-31', '2026-02-28', '2026-03-31']


def test_monthly_nth_weekday_dates():
    sched = schedule({'monthly': {'monthly_day_of_week': {'week_number': -1, 'day_of_week': 'FRIDAY'}},
                      'interval_multiplier': 6})
    assert dates(sched, 2) == ['2026-01-30', '2026-07-31']


def test_yearly_dates():
    sched = schedule({'yearly': {'date_of_year': {'month': 11, 'day': 1}}, 'interval_multiplier': 3}, first='2029-11-01')
    assert dates(sched, 2) == ['2029-11-01', '2032-11-01']


def test_end_conditions():
    daily = {'daily': {}, 'interval_multiplier': 1}
    assert parse(schedule(daily, end={'date_boundary': '2026-01-05T00:00:00Z'})).last_date == date(2026, 1, 5)
    assert parse(schedule(daily, end={'instance_number_limit': 10})).last_date == date(2026, 1, 10)
    assert parse(schedule(daily)).last_date is None


def test_rule_date_search():
    every_3_weeks = parse(schedule({'weekly': {'day_of_week': ['THURSDAY']}, 'interval_multiplier': 3}))
    assert every_3_weeks.date_on_or_before(date(2026, 1, 25)) == date(2026, 1, 22)
    assert every_3_weeks.date_on_or_before(date(2025, 12, 1)) == date(2026, 1, 1)
    assert every_3_weeks.date_after(date(2026, 1, 22)) == date(2026, 2, 12)


def test_unknown_interval():
    unknown = parse(schedule({'hourly': {}, 'interval_multiplier': 1}))
    assert list(unknown.dates()) == []
    assert unknown.interval.todoist() is None
