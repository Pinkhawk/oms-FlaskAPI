from app import celery, db
from app.models import Employee, Payroll, Leave, Attendance, PayrollStatus, LeaveStatus, AttendanceStatus
from datetime import date, datetime
import logging

logger = logging.getLogger(__name__)


@celery.task(bind=True, max_retries=3, default_retry_delay=60)
def process_monthly_payroll(self, month: int, year: int):
    """
    Auto-generate payroll records for all active employees for a given month/year.
    Triggered by admin or cron.
    """
    try:
        employees = Employee.query.filter_by(is_active=True).all()
        created, skipped = 0, 0

        for emp in employees:
            exists = Payroll.query.filter_by(
                employee_id=emp.id, month=month, year=year
            ).first()

            if exists:
                skipped += 1
                continue

            payroll = Payroll(
                employee_id=emp.id,
                month=month,
                year=year,
                basic_salary=30000,   # Placeholder — pull from HR config in real use
                hra=8000,
                allowances=5000,
                deductions=2000,
                tax=3000,
            )
            payroll.calculate_net_salary()
            db.session.add(payroll)
            created += 1

        db.session.commit()
        logger.info(f"Payroll processed: {created} created, {skipped} skipped for {month}/{year}")
        return {"created": created, "skipped": skipped, "month": month, "year": year}

    except Exception as exc:
        db.session.rollback()
        logger.error(f"Payroll task failed: {exc}")
        raise self.retry(exc=exc)


@celery.task(bind=True, max_retries=3, default_retry_delay=30)
def send_leave_notification(self, leave_id: int, action: str):
    """
    Send email/push notification when a leave is applied, approved, or rejected.
    (Email sending logic should be wired to SES/SMTP in production.)
    """
    try:
        from app.models import Leave
        leave = Leave.query.get(leave_id)
        if not leave:
            return {"error": "Leave not found"}

        employee = leave.employee
        messages = {
            "applied":   f"Leave application submitted for {leave.total_days} day(s) starting {leave.start_date}.",
            "approved":  f"Your leave from {leave.start_date} to {leave.end_date} has been APPROVED.",
            "rejected":  f"Your leave from {leave.start_date} to {leave.end_date} has been REJECTED.",
            "cancelled": f"Your leave application has been CANCELLED.",
        }

        logger.info(f"[Notification] To: {employee.email} | Msg: {messages.get(action, action)}")
        # TODO: integrate SES / SMTP here
        return {"sent_to": employee.email, "action": action}

    except Exception as exc:
        raise self.retry(exc=exc)


@celery.task
def auto_mark_absent():
    """
    Daily cron task: mark employees as absent if they have no attendance record for today
    and are not on approved leave.
    """
    today = date.today()
    employees = Employee.query.filter_by(is_active=True).all()
    marked = 0

    on_leave_ids = {
        l.employee_id for l in Leave.query.filter(
            Leave.start_date <= today,
            Leave.end_date >= today,
            Leave.status == LeaveStatus.APPROVED
        ).all()
    }

    for emp in employees:
        has_attendance = Attendance.query.filter_by(
            employee_id=emp.id, date=today
        ).first()

        if not has_attendance and emp.id not in on_leave_ids:
            record = Attendance(
                employee_id=emp.id,
                date=today,
                status=AttendanceStatus.ABSENT,
            )
            db.session.add(record)
            marked += 1

    db.session.commit()
    logger.info(f"Auto-absent: {marked} employees marked absent for {today}")
    return {"date": str(today), "marked_absent": marked}


@celery.task
def generate_attendance_report(employee_id: int, month: int, year: int):
    """Generate a monthly attendance summary for an employee."""
    records = Attendance.query.filter(
        Attendance.employee_id == employee_id,
        db.extract("month", Attendance.date) == month,
        db.extract("year", Attendance.date) == year,
    ).all()

    summary = {
        "employee_id": employee_id,
        "month": month,
        "year": year,
        "total_days": len(records),
        "present": sum(1 for r in records if r.status == AttendanceStatus.PRESENT),
        "absent": sum(1 for r in records if r.status == AttendanceStatus.ABSENT),
        "half_day": sum(1 for r in records if r.status == AttendanceStatus.HALF_DAY),
        "on_leave": sum(1 for r in records if r.status == AttendanceStatus.ON_LEAVE),
        "total_work_hours": round(sum(r.work_hours or 0 for r in records), 2),
    }
    logger.info(f"Attendance report generated: {summary}")
    return summary
