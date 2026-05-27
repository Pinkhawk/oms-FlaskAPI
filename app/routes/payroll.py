from flask import Blueprint, request, jsonify
from flask_jwt_extended import jwt_required, get_jwt_identity
from datetime import datetime, date
from app import db
from app.models import Payroll, PayrollStatus, RoleEnum
from app.middleware.rbac import roles_required, min_role_required, self_or_roles
from app.tasks import process_monthly_payroll

payroll_bp = Blueprint("payroll", __name__)


# ── List payroll records ───────────────────────────────────────────────────────
@payroll_bp.get("/")
@jwt_required()
@min_role_required(RoleEnum.HR)
def list_payroll():
    """
    List payroll records with filters. HR/Admin only.
    ---
    tags: [Payroll]
    parameters:
      - {in: query, name: employee_id, type: integer}
      - {in: query, name: month,       type: integer}
      - {in: query, name: year,        type: integer}
      - {in: query, name: status,      type: string}
      - {in: query, name: page,        type: integer, default: 1}
    responses:
      200:
        description: Payroll records
    """
    emp_id = request.args.get("employee_id", type=int)
    month  = request.args.get("month", type=int)
    year   = request.args.get("year",  type=int)
    status = request.args.get("status")
    page   = request.args.get("page", 1, type=int)

    query = Payroll.query
    if emp_id:  query = query.filter_by(employee_id=emp_id)
    if month:   query = query.filter_by(month=month)
    if year:    query = query.filter_by(year=year)
    if status:  query = query.filter_by(status=status)

    paginated = query.order_by(Payroll.year.desc(), Payroll.month.desc()).paginate(page=page, per_page=30, error_out=False)
    return jsonify({
        "payrolls": [p.to_dict() for p in paginated.items],
        "total":    paginated.total,
        "page":     page,
        "pages":    paginated.pages,
    }), 200


# ── My payslips ────────────────────────────────────────────────────────────────
@payroll_bp.get("/my")
@jwt_required()
def my_payslips():
    """
    Get own payroll/payslip records.
    ---
    tags: [Payroll]
    parameters:
      - {in: query, name: year, type: integer}
      - {in: query, name: page, type: integer, default: 1}
    responses:
      200:
        description: Own payroll records
    """
    emp_id = int(get_jwt_identity())
    year   = request.args.get("year", type=int, default=date.today().year)
    page   = request.args.get("page", 1, type=int)

    query = Payroll.query.filter_by(employee_id=emp_id, year=year)
    paginated = query.order_by(Payroll.month.desc()).paginate(page=page, per_page=12, error_out=False)
    return jsonify({
        "payslips": [p.to_dict() for p in paginated.items],
        "total":    paginated.total,
    }), 200


# ── Get single payroll ─────────────────────────────────────────────────────────
@payroll_bp.get("/<int:payroll_id>")
@jwt_required()
def get_payroll(payroll_id):
    """
    Get a single payroll record.
    ---
    tags: [Payroll]
    parameters:
      - {in: path, name: payroll_id, type: integer, required: true}
    responses:
      200:
        description: Payroll record
      403:
        description: Access denied
    """
    payroll   = Payroll.query.get_or_404(payroll_id)
    emp_id    = int(get_jwt_identity())
    from flask_jwt_extended import get_jwt
    role = get_jwt().get("role")

    if payroll.employee_id != emp_id and role not in [RoleEnum.HR, RoleEnum.ADMIN, RoleEnum.SUPER_ADMIN]:
        return jsonify({"error": "Access denied"}), 403

    return jsonify(payroll.to_dict()), 200


# ── Create payroll ─────────────────────────────────────────────────────────────
@payroll_bp.post("/")
@jwt_required()
@roles_required(RoleEnum.HR, RoleEnum.ADMIN, RoleEnum.SUPER_ADMIN)
def create_payroll():
    """
    Create a payroll record for an employee.
    ---
    tags: [Payroll]
    parameters:
      - in: body
        name: body
        required: true
        schema:
          required: [employee_id, month, year, basic_salary]
          properties:
            employee_id:  {type: integer}
            month:        {type: integer, minimum: 1, maximum: 12}
            year:         {type: integer}
            basic_salary: {type: number}
            hra:          {type: number}
            allowances:   {type: number}
            deductions:   {type: number}
            tax:          {type: number}
            notes:        {type: string}
    responses:
      201:
        description: Payroll created
      409:
        description: Payroll already exists for this period
    """
    data = request.get_json() or {}
    required = ["employee_id", "month", "year", "basic_salary"]
    missing  = [f for f in required if data.get(f) is None]
    if missing:
        return jsonify({"error": f"Missing: {', '.join(missing)}"}), 400

    exists = Payroll.query.filter_by(
        employee_id=data["employee_id"],
        month=data["month"],
        year=data["year"],
    ).first()
    if exists:
        return jsonify({"error": "Payroll already exists for this employee/month/year", "payroll_id": exists.id}), 409

    payroll = Payroll(
        employee_id  = data["employee_id"],
        month        = data["month"],
        year         = data["year"],
        basic_salary = data["basic_salary"],
        hra          = data.get("hra", 0),
        allowances   = data.get("allowances", 0),
        deductions   = data.get("deductions", 0),
        tax          = data.get("tax", 0),
        notes        = data.get("notes"),
    )
    payroll.calculate_net_salary()
    db.session.add(payroll)
    db.session.commit()
    return jsonify({"message": "Payroll created", "payroll": payroll.to_dict()}), 201


# ── Update payroll ─────────────────────────────────────────────────────────────
@payroll_bp.put("/<int:payroll_id>")
@jwt_required()
@roles_required(RoleEnum.HR, RoleEnum.ADMIN, RoleEnum.SUPER_ADMIN)
def update_payroll(payroll_id):
    """
    Update a payroll record (only if not yet paid).
    ---
    tags: [Payroll]
    parameters:
      - {in: path, name: payroll_id, type: integer, required: true}
      - in: body
        name: body
        schema:
          properties:
            basic_salary: {type: number}
            hra:          {type: number}
            allowances:   {type: number}
            deductions:   {type: number}
            tax:          {type: number}
            notes:        {type: string}
    responses:
      200:
        description: Payroll updated
      400:
        description: Cannot update a paid payroll
    """
    payroll = Payroll.query.get_or_404(payroll_id)
    if payroll.status == PayrollStatus.PAID:
        return jsonify({"error": "Cannot update a paid payroll record"}), 400

    data = request.get_json() or {}
    for field in ["basic_salary", "hra", "allowances", "deductions", "tax", "notes"]:
        if field in data:
            setattr(payroll, field, data[field])

    payroll.calculate_net_salary()
    db.session.commit()
    return jsonify({"message": "Payroll updated", "payroll": payroll.to_dict()}), 200


# ── Mark as paid ───────────────────────────────────────────────────────────────
@payroll_bp.put("/<int:payroll_id>/mark-paid")
@jwt_required()
@roles_required(RoleEnum.ADMIN, RoleEnum.SUPER_ADMIN)
def mark_paid(payroll_id):
    """
    Mark a payroll record as paid.
    ---
    tags: [Payroll]
    parameters:
      - {in: path, name: payroll_id, type: integer, required: true}
      - in: body
        name: body
        schema:
          properties:
            payment_ref: {type: string}
    responses:
      200:
        description: Marked as paid
      400:
        description: Already paid
    """
    payroll = Payroll.query.get_or_404(payroll_id)
    if payroll.status == PayrollStatus.PAID:
        return jsonify({"error": "Payroll already marked as paid", "paid_at": payroll.paid_at.isoformat()}), 400

    data = request.get_json() or {}
    payroll.status      = PayrollStatus.PAID
    payroll.paid_at     = datetime.utcnow()
    payroll.payment_ref = data.get("payment_ref")
    db.session.commit()
    return jsonify({"message": "Payroll marked as paid", "payroll": payroll.to_dict()}), 200


# ── Bulk process payroll (async) ───────────────────────────────────────────────
@payroll_bp.post("/process-bulk")
@jwt_required()
@roles_required(RoleEnum.ADMIN, RoleEnum.SUPER_ADMIN)
def bulk_process():
    """
    Trigger async Celery task to generate payroll for all employees.
    ---
    tags: [Payroll]
    parameters:
      - in: body
        name: body
        required: true
        schema:
          required: [month, year]
          properties:
            month: {type: integer, minimum: 1, maximum: 12}
            year:  {type: integer}
    responses:
      202:
        description: Payroll processing queued
    """
    data  = request.get_json() or {}
    month = data.get("month", date.today().month)
    year  = data.get("year",  date.today().year)

    if not (1 <= month <= 12):
        return jsonify({"error": "month must be between 1 and 12"}), 400

    task = process_monthly_payroll.delay(month, year)
    return jsonify({"message": "Payroll processing started", "task_id": task.id, "month": month, "year": year}), 202


# ── Delete payroll ─────────────────────────────────────────────────────────────
@payroll_bp.delete("/<int:payroll_id>")
@jwt_required()
@roles_required(RoleEnum.SUPER_ADMIN)
def delete_payroll(payroll_id):
    """
    Delete a payroll record (Super Admin only, non-paid records).
    ---
    tags: [Payroll]
    parameters:
      - {in: path, name: payroll_id, type: integer, required: true}
    responses:
      200:
        description: Payroll deleted
      400:
        description: Cannot delete paid payroll
    """
    payroll = Payroll.query.get_or_404(payroll_id)
    if payroll.status == PayrollStatus.PAID:
        return jsonify({"error": "Cannot delete a paid payroll record"}), 400

    db.session.delete(payroll)
    db.session.commit()
    return jsonify({"message": "Payroll record deleted"}), 200
