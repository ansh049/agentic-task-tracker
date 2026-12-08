import os
import pytest
from expense_tracker.models import Expense
from expense_tracker.storage import JSONStorage

@pytest.fixture
def temp_storage(tmp_path):
    file_path = tmp_path / "test_expenses.json"
    return JSONStorage(str(file_path))

def test_save_and_load(temp_storage):
    e1 = Expense(id=1, amount=10.5, category="Food", date_str="2023-10-01", description="Lunch")
    e2 = Expense(id=2, amount=100.0, category="Rent", date_str="2023-10-02", description="Oct")
    
    temp_storage.save([e1, e2])
    loaded = temp_storage.load()
    
    assert len(loaded) == 2
    assert loaded[0].id == 1
    assert loaded[0].amount == 10.5
    assert loaded[0].category == "Food"
    assert loaded[1].description == "Oct"

def test_load_nonexistent_file(temp_storage):
    loaded = temp_storage.load()
    assert loaded == []

def test_load_malformed_json(temp_storage):
    with open(temp_storage.filepath, 'w') as f:
        f.write("{ invalid json ")
    
    with pytest.raises(ValueError, match="Malformed JSON"):
        temp_storage.load()

def test_load_invalid_structure(temp_storage):
    with open(temp_storage.filepath, 'w') as f:
        f.write('{"not": "a list"}')
    
    with pytest.raises(ValueError, match="Storage file root must be a JSON list"):
        temp_storage.load()
