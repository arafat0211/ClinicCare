"""Load demo data: ``python -m clinic.seed [db_path]``."""
from __future__ import annotations

import os
import sys

from .container import Container, build_container
from .services.doctors import uniform_hours

WEEKDAYS = range(0, 5)  # Monday-Friday


def seed(container: Container) -> bool:
    """Insert sample doctors and patients if the database is empty."""
    if container.doctors.list_all() or container.patients.list_all():
        return False
    d = container.doctors
    d.add_doctor("Ayesha Rahman", "General Practice", 500,
                 uniform_hours(WEEKDAYS, "09:00", "13:00"))
    d.add_doctor("Tanvir Hasan", "Cardiology", 1200, uniform_hours(WEEKDAYS, "14:00", "18:00"))
    d.add_doctor("Nusrat Jahan", "Paediatrics", 800, uniform_hours(range(0, 6), "10:00", "16:00"))
    p = container.patients
    p.register("Karim Uddin", "1955-03-12", "01711000001", has_insurance=False)
    p.register("Sadia Islam", "1994-07-30", "01811000002", email="sadia@example.com",
               has_insurance=True, preferred_channel="email")
    p.register("Rafi Ahmed", "2012-11-05", "01911000003")
    return True


def main(argv=None) -> None:
    argv = sys.argv[1:] if argv is None else argv
    path = argv[0] if argv else os.environ.get("CLINIC_DB", "data/clinic.db")
    container = build_container(path)
    try:
        done = seed(container)
    finally:
        container.db.close()
    print("Seeded demo data." if done else "Database already has data; nothing done.")


if __name__ == "__main__":  # pragma: no cover
    main()
