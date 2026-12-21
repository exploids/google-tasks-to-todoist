import pytest
from datetime import timezone
from zoneinfo import ZoneInfo
from google_tasks_to_todoist.converter import map_google_tasks_to_todoist_tasks

@pytest.fixture
def sample_tasks():
    return [
        {
            "id": "task1",
            "title": "Top-level task",
            "status": "needsAction",
            "due": "2025-08-01T10:00:00Z",
            "notes": "A description for the top-level task.",
            "starred": True,
        },
        {"id": "task2", "title": "Subtask", "parent": "task1", "status": "needsAction", "starred": False},
        {"id": "task3", "title": "Completed task", "status": "completed", "starred": False},
        {"id": "task4", "title": "Another top-level task", "status": "needsAction", "starred": False},
    ]


def test_map_google_tasks_to_todoist_tasks_basic(sample_tasks):
    result = map_google_tasks_to_todoist_tasks(sample_tasks, 1, 4, False, timezone.utc)
    assert len(result) == 3
    assert result[0]["CONTENT"] == "Top-level task"
    assert result[1]["CONTENT"] == "Subtask"
    assert result[2]["CONTENT"] == "Another top-level task"


def test_map_google_tasks_to_todoist_tasks_include_completed(sample_tasks):
    result = map_google_tasks_to_todoist_tasks(sample_tasks, 1, 4, True, timezone.utc)
    assert len(result) == 4
    assert result[2]["CONTENT"] == "Completed task"


def test_subtask_indentation(sample_tasks):
    result = map_google_tasks_to_todoist_tasks(sample_tasks, 1, 4, False, timezone.utc)
    assert result[0]["INDENT"] == 1
    assert result[1]["INDENT"] == 2


def test_priority_mapping(sample_tasks):
    result = map_google_tasks_to_todoist_tasks(sample_tasks, 1, 4, False, timezone.utc)
    assert result[0]["PRIORITY"] == 1
    assert result[1]["PRIORITY"] == 4


def test_date_mapping(sample_tasks):
    result = map_google_tasks_to_todoist_tasks(sample_tasks, 1, 4, False, timezone.utc)
    assert result[0]["DATE"] == "2025-08-01 10:00"


def test_date_from_scheduled_time():
    tasks = [{"id": "a", "title": "A", "status": "needsAction",
              "scheduled_time": [{"current": True, "start": "2026-03-04T07:30:00Z"}]}]
    result = map_google_tasks_to_todoist_tasks(tasks, 1, 4, False, timezone.utc)
    assert result[0]["DATE"] == "2026-03-04 07:30"


def test_scheduled_time_preferred_over_due():
    tasks = [{"id": "a", "title": "A", "status": "needsAction",
              "due": "2026-03-01T00:00:00Z",
              "scheduled_time": [{"current": False, "start": "2026-03-02T09:00:00Z"},
                                 {"current": True, "start": "2026-03-03T10:00:00Z"}]}]
    result = map_google_tasks_to_todoist_tasks(tasks, 1, 4, False, timezone.utc)
    assert result[0]["DATE"] == "2026-03-03 10:00"


def test_no_date():
    tasks = [{"id": "a", "title": "A", "status": "needsAction"}]
    result = map_google_tasks_to_todoist_tasks(tasks, 1, 4, False, timezone.utc)
    assert result[0]["DATE"] == ""


def test_date_converted_to_timezone():
    tasks = [{"id": "a", "title": "A", "status": "needsAction",
              "scheduled_time": [{"current": True, "start": "2026-03-04T07:30:00Z"}]}]
    result = map_google_tasks_to_todoist_tasks(tasks, 1, 4, False, ZoneInfo("Asia/Jerusalem"))
    assert result[0]["DATE"] == "2026-03-04 09:30"


@pytest.mark.parametrize("start, expected", [
    ("2026-01-14T22:00:00Z", "2026-01-15"),  # winter, UTC+2
    ("2026-07-14T21:00:00Z", "2026-07-15"),  # summer, UTC+3
])
def test_local_midnight_is_date_only(start, expected):
    tasks = [{"id": "a", "title": "A", "status": "needsAction",
              "scheduled_time": [{"current": True, "start": start}]}]
    result = map_google_tasks_to_todoist_tasks(tasks, 1, 4, False, ZoneInfo("Asia/Jerusalem"))
    assert result[0]["DATE"] == expected


def _task_with_due(**extra):
    return {"id": "a", "title": "A", "status": "needsAction",
            "due": "2026-02-23T22:00:00Z",
            "scheduled_time": [{"current": True, "start": "2026-02-24T20:00:00Z"}], **extra}


def test_due_noted_in_description_by_default():
    result = map_google_tasks_to_todoist_tasks([_task_with_due(notes="Notes")], 1, 4, False, ZoneInfo("Asia/Jerusalem"))
    assert result[0]["DATE"] == "2026-02-24 22:00"
    assert result[0]["DESCRIPTION"] == "Notes\n\nGoogle due date: 2026-02-24"
    assert result[0]["DEADLINE"] == ""


def test_due_as_deadline():
    result = map_google_tasks_to_todoist_tasks([_task_with_due()], 1, 4, False, ZoneInfo("Asia/Jerusalem"), use_deadlines=True)
    assert result[0]["DESCRIPTION"] == ""
    assert result[0]["DEADLINE"] == "2026-02-24"
    assert result[0]["DEADLINE_LANG"] == "en"


def test_due_without_scheduled_time_is_the_date():
    tasks = [{"id": "a", "title": "A", "status": "needsAction", "due": "2026-02-23T22:00:00Z"}]
    result = map_google_tasks_to_todoist_tasks(tasks, 1, 4, False, ZoneInfo("Asia/Jerusalem"), use_deadlines=True)
    assert result[0]["DATE"] == "2026-02-24"
    assert result[0]["DEADLINE"] == ""
    assert result[0]["DESCRIPTION"] == ""


def test_links_added_to_description():
    keep = "https://keep.google.com/u/0/#NOTE/abc"
    tasks = [
        {"id": "a", "title": "A", "status": "needsAction",
         "links": [{"link": keep, "is_creation_point": True, "type": "keep"}]},
        {"id": "b", "title": "B", "status": "needsAction", "notes": "Notes",
         "links": [{"link": keep, "type": "keep"},
                   {"link": "https://mail.google.com/mail/#x", "type": "email", "desc": "Re: Homework "},
                   {"link": "https://example.com/p", "type": "unknown", "desc": "https://example.com/p"}]},
    ]
    result = map_google_tasks_to_todoist_tasks(tasks, 1, 4, False, timezone.utc)
    assert result[0]["DESCRIPTION"] == f"Google Keep: {keep}"
    assert result[1]["DESCRIPTION"] == (
        f"Notes\n\nGoogle Keep: {keep}\nEmail (Re: Homework): https://mail.google.com/mail/#x\nLink: https://example.com/p")
