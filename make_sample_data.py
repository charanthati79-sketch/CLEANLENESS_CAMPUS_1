"""Recreate the sample data. WARNING: overwrites data/reports.json."""
import random
from datetime import date, timedelta

from cleanliness.exports import to_csv
from cleanliness.models import CATEGORIES, make_report
from cleanliness.storage import DEFAULT_PATH, Repository

PLACES = ["Main Canteen", "Library", "Block A Washroom", "Hostel Corridor",
          "Parking Area", "Computer Lab 2", "Sports Ground", "Auditorium"]
TEXT = {"Litter": "Wrappers and paper scattered on the floor",
        "Overflowing Bin": "Dustbin is full and spilling over",
        "Washroom": "Washroom floor is wet and unclean",
        "Water Leakage": "Water leaking and forming a puddle",
        "Food Waste": "Leftover food on tables and floor",
        "Dust/Dirt": "Thick dust on surfaces and floor",
        "Other": "General cleaning is required here"}


def main():
    rng = random.Random(42)
    today = date.today()
    reports = []
    for i in range(1, 41):
        age = rng.randint(0, 55)
        category = rng.choice(CATEGORIES)
        reports.append(make_report(i, {
            "report_date": (today - timedelta(days=age)).isoformat(),
            "location": rng.choices(PLACES, weights=[9, 4, 7, 5, 3, 2, 2, 1])[0],
            "category": category, "rating": rng.randint(1, 5),
            "status": rng.choice(["Resolved", "Resolved", "Open", "In Progress"])
                      if age > 3 else "Open",
            "reporter": rng.choice(["Asha", "Ravi", "Meena", "Arjun", "Sara"]),
            "description": TEXT[category]}))
    # Boundary cases: lowest and highest ratings, minimum and maximum text lengths.
    reports[0].rating, reports[1].rating = 1, 5
    reports[0].status = "Open"
    reports[2].description, reports[3].description = "Dirty", "A" * 200
    repo = Repository()
    repo.reports = reports
    repo.save()
    (DEFAULT_PATH.parent / "sample_reports.csv").write_text(to_csv(reports), encoding="utf-8")
    print("Created 40 sample reports.")


if __name__ == "__main__":
    main()
