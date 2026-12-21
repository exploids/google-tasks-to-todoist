"""Deciding how the occurrences of Google Tasks recurring tasks are exported to Todoist."""
import logging
from dataclasses import dataclass, field
from datetime import timedelta

from .dates import format_local_date, get_task_dates, is_midnight
from .recurrence import Rule

APPROXIMATE_LABEL = 'recurrence-approximate'
UNKNOWN_LABEL = 'recurrence-unknown'

logger = logging.getLogger(__name__)


@dataclass
class TaskPlan:
    """How to change an occurrence that is exported in place of its rule's other occurrences."""
    date: str | None = None  # The Todoist DATE value; None keeps the occurrence's own date.
    label: str | None = None
    note: str | None = None  # Added to the description.


@dataclass
class RecurringTasks:
    """The plan for a task list's recurring tasks."""
    plans: dict = field(default_factory=dict)  # Task id -> TaskPlan.
    dropped: set = field(default_factory=set)  # Ids of occurrences not exported.


def _scheduled(task):
    return get_task_dates(task).scheduled


def _is_hidden(task):
    """Whether Google hides the task: a past occurrence that was never completed."""
    return task.get('visibility') == 'PAST_HIDDEN'


def _is_open(task):
    """Whether an occurrence is still to be done."""
    return task.get('status') != 'completed' and not _is_hidden(task)


def _latest(tasks):
    """The latest scheduled of the given occurrences (undated ones count as earliest)."""
    def key(task):
        scheduled = _scheduled(task)
        return (True, scheduled.timestamp()) if scheduled is not None else (False, 0)
    return max(tasks, key=key)


def plan_recurring_tasks(tasks_data, recurrences, today, timezone=None):
    """
    Decides how the occurrences of each Google Tasks recurrence rule are exported.

    Google Takeout exports every occurrence of a recurring task as a separate
    task, linked to its rule by `task_recurrence_id`. Past occurrences that were
    never completed are hidden by Google and never exported. Each active rule
    becomes a single recurring Todoist task, built from its latest open
    occurrence (or, when there is none, starting at the rule's next date), and
    its other occurrences are dropped. A finished rule (stopped, or past its
    end) keeps only its latest open occurrence, as a one-off task noting the
    rule; its completed occurrences are left alone and exported as ordinary
    tasks.

    Args:
        tasks_data (list): The task list's Google Tasks.
        recurrences (list): The task list's Google Tasks recurrence rules.
        today (date): The current date, deciding which rules have ended.
        timezone (tzinfo): Fallback for rules without a valid timezone.

    Returns:
        RecurringTasks: The occurrences to change and to drop.
    """
    result = RecurringTasks(dropped={t['id'] for t in tasks_data if _is_hidden(t)})
    for raw_rule in recurrences:
        rule = Rule.from_google(raw_rule)
        if rule is None:
            continue
        instances = [t for t in tasks_data if t.get('task_recurrence_id') == rule.id]
        if not instances:
            continue
        open_instances = [t for t in instances if _is_open(t)]
        if rule.is_finished(today):
            if open_instances:
                latest = _latest(open_instances)
                result.dropped.update(t['id'] for t in open_instances if t is not latest)
                result.plans[latest['id']] = TaskPlan(note=f'Google Tasks recurrence (ended): {rule.describe()}')
            continue

        representative = _latest(open_instances or instances)
        plan = _plan_active_rule(rule, representative, bool(open_instances), today, timezone)
        if plan is None:
            continue
        # The representative may be a hidden occurrence, used only for its title and time.
        result.dropped.update(t['id'] for t in instances)
        result.dropped.discard(representative['id'])
        result.plans[representative['id']] = plan
    return result


def _plan_active_rule(rule, representative, is_open, today, timezone):
    """The TaskPlan for an active rule represented by the given occurrence, or None if it has no dates left."""
    scheduled = _scheduled(representative)
    if scheduled is not None:
        scheduled = scheduled.astimezone(rule.timezone(timezone))
    can_repeat = rule.interval.todoist() is not None

    if is_open and scheduled is not None:
        start = scheduled.date()
        if can_repeat:
            # Todoist repeats from the start date, so snap it to a date of the
            # rule in case the occurrence was moved by hand.
            start = rule.date_on_or_before(start)
    else:
        # Nothing is open, so continue after the latest occurrence, from today on.
        after = today - timedelta(days=1)
        if scheduled is not None:
            after = max(after, scheduled.date())
        start = rule.date_after(after)
    if start is None and can_repeat:
        return None
    time = scheduled.time() if scheduled is not None and not is_midnight(scheduled) else None

    recurring_date = rule.todoist_date(start, time) if can_repeat else None
    if recurring_date is not None and not recurring_date.approximate:
        return TaskPlan(recurring_date.text)

    if recurring_date is None:
        # A rule without dates keeps the date of the occurrence it is exported as.
        date = format_local_date(start, time) if start is not None else None
        label, exported_as, drift = UNKNOWN_LABEL, 'a one-off task', ''
    else:
        date, label = recurring_date.text, APPROXIMATE_LABEL
        exported_as, drift = f'"{recurring_date.text}"', ', which drifts over time'
    logger.warning('"%s": Todoist cannot repeat %s; exported as %s labeled @%s%s.',
                   representative.get('title', ''), rule.describe(), exported_as, label, drift)
    return TaskPlan(date, label, f'Google Tasks recurrence: {rule.describe()}')
