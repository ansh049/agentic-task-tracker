from datetime import date
import pytest
from expense_tracker.models import Expense
from expense_tracker.storage import JSONStorage
from expense_tracker.tracker import ExpenseTracker

@pytest.fixture
def tracker(tmp_path):
    storage_path = tmp_path / "expenses.json"
    storage = JSONStorage(str(storage_path))
    return ExpenseTracker(storage=storage)

def test_expense_model_validations():
    today_str = date.today().isoformat()
    
    # Valid
    e = Expense(id=1, amount=50.0, category="Food", date_str=today_str, description="Test")
    assert e.amount == 50.0

    # Invalid amount
    with pytest.raises(ValueError, match="Amount must be a positive number"):
        Expense(id=1, amount=0, category="Food", date_str=today_str, description="")
    with pytest.raises(ValueError, match="Amount must be a positive number"):
        Expense(id=1, amount=-10.0, category="Food", date_str=today_str, description="")

    # Empty category
    with pytest.raises(ValueError, match="Category cannot be empty"):
        Expense(id=1, amount=10.0, category="   ", date_str=today_str, description="")

    # Invalid date format
    with pytest.raises(ValueError, match="Invalid date format"):
        Expense(id=1, amount=10.0, category="Food", date_str="2023-13-40", description="")

    # Future date
    with pytest.raises(ValueError, match="Expense date cannot be in the future"):
        Expense(id=1, amount=10.0, category="Food", date_str="2099-01-01", description="")

def test_add_and_list_expenses(tracker):
    today_str = date.today().isoformat()
    e1 = tracker.add_expense(25.50, "Food", today_str, "Coffee")
    e2 = tracker.add_expense(100.00, "Transport", today_str, "Bus pass")

    expenses = tracker.list_expenses()
    assert len(expenses) == 2
    assert expenses[0].id == 1
    assert expenses[1].amount == 100.00

    # Filter by category
    food_expenses = tracker.list_expenses("Food")
    assert len(food_expenses) == 1
    assert food_expenses[0].description == "Coffee"

    # Case-insensitive category filter
    assert len(tracker.list_expenses("food")) == 1

def test_delete_expense(tracker):
    today_str = date.today().isoformat()
    tracker.add_expense(10.0, "Misc", today_str, "Item 1")
    tracker.add_expense(20.0, "Misc", today_str, "Item 2")

    assert len(tracker.list_expenses()) == 2
    
    success = tracker.delete_expense(1)
    assert success is True
    assert len(tracker.list_expenses()) == 1
    assert tracker.list_expenses()[0].id == 2

    # Delete non-existent
    success_false = tracker.delete_expense(999)
    assert success_false is False

def test_summarize(tracker):
    today_str = date.today().isoformat()
    tracker.add_expense(40.0, "Food", today_str, "Lunch")
    tracker.add_expense(60.0, "Food", today_str, "Dinner")
    tracker.add_expense(200.0, "Rent", today_str, "Room")

    summary = tracker.summarize()
    assert summary["total"] == 300.0
    assert summary["count"] == 3
    assert summary["category_breakdown"]["Food"] == 100.0
    assert summary["category_breakdown"]["Rent"] == 200.0

    food_summary = tracker.summarize("Food")
    assert food_summary["total"] == 100.0
    assert food_summary["count"] == 2
