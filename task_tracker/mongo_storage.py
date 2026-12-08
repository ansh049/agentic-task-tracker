"""MongoDB-backed storage used by the hosted Streamlit application."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from bson import ObjectId
from pymongo import DESCENDING
from pymongo.collection import Collection

from task_tracker.models import Task


@dataclass(frozen=True)
class StoredTask:
    id: str
    title: str
    completed: bool


class MongoTaskStorage:
    """Persist each task as one document in a MongoDB collection."""

    def __init__(self, collection: Collection[dict[str, Any]]) -> None:
        self.collection = collection

    def list_tasks(self) -> list[StoredTask]:
        documents = self.collection.find(
            {},
            {"title": 1, "completed": 1},
        ).sort("_id", DESCENDING)
        tasks: list[StoredTask] = []
        for document in documents:
            title = document.get("title")
            completed = document.get("completed")
            if not isinstance(title, str) or not isinstance(completed, bool):
                raise TypeError("A task document has an invalid title or completion status.")
            tasks.append(
                StoredTask(
                    id=str(document["_id"]),
                    title=title,
                    completed=completed,
                )
            )
        return tasks

    def add_task(self, title: str) -> StoredTask:
        validated = Task(id=0, title=title)
        document = {
            "title": validated.title,
            "completed": False,
            "created_at": datetime.now(UTC),
        }
        result = self.collection.insert_one(document)
        return StoredTask(
            id=str(result.inserted_id),
            title=validated.title,
            completed=False,
        )

    def complete_task(self, task_id: str) -> bool:
        if not ObjectId.is_valid(task_id):
            return False
        result = self.collection.update_one(
            {"_id": ObjectId(task_id)},
            {"$set": {"completed": True}},
        )
        return result.matched_count > 0
