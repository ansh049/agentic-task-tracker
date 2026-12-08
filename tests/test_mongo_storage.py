from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from bson import ObjectId
from task_tracker.mongo_storage import MongoTaskStorage


class FakeCursor:
    def __init__(self, documents: list[dict]) -> None:
        self.documents = documents

    def sort(self, key: str, direction: int) -> FakeCursor:
        self.documents.sort(
            key=lambda document: document[key],
            reverse=direction < 0,
        )
        return self

    def __iter__(self):
        return iter(self.documents)


class FakeCollection:
    def __init__(self) -> None:
        self.documents: dict[ObjectId, dict] = {}

    def find(self, query: dict, projection: dict) -> FakeCursor:
        del query, projection
        return FakeCursor(
            [
                {"_id": key, **{name: value for name, value in item.items() if name != "_id"}}
                for key, item in self.documents.items()
            ]
        )

    def insert_one(self, document: dict) -> SimpleNamespace:
        object_id = ObjectId()
        self.documents[object_id] = {"_id": object_id, **document}
        return SimpleNamespace(inserted_id=object_id)

    def update_one(self, query: dict, update: dict) -> SimpleNamespace:
        document = self.documents.get(query["_id"])
        if document is None:
            return SimpleNamespace(matched_count=0)
        document.update(update["$set"])
        return SimpleNamespace(matched_count=1)


def test_add_list_complete_and_reject_invalid_task_id() -> None:
    collection = FakeCollection()
    storage = MongoTaskStorage(collection)

    added = storage.add_task("  Prepare demo  ")
    assert added.title == "Prepare demo"
    assert added.completed is False
    assert collection.documents[ObjectId(added.id)]["created_at"].tzinfo == UTC

    listed = storage.list_tasks()
    assert listed == [added]
    assert storage.complete_task(added.id) is True
    assert storage.list_tasks()[0].completed is True
    assert storage.complete_task("not-an-object-id") is False


def test_rejects_empty_titles_without_writing() -> None:
    collection = FakeCollection()
    storage = MongoTaskStorage(collection)

    with pytest.raises(ValueError, match="Task title cannot be empty"):
        storage.add_task("   ")

    assert collection.documents == {}


def test_lists_newest_object_ids_first() -> None:
    collection = FakeCollection()
    storage = MongoTaskStorage(collection)
    earlier = ObjectId.from_datetime(datetime(2025, 1, 1, tzinfo=UTC))
    later = ObjectId.from_datetime(datetime(2025, 1, 2, tzinfo=UTC))
    collection.documents[earlier] = {
        "_id": earlier,
        "title": "Earlier",
        "completed": False,
    }
    collection.documents[later] = {
        "_id": later,
        "title": "Later",
        "completed": False,
    }

    assert [task.title for task in storage.list_tasks()] == ["Later", "Earlier"]


def test_rejects_malformed_task_documents() -> None:
    collection = FakeCollection()
    malformed_id = ObjectId()
    collection.documents[malformed_id] = {
        "_id": malformed_id,
        "title": "Missing completion state",
    }

    with pytest.raises(TypeError, match="invalid title or completion status"):
        MongoTaskStorage(collection).list_tasks()
