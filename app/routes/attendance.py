from flask import Blueprint, request, jsonify
from flask_jwt_extended import jwt_required, get_jwt_identity, get_jwt
from datetime import date, datetime
from app import db
from app.models import Attendance, Employee, AttendanceStatus, RoleEnum
from app.middleware.rbac import roles_required, min_role_required
from app.tasks import generate_attendance_report

attendance_bp = Blueprint("attendance", __name__)


# ── Check In ───────────────────────────────────────────────────────────────────
@attendance_bp.post("/check-in")
@jwt_required()
def check_in():
    """
    Employee checks in for today.
    ---
    tags: [Attendance]
    parameters:
      - in: body
        name: body
        schema:
          properties:
            notes: {type: string}
    responses:
      201:
        description: Checked in successfully
      400:
        description: Already checked in today
    """
    emp_id = int(get_jwt_identity())
    today  = date.today()

    existing = Attendance.query.filter_by(employee_id=emp_id, date=today).first()
    if existing:
        if existing.check_in:
            return jsonify({"error": "Already checked in today", "check_in": existing.check_in.isoformat()}), 400
        existing.check_in = datetime.utcnow()
        existing.status   = AttendanceStatus.PRESENT
        db.session.commit()
        return jsonify({"message": "Checked in", "attendance": existing.to_dict()}), 200

    record = Attendance(
        employee_id = emp_id,
        date        = today,
        check_in    = datetime.utcnow(),
        status      = AttendanceStatus.PRESENT,
        notes       = request.get_json(silent=True, force=True) and request.get_json().get("notes"),
    )
    db.session.add(record)
    db.session.commit()
    return jsonify({"message": "Checked in successfully", "attendance": record.to_dict()}), 201


# ── Check Out ──────────────────────────────────────────────────────────────────
@attendance_bp.post("/check-out")
@jwt_required()
def check_out():
    """
    Employee checks out for today.
    ---
    tags: [Attendance]
    responses:
      200:
        description: Checked out successfully
      400:
        description: Not checked in or already checked out
    """
    emp_id = int(get_jwt_identity())
    today  = date.today()

    record = Attendance.query.filter_by(employee_id=emp_id, date=today).first()
    if not record or not record.check_in:
        return jsonify({"error": "You haven't checked in today"}), 400
    if record.check_out:
        return jsonify({"error": "Already checked out", "check_out": record.check_out.isoformat()}), 400

    record.check_out = datetime.utcnow()
    record.calculate_work_hours()

    if record.work_hours < 4:
        record.status = AttendanceStatus.HALF_DAY

    db.session.commit()
    return jsonify({"message": "Checked out successfully", "attendance": record.to_dict()}), 200


# ── My Attendance ──────────────────────────────────────────────────────────────
@attendance_bp.get("/my")
@jwt_required()
def my_attendance():
    """
    Get own attendance records with optional month/year filter.
    ---
    tags: [Attendance]
    parameters:
      - {in: query, name: month, type: integer}
      - {in: query, name: year,  type: integer}
      - {in: query, name: page,  type: integer, default: 1}
    responses:
      200:
        description: Attendance records
    """
    emp_id   = int(get_jwt_identity())
    month    = request.args.get("month", type=int)
    year     = request.args.get("year", type=int, default=date.today().year)
    page     = request.args.get("page", 1, type=int)
    per_page = 31

    query = Attendance.query.filter_by(employee_id=emp_id)
    if month:
        query = query.filter(db.extract("month", Attendance.date) == month)
    if year:
        query = query.filter(db.extract("year", Attendance.date) == year)

    paginated = query.order_by(Attendance.date.desc()).paginate(page=page, per_page=per_page, error_out=False)
    return jsonify({
        "records":  [r.to_dict() for r in paginated.items],
        "total":    paginated.total,
        "page":     page,
        "pages":    paginated.pages,
    }), 200


# ── All Attendance (HR/Admin) ──────────────────────────────────────────────────
@attendance_bp.get("/")
@jwt_required()
@min_role_required(RoleEnum.HR)
def all_attendance():
    """
    Get all employees' attendance. HR/Admin only.
    ---
    tags: [Attendance]
    parameters:
      - {in: query, name: employee_id, type: integer}
      - {in: query, name: date,        type: string, format: date}
      - {in: query, name: month,       type: integer}
      - {in: query, name: year,        type: integer}
      - {in: query, name: status,      type: string}
      - {in: query, name: page,        type: integer, default: 1}
    responses:
      200:
        description: Attendance records
    """
    emp_id  = request.args.get("employee_id", type=int)
    dt      = request.args.get("date")
    month   = request.args.get("month", type=int)
    year    = request.args.get("year", type=int)
    status  = request.args.get("status")
    page    = request.args.get("page", 1, type=int)

    query = Attendance.query
    if emp_id:  query = query.filter_by(employee_id=emp_id)
    if status:  query = query.filter_by(status=status)
    if dt:      query = query.filter_by(date=date.fromisoformat(dt))
    if month:   query = query.filter(db.extract("month", Attendance.date) == month)
    if year:    query = query.filter(db.extract("year",  Attendance.date) == year)

    paginated = query.order_by(Attendance.date.desc()).paginate(page=page, per_page=50, error_out=False)
    return jsonify({
        "records": [r.to_dict() for r in paginated.items],
        "total":   paginated.total,
        "page":    page,
        "pages":   paginated.pages,
    }), 200


# ── Manual Override (HR/Admin) ─────────────────────────────────────────────────
@attendance_bp.put("/<int:record_id>")
@jwt_required()
@min_role_required(RoleEnum.HR)
def update_attendance(record_id):
    """
    Manually update an attendance record.
    ---
    tags: [Attendance]
    parameters:
      - {in: path, name: record_id, type: integer, required: true}
      - in: body
        name: body
        schema:
          properties:
            check_in:  {type: string, format: datetime}
            check_out: {type: string, format: datetime}
            status:    {type: string}
            notes:     {type: string}
    responses:
      200:
        description: Attendance updated
    """
    record = Attendance.query.get_or_404(record_id)
    data   = request.get_json() or {}

    if "check_in"  in data: record.check_in  = datetime.fromisoformat(data["check_in"])
    if "check_out" in data: record.check_out = datetime.fromisoformat(data["check_out"])
    if "status"    in data: record.status    = data["status"]
    if "notes"     in data: record.notes     = data["notes"]

    record.calculate_work_hours()
    db.session.commit()
    return jsonify({"message": "Attendance updated", "record": record.to_dict()}), 200


# ── Async Monthly Report ───────────────────────────────────────────────────────
@attendance_bp.post("/report")
@jwt_required()
def request_report():
    """
    Request an async monthly attendance report (Celery task).
    ---
    tags: [Attendance]
    parameters:
      - in: body
        name: body
        schema:
          required: [month, year]
          properties:
            employee_id: {type: integer}
            month:       {type: integer}
            year:        {type: integer}
    responses:
      202:
        description: Report generation queued
    """
    data    = request.get_json() or {}
    emp_id  = data.get("employee_id", int(get_jwt_identity()))
    month   = data.get("month", date.today().month)
    year    = data.get("year", date.today().year)

    task = generate_attendance_report.delay(emp_id, month, year)
    return jsonify({"message": "Report queued", "task_id": task.id}), 202
