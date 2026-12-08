import json
import os
from typing import List
from task_tracker.models import Task

class JSONStorage:
    def __init__(self, filepath: str = "tasks.json"):
        self.filepath = filepath

    def load_tasks(self) -> List[Task]:
        if not os.path.exists(self.filepath):
            return []
        try:
            with open(self.filepath, "r", encoding="utf-8") as f:
                content = f.read().strip()
                if not content:
                    return []
                data = json.loads(content)
                if not isinstance(data, list):
                    return []
                return [Task.from_dict(item) for item in data]
        except (json.JSONDecodeError, KeyError, TypeError, ValueError):
            return []

    def save_tasks(self, tasks: List[Task]) -> None:
        data = [t.to_dict() for t in tasks]
        dir_name = os.path.dirname(self.filepath)
        if dir_name:
            os.makedirs(dir_name, exist_ok=True)
        temp_path = self.filepath + ".tmp"
        with open(temp_path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
        os.replace(temp_path, self.filepath)
