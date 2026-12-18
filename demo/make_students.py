"""Generate demo/students.csv: SYNTHETIC student scores for the demo.

No real students. Every row comes from a seeded random generator.
Run from the repo root: python3 demo/make_students.py
"""

import csv
import random
from pathlib import Path

SEED = 20261218
N = 120

rng = random.Random(SEED)
rows = []
for i in range(N):
    class_time = "morning" if i % 2 == 0 else "afternoon"
    cohort = "2024" if rng.random() < 0.5 else "2025"
    study_hours = round(min(max(rng.gauss(6.0, 2.2), 0.5), 14.0), 1)
    base = 58.0 + 2.6 * study_hours + (4.0 if class_time == "morning" else 0.0)
    score = round(min(max(base + rng.gauss(0.0, 8.0), 0.0), 100.0), 1)
    rows.append(
        {
            "student_id": f"SYN{i + 1:03d}",
            "class_time": class_time,
            "cohort": cohort,
            "score": score,
            "study_hours": study_hours,
        }
    )

out = Path(__file__).with_name("students.csv")
with out.open("w", newline="") as fh:
    writer = csv.DictWriter(fh, fieldnames=list(rows[0]))
    writer.writeheader()
    writer.writerows(rows)
print(f"wrote {len(rows)} synthetic rows to {out}")
