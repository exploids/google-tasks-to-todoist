from datetime import date, timezone
from itertools import islice

import pytest

from google_tasks_to_todoist.converter import map_google_tasks_to_todoist_tasks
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


TODAY = date(2026, 12, 10)


def occurrence(id, start, status='needsAction', rule='r1', **extra):
    return {'id': id, 'title': f'Task {id}', 'status': status, 'task_recurrence_id': rule,
            'scheduled_time': [{'current': True, 'start': start}], **extra}


def convert(tasks, recurrences, include_completed=False):
    return map_google_tasks_to_todoist_tasks(
        tasks, 1, 4, include_completed, timezone.utc, recurrences=recurrences, today=TODAY)


def rule(interval, first='2026-01-01', end=None, tz='Asia/Jerusalem', **extra):
    return {'id': 'r1', 'schedule': schedule(interval, first, end, tz), **extra}


WEEKLY_THURSDAY = {'weekly': {'day_of_week': ['THURSDAY']}, 'interval_multiplier': 1}


def test_open_occurrences_become_one_recurring_task():
    tasks = [
        occurrence('a', '2026-11-25T22:00:00Z', status='completed'),
        occurrence('b', '2026-12-02T22:00:00Z', notes='Old notes'),
        occurrence('c', '2026-12-09T22:00:00Z', notes='Latest notes'),
        {'id': 'x', 'title': 'Unrelated', 'status': 'needsAction'},
    ]
    result = convert(tasks, [rule(WEEKLY_THURSDAY)])
    assert [r['CONTENT'] for r in result] == ['Task c', 'Unrelated']
    # Midnight in the rule's timezone is a date-only task.
    assert result[0]['DATE'] == 'every thu starting 2026-12-10'
    assert result[0]['DESCRIPTION'] == 'Latest notes'


def test_time_taken_from_occurrence_in_rule_timezone():
    result = convert([occurrence('a', '2026-12-10T05:30:00Z')], [rule(WEEKLY_THURSDAY)])
    assert result[0]['DATE'] == 'every thu at 07:30 starting 2026-12-10'


def test_moved_occurrence_snaps_to_rule_date():
    every_3_weeks = {'weekly': {'day_of_week': ['THURSDAY']}, 'interval_multiplier': 3}
    # Moved from Thursday 2026-01-22 to Monday 2026-01-26.
    result = convert([occurrence('a', '2026-01-25T22:00:00Z')], [rule(every_3_weeks)])
    assert result[0]['DATE'] == 'every 3 weeks starting 2026-01-22'


def test_all_done_starts_at_next_rule_date():
    tasks = [occurrence('a', '2026-12-03T22:00:00Z', status='completed')]
    result = convert(tasks, [rule(WEEKLY_THURSDAY)])
    assert [r['CONTENT'] for r in result] == ['Task a']
    assert result[0]['DATE'] == 'every thu starting 2026-12-10'


def test_end_date_becomes_until():
    end = {'instance_number_limit': 400}
    result = convert([occurrence('a', '2026-12-09T22:00:00Z')], [rule(WEEKLY_THURSDAY, end=end)])
    assert result[0]['DATE'] == 'every thu starting 2026-12-10 until 2033-08-25'


@pytest.mark.parametrize('extra', [
    {'stopped': True},
    {'end': {'date_boundary': '2026-12-01T00:00:00Z'}},
    {'end': {'instance_number_limit': 3}},
])
def test_finished_rules_keep_latest_open_occurrence(extra):
    tasks = [
        occurrence('a', '2026-01-07T22:00:00Z', status='completed'),
        occurrence('b', '2026-01-14T22:00:00Z'),
        occurrence('c', '2026-01-21T22:00:00Z', notes='Notes'),
    ]
    finished = rule(WEEKLY_THURSDAY, end=extra.get('end'), **{k: v for k, v in extra.items() if k != 'end'})
    result = convert(tasks, [finished])
    assert [(r['CONTENT'], r['DATE']) for r in result] == [('Task c', '2026-01-21 22:00')]
    assert result[0]['DESCRIPTION'].startswith('Notes\n\nGoogle Tasks recurrence (ended): every week on Thursday')
    result = convert(tasks, [finished], include_completed=True)
    assert [r['CONTENT'] for r in result] == ['Task a', 'Task c']


def test_approximate_rule_is_labeled_and_warned(caplog):
    last_friday_twice_a_year = {'monthly': {'monthly_day_of_week': {'week_number': -1, 'day_of_week': 'FRIDAY'}},
                                'interval_multiplier': 6}
    result = convert([occurrence('a', '2026-07-30T21:00:00Z', notes='Notes')],
                     [rule(last_friday_twice_a_year)])
    assert result[0]['CONTENT'] == 'Task a @recurrence-approximate'
    assert result[0]['DATE'] == 'every 6 months starting 2026-07-31'
    assert result[0]['DESCRIPTION'] == (
        'Notes\n\nGoogle Tasks recurrence: every 6 months on the last Friday, starting 2026-01-01 (Asia/Jerusalem)')
    assert len(caplog.records) == 1 and 'Task a' in caplog.records[0].getMessage()


def test_unknown_rule_is_a_labeled_one_off_task(caplog):
    every_2_weeks_mon_fri = {'weekly': {'day_of_week': ['MONDAY', 'FRIDAY']}, 'interval_multiplier': 2}
    result = convert([occurrence('a', '2026-01-02T08:00:00Z'), occurrence('b', '2026-01-05T08:00:00Z')],
                     [rule(every_2_weeks_mon_fri)])
    assert len(result) == 1
    assert result[0]['CONTENT'] == 'Task b @recurrence-unknown'
    assert result[0]['DATE'] == '2026-01-05 10:00'
    assert 'every 2 weeks on Monday, Friday' in result[0]['DESCRIPTION']
    assert len(caplog.records) == 1 and 'recurrence-unknown' in caplog.records[0].getMessage()


def test_occurrence_dated_only_by_due():
    every_2_weeks = {'weekly': {'day_of_week': ['MONDAY']}, 'interval_multiplier': 2}
    task = {'id': 'a', 'title': 'Task a', 'status': 'needsAction', 'task_recurrence_id': 'r1',
            'due': '2026-11-29T22:00:00Z'}
    result = convert([task], [rule(every_2_weeks, first='2026-11-16')])
    assert result[0]['DATE'] == 'every 2 weeks starting 2026-11-30'


WEEKLY_MONDAY = {'weekly': {'day_of_week': ['MONDAY']}, 'interval_multiplier': 1}


def test_hidden_occurrences_of_finished_rule_are_dropped():
    tasks = [occurrence('a', '2022-02-15T19:00:00Z', visibility='PAST_HIDDEN')]
    finished = rule(WEEKLY_THURSDAY, first='2022-02-15', end={'date_boundary': '2022-02-21T00:00:00Z'})
    assert convert(tasks, [finished]) == []
    assert convert(tasks, [finished], include_completed=True) == []


def test_hidden_occurrences_do_not_count_as_open():
    # Missed (hidden) Mondays, then the latest Monday completed.
    tasks = [
        occurrence('a', '2026-11-23T16:00:00Z', visibility='PAST_HIDDEN'),
        occurrence('b', '2026-11-30T16:00:00Z', visibility='PAST_HIDDEN'),
        occurrence('c', '2026-12-07T16:00:00Z', status='completed'),
    ]
    result = convert(tasks, [rule(WEEKLY_MONDAY, first='2026-01-05')])
    assert [r['CONTENT'] for r in result] == ['Task c']
    assert result[0]['DATE'] == 'every mon at 18:00 starting 2026-12-14'


def test_nothing_open_starts_from_today():
    tasks = [occurrence('a', '2026-06-01T16:00:00Z', visibility='PAST_HIDDEN')]
    result = convert(tasks, [rule(WEEKLY_MONDAY, first='2026-01-05')])
    assert result[0]['DATE'] == 'every mon at 19:00 starting 2026-12-14'


def test_hidden_occurrence_without_its_rule_is_dropped():
    tasks = [occurrence('a', '2026-11-30T16:00:00Z', rule='deleted', visibility='PAST_HIDDEN'),
             {'id': 'x', 'title': 'Unrelated', 'status': 'needsAction'}]
    assert [r['CONTENT'] for r in convert(tasks, [])] == ['Unrelated']


def test_rule_without_dates_and_nothing_open_keeps_latest_occurrence(caplog):
    hourly = {'hourly': {}, 'interval_multiplier': 1}
    tasks = [occurrence('a', '2026-01-02T08:00:00Z', status='completed'),
             occurrence('b', '2026-01-05T08:00:00Z', status='completed')]
    result = convert(tasks, [rule(hourly)], include_completed=True)
    assert [(r['CONTENT'], r['DATE']) for r in result] == [('Task b @recurrence-unknown', '2026-01-05 08:00')]
    assert len(caplog.records) == 1 and 'recurrence-unknown' in caplog.records[0].getMessage()
