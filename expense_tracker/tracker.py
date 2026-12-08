from typing import List, Dict, Optional, Any
from expense_tracker.models import Expense
from expense_tracker.storage import JSONStorage

class ExpenseTracker:
    def __init__(self, storage: Optional[JSONStorage] = None):
        self.storage = storage or JSONStorage()
        self.expenses: List[Expense] = self.storage.load()

    def _generate_id(self) -> int:
        if not self.expenses:
            return 1
        return max(e.id for e in self.expenses) + 1

    def add_expense(self, amount: float, category: str, date_str: str, description: str = "") -> Expense:
        new_id = self._generate_id()
        expense = Expense(id=new_id, amount=amount, category=category.strip(), date_str=date_str, description=description.strip())
        self.expenses.append(expense)
        self.storage.save(self.expenses)
        return expense

    def list_expenses(self, category: Optional[str] = None) -> List[Expense]:
        if category:
            cat_lower = category.lower()
            return [e for e in self.expenses if e.category.lower() == cat_lower]
        return list(self.expenses)

    def delete_expense(self, expense_id: int) -> bool:
        initial_len = len(self.expenses)
        self.expenses = [e for e in self.expenses if e.id != expense_id]
        if len(self.expenses) < initial_len:
            self.storage.save(self.expenses)
            return True
        return False

    def summarize(self, category: Optional[str] = None) -> Dict[str, Any]:
        target_expenses = self.list_expenses(category)
        total = sum(e.amount for e in target_expenses)
        count = len(target_expenses)

        category_breakdown: Dict[str, float] = {}
        for e in self.expenses:
            category_breakdown[e.category] = category_breakdown.get(e.category, 0.0) + e.amount

        return {
            "total": total,
            "count": count,
            "category_breakdown": category_breakdown
        }
