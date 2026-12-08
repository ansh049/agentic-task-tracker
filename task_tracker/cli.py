import sys
import argparse
from typing import List
from task_tracker.models import Task
from task_tracker.storage import JSONStorage

class TaskTracker:
    def __init__(self, storage: JSONStorage = None):
        self.storage = storage or JSONStorage()

    def add_task(self, title: str) -> Task:
        tasks = self.storage.load_tasks()
        new_id = max((t.id for t in tasks), default=0) + 1
        task = Task(id=new_id, title=title, completed=False)
        tasks.append(task)
        self.storage.save_tasks(tasks)
        return task

    def list_tasks(self) -> List[Task]:
        return self.storage.load_tasks()

    def complete_task(self, task_id: int) -> bool:
        tasks = self.storage.load_tasks()
        found = False
        for t in tasks:
            if t.id == task_id:
                t.completed = True
                found = True
                break
        if found:
            self.storage.save_tasks(tasks)
        return found

def main(argv=None):
    parser = argparse.ArgumentParser(description="Task Tracker CLI")
    subparsers = parser.add_subparsers(dest="command", required=True)

    # add command
    add_parser = subparsers.add_parser("add", help="Add a new task")
    add_parser.add_argument("title", type=str, help="Task title")

    # list command
    subparsers.add_parser("list", help="List all tasks")

    # complete command
    complete_parser = subparsers.add_parser("complete", help="Mark a task as complete")
    complete_parser.add_argument("id", type=int, help="Task ID")

    args = parser.parse_args(argv)
    tracker = TaskTracker()

    if args.command == "add":
        try:
            task = tracker.add_task(args.title)
            print(f"Added task [{task.id}]: {task.title}")
        except ValueError as e:
            print(f"Error: {e}", file=sys.stderr)
            sys.exit(1)
    elif args.command == "list":
        tasks = tracker.list_tasks()
        if not tasks:
            print("No tasks found.")
        else:
            print(f"{'ID':<5} {'Status':<12} {'Title'}")
            print("-" * 40)
            for t in tasks:
                status = "[x] Completed" if t.completed else "[ ] Pending"
                print(f"{t.id:<5} {status:<12} {t.title}")
    elif args.command == "complete":
        success = tracker.complete_task(args.id)
        if success:
            print(f"Task {args.id} marked as complete.")
        else:
            print(f"Error: Task with ID {args.id} not found.", file=sys.stderr)
            sys.exit(1)

if __name__ == "__main__":
    main()
