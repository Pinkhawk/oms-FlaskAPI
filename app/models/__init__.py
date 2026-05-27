from datetime import datetime, date
from app import db
import bcrypt


# ── Enums ──────────────────────────────────────────────────────────────────────
class RoleEnum:
    SUPER_ADMIN = "super_admin"
    ADMIN = "admin"
    HR = "hr"
    MANAGER = "manager"
    EMPLOYEE = "employee"

    ALL = [SUPER_ADMIN, ADMIN, HR, MANAGER, EMPLOYEE]


class LeaveStatus:
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    CANCELLED = "cancelled"


class LeaveType:
    CASUAL = "casual"
    SICK = "sick"
    ANNUAL = "annual"
    UNPAID = "unpaid"
    MATERNITY = "maternity"
    PATERNITY = "paternity"


class AttendanceStatus:
    PRESENT = "present"
    ABSENT = "absent"
    HALF_DAY = "half_day"
    ON_LEAVE = "on_leave"


class PayrollStatus:
    PENDING = "pending"
    PROCESSED = "processed"
    PAID = "paid"


# ── Models ─────────────────────────────────────────────────────────────────────

class Department(db.Model):
    __tablename__ = "departments"

    id          = db.Column(db.Integer, primary_key=True)
    name        = db.Column(db.String(100), unique=True, nullable=False)
    description = db.Column(db.Text)
    manager_id  = db.Column(db.Integer, db.ForeignKey("employees.id"), nullable=True)
    created_at  = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at  = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    employees   = db.relationship("Employee", foreign_keys="Employee.department_id", back_populates="department", lazy="dynamic")
    manager     = db.relationship("Employee", foreign_keys=[manager_id], post_update=True)

    def to_dict(self):
        return {
            "id": self.id,
            "name": self.name,
            "description": self.description,
            "manager_id": self.manager_id,
            "employee_count": self.employees.count(),
            "created_at": self.created_at.isoformat(),
        }


class Employee(db.Model):
    __tablename__ = "employees"

    id              = db.Column(db.Integer, primary_key=True)
    employee_code   = db.Column(db.String(20), unique=True, nullable=False)
    first_name      = db.Column(db.String(50), nullable=False)
    last_name       = db.Column(db.String(50), nullable=False)
    email           = db.Column(db.String(120), unique=True, nullable=False)
    password_hash   = db.Column(db.String(255))
    phone           = db.Column(db.String(20))
    role            = db.Column(db.String(20), default=RoleEnum.EMPLOYEE, nullable=False)
    department_id   = db.Column(db.Integer, db.ForeignKey("departments.id"), nullable=True)
    designation     = db.Column(db.String(100))
    date_of_joining = db.Column(db.Date, default=date.today)
    date_of_birth   = db.Column(db.Date)
    address         = db.Column(db.Text)
    is_active       = db.Column(db.Boolean, default=True)
    oauth_provider  = db.Column(db.String(20))   # google, github, etc.
    oauth_id        = db.Column(db.String(100))
    avatar_url      = db.Column(db.String(255))
    created_at      = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at      = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    department      = db.relationship("Department", foreign_keys=[department_id], back_populates="employees")
    attendance      = db.relationship("Attendance", back_populates="employee", lazy="dynamic")
    leaves          = db.relationship("Leave", foreign_keys="Leave.employee_id", back_populates="employee", lazy="dynamic")
    payrolls        = db.relationship("Payroll", back_populates="employee", lazy="dynamic")

    def set_password(self, password: str):
        self.password_hash = bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()

    def check_password(self, password: str) -> bool:
        if not self.password_hash:
            return False
        return bcrypt.checkpw(password.encode(), self.password_hash.encode())

    @property
    def full_name(self):
        return f"{self.first_name} {self.last_name}"

    def to_dict(self, include_sensitive=False):
        data = {
            "id": self.id,
            "employee_code": self.employee_code,
            "first_name": self.first_name,
            "last_name": self.last_name,
            "full_name": self.full_name,
            "email": self.email,
            "phone": self.phone,
            "role": self.role,
            "department_id": self.department_id,
            "department": self.department.name if self.department else None,
            "designation": self.designation,
            "date_of_joining": self.date_of_joining.isoformat() if self.date_of_joining else None,
            "is_active": self.is_active,
            "avatar_url": self.avatar_url,
            "created_at": self.created_at.isoformat(),
        }
        if include_sensitive:
            data.update({
                "date_of_birth": self.date_of_birth.isoformat() if self.date_of_birth else None,
                "address": self.address,
                "oauth_provider": self.oauth_provider,
            })
        return data


class TokenBlocklist(db.Model):
    """Stores revoked JWT JTIs for logout."""
    __tablename__ = "token_blocklist"

    id         = db.Column(db.Integer, primary_key=True)
    jti        = db.Column(db.String(36), nullable=False, index=True)
    token_type = db.Column(db.String(10), nullable=False)  # access | refresh
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    expires_at = db.Column(db.DateTime, nullable=False)


class Attendance(db.Model):
    __tablename__ = "attendance"

    id           = db.Column(db.Integer, primary_key=True)
    employee_id  = db.Column(db.Integer, db.ForeignKey("employees.id"), nullable=False)
    date         = db.Column(db.Date, default=date.today, nullable=False)
    check_in     = db.Column(db.DateTime)
    check_out    = db.Column(db.DateTime)
    status       = db.Column(db.String(20), default=AttendanceStatus.PRESENT)
    work_hours   = db.Column(db.Float, default=0.0)
    notes        = db.Column(db.Text)
    created_at   = db.Column(db.DateTime, default=datetime.utcnow)

    employee     = db.relationship("Employee", back_populates="attendance")

    __table_args__ = (db.UniqueConstraint("employee_id", "date", name="uq_attendance_employee_date"),)

    def calculate_work_hours(self):
        if self.check_in and self.check_out:
            delta = self.check_out - self.check_in
            self.work_hours = round(delta.total_seconds() / 3600, 2)

    def to_dict(self):
        return {
            "id": self.id,
            "employee_id": self.employee_id,
            "employee_name": self.employee.full_name if self.employee else None,
            "date": self.date.isoformat(),
            "check_in": self.check_in.isoformat() if self.check_in else None,
            "check_out": self.check_out.isoformat() if self.check_out else None,
            "status": self.status,
            "work_hours": self.work_hours,
            "notes": self.notes,
        }


class Leave(db.Model):
    __tablename__ = "leaves"

    id              = db.Column(db.Integer, primary_key=True)
    employee_id     = db.Column(db.Integer, db.ForeignKey("employees.id"), nullable=False)
    leave_type      = db.Column(db.String(20), nullable=False)
    start_date      = db.Column(db.Date, nullable=False)
    end_date        = db.Column(db.Date, nullable=False)
    total_days      = db.Column(db.Integer)
    reason          = db.Column(db.Text, nullable=False)
    status          = db.Column(db.String(20), default=LeaveStatus.PENDING)
    reviewed_by     = db.Column(db.Integer, db.ForeignKey("employees.id"), nullable=True)
    review_comment  = db.Column(db.Text)
    reviewed_at     = db.Column(db.DateTime)
    applied_at      = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at      = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    employee        = db.relationship("Employee", foreign_keys=[employee_id], back_populates="leaves")
    reviewer        = db.relationship("Employee", foreign_keys=[reviewed_by])

    def calculate_days(self):
        delta = (self.end_date - self.start_date).days + 1
        self.total_days = delta

    def to_dict(self):
        return {
            "id": self.id,
            "employee_id": self.employee_id,
            "employee_name": self.employee.full_name if self.employee else None,
            "leave_type": self.leave_type,
            "start_date": self.start_date.isoformat(),
            "end_date": self.end_date.isoformat(),
            "total_days": self.total_days,
            "reason": self.reason,
            "status": self.status,
            "reviewed_by": self.reviewed_by,
            "reviewer_name": self.reviewer.full_name if self.reviewer else None,
            "review_comment": self.review_comment,
            "reviewed_at": self.reviewed_at.isoformat() if self.reviewed_at else None,
            "applied_at": self.applied_at.isoformat(),
        }


class Payroll(db.Model):
    __tablename__ = "payroll"

    id              = db.Column(db.Integer, primary_key=True)
    employee_id     = db.Column(db.Integer, db.ForeignKey("employees.id"), nullable=False)
    month           = db.Column(db.Integer, nullable=False)  # 1-12
    year            = db.Column(db.Integer, nullable=False)
    basic_salary    = db.Column(db.Numeric(12, 2), nullable=False)
    hra             = db.Column(db.Numeric(12, 2), default=0)
    allowances      = db.Column(db.Numeric(12, 2), default=0)
    deductions      = db.Column(db.Numeric(12, 2), default=0)
    tax             = db.Column(db.Numeric(12, 2), default=0)
    net_salary      = db.Column(db.Numeric(12, 2))
    status          = db.Column(db.String(20), default=PayrollStatus.PENDING)
    paid_at         = db.Column(db.DateTime)
    payment_ref     = db.Column(db.String(100))
    notes           = db.Column(db.Text)
    created_at      = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at      = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    employee        = db.relationship("Employee", back_populates="payrolls")

    __table_args__ = (db.UniqueConstraint("employee_id", "month", "year", name="uq_payroll_employee_month_year"),)

    def calculate_net_salary(self):
        self.net_salary = float(self.basic_salary) + float(self.hra) + float(self.allowances) - float(self.deductions) - float(self.tax)

    def to_dict(self):
        return {
            "id": self.id,
            "employee_id": self.employee_id,
            "employee_name": self.employee.full_name if self.employee else None,
            "month": self.month,
            "year": self.year,
            "basic_salary": float(self.basic_salary),
            "hra": float(self.hra),
            "allowances": float(self.allowances),
            "deductions": float(self.deductions),
            "tax": float(self.tax),
            "net_salary": float(self.net_salary) if self.net_salary else None,
            "status": self.status,
            "paid_at": self.paid_at.isoformat() if self.paid_at else None,
            "payment_ref": self.payment_ref,
            "created_at": self.created_at.isoformat(),
        }
