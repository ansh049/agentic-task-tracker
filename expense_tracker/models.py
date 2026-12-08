from dataclasses import dataclass, asdict
from datetime import date
from typing import Dict, Any

@dataclass
class Expense:
    id: int
    amount: float
    category: str
    date_str: str
    description: str

    def __post_init__(self):
        if not isinstance(self.amount, (int, float)) or self.amount <= 0:
            raise ValueError("Amount must be a positive number.")
        if not self.category or not self.category.strip():
            raise ValueError("Category cannot be empty.")
        # Validate date format YYYY-MM-DD
        try:
            parsed_date = date.fromisoformat(self.date_str)
        except ValueError:
            raise ValueError(f"Invalid date format: '{self.date_str}'. Expected YYYY-MM-DD.")
        
        if parsed_date > date.today():
            raise ValueError("Expense date cannot be in the future.")

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'Expense':
        return cls(
            id=int(data["id"]),
            amount=float(data["amount"]),
            category=str(data["category"]),
            date_str=str(data["date_str"]),
            description=str(data.get("description", ""))
        )
