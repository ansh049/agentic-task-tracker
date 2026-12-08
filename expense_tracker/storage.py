import json
import os
from typing import List
from expense_tracker.models import Expense

class JSONStorage:
    def __init__(self, filepath: str = "expenses.json"):
        self.filepath = filepath

    def save(self, expenses: List[Expense]) -> None:
        data = [e.to_dict() for e in expenses]
        with open(self.filepath, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=4)

    def load(self) -> List[Expense]:
        if not os.path.exists(self.filepath):
            return []
        try:
            with open(self.filepath, 'r', encoding='utf-8') as f:
                content = f.read().strip()
                if not content:
                    return []
                data = json.loads(content)
                if not isinstance(data, list):
                    raise ValueError("Storage file root must be a JSON list.")
                return [Expense.from_dict(item) for item in data]
        except json.JSONDecodeError as e:
            raise ValueError(f"Malformed JSON in storage file: {e}")
        except Exception as e:
            if isinstance(e, ValueError):
                raise
            raise ValueError(f"Error reading storage file: {e}")
