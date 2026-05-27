#!/usr/bin/env python3
"""
Seed script — creates default departments, roles, and a super admin.
Run: python scripts/seed.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from dotenv import load_dotenv
load_dotenv()

from app import create_app, db
from app.models import Department, Employee, RoleEnum

app = create_app()

DEPARTMENTS = [
    {"name": "Engineering",     "description": "Software development and infrastructure"},
    {"name": "Human Resources", "description": "People operations and recruitment"},
    {"name": "Finance",         "description": "Accounting, payroll and budgeting"},
    {"name": "Operations",      "description": "Day-to-day business operations"},
    {"name": "Sales",           "description": "Revenue and client management"},
]

SUPER_ADMIN = {
    "first_name":    "Super",
    "last_name":     "Admin",
    "email":         "admin@office.com",
    "password":      "Admin@1234",
    "employee_code": "EMP-0001",
    "role":          RoleEnum.SUPER_ADMIN,
}


def seed():
    with app.app_context():
        db.create_all()

        # Departments
        for dept_data in DEPARTMENTS:
            if not Department.query.filter_by(name=dept_data["name"]).first():
                dept = Department(**dept_data)
                db.session.add(dept)
                print(f"  ✔ Department: {dept_data['name']}")

        db.session.flush()

        # Super Admin
        if not Employee.query.filter_by(email=SUPER_ADMIN["email"]).first():
            emp = Employee(
                first_name    = SUPER_ADMIN["first_name"],
                last_name     = SUPER_ADMIN["last_name"],
                email         = SUPER_ADMIN["email"],
                employee_code = SUPER_ADMIN["employee_code"],
                role          = SUPER_ADMIN["role"],
            )
            emp.set_password(SUPER_ADMIN["password"])
            db.session.add(emp)
            print(f"  ✔ Super Admin: {SUPER_ADMIN['email']} / {SUPER_ADMIN['password']}")

        db.session.commit()
        print("\n✅ Seed complete!")


if __name__ == "__main__":
    seed()
