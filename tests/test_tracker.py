import pytest
from task_tracker.models import Task
from task_tracker.storage import JSONStorage
from task_tracker.cli import TaskTracker

@pytest.fixture
def tracker(tmp_path):
    storage_path = tmp_path / "tasks.json"
    storage = JSONStorage(str(storage_path))
    return TaskTracker(storage=storage)

def test_task_model_validations():
    t = Task(id=1, title="Buy milk")
    assert t.title == "Buy milk"
    assert t.completed is False

    with pytest.raises(ValueError, match="Task title cannot be empty or whitespace"):
        Task(id=1, title="")
    with pytest.raises(ValueError, match="Task title cannot be empty or whitespace"):
        Task(id=1, title="   ")

def test_add_and_list_tasks(tracker):
    t1 = tracker.add_task("First Task")
    t2 = tracker.add_task("Second Task")

    tasks = tracker.list_tasks()
    assert len(tasks) == 2
    assert tasks[0].id == 1
    assert tasks[0].title == "First Task"
    assert tasks[0].completed is False
    assert tasks[1].id == 2
    assert tasks[1].title == "Second Task"

def test_complete_task(tracker):
    tracker.add_task("Task to complete")
    assert len(tracker.list_tasks()) == 1
    assert tracker.list_tasks()[0].completed is False

    success = tracker.complete_task(1)
    assert success is True
    assert tracker.list_tasks()[0].completed is True

    success_false = tracker.complete_task(999)
    assert success_false is False

def test_corrupted_storage(tmp_path):
    storage_path = tmp_path / "corrupted.json"
    storage_path.write_text("{ invalid json ")
    storage = JSONStorage(str(storage_path))
    tracker = TaskTracker(storage=storage)
    
    assert tracker.list_tasks() == []
    task = tracker.add_task("Recovery Task")
    assert len(tracker.list_tasks()) == 1
    assert tracker.list_tasks()[0].title == "Recovery Task"
