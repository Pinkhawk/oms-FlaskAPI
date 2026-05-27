from flask import Blueprint, request, jsonify
from flask_jwt_extended import jwt_required, get_jwt_identity, get_jwt
from datetime import date, datetime
from app import db
from app.models import Leave, LeaveStatus, LeaveType, RoleEnum
from app.middleware.rbac import roles_required, min_role_required
from app.tasks import send_leave_notification

leaves_bp = Blueprint("leaves", __name__)


# ── Apply for leave ────────────────────────────────────────────────────────────
@leaves_bp.post("/apply")
@jwt_required()
def apply_leave():
    """
    Apply for a leave.
    ---
    tags: [Leaves]
    parameters:
      - in: body
        name: body
        required: true
        schema:
          required: [leave_type, start_date, end_date, reason]
          properties:
            leave_type: {type: string, enum: [casual, sick, annual, unpaid, maternity, paternity]}
            start_date: {type: string, format: date}
            end_date:   {type: string, format: date}
            reason:     {type: string}
    responses:
      201:
        description: Leave applied successfully
      400:
        description: Validation error or overlapping leave
    """
    data   = request.get_json() or {}
    emp_id = int(get_jwt_identity())

    required = ["leave_type", "start_date", "end_date", "reason"]
    missing  = [f for f in required if not data.get(f)]
    if missing:
        return jsonify({"error": f"Missing: {', '.join(missing)}"}), 400

    leave_types = [LeaveType.CASUAL, LeaveType.SICK, LeaveType.ANNUAL,
                   LeaveType.UNPAID, LeaveType.MATERNITY, LeaveType.PATERNITY]
    if data["leave_type"] not in leave_types:
        return jsonify({"error": f"Invalid leave_type. Options: {leave_types}"}), 400

    start = date.fromisoformat(data["start_date"])
    end   = date.fromisoformat(data["end_date"])

    if start > end:
        return jsonify({"error": "start_date must be before end_date"}), 400
    if start < date.today():
        return jsonify({"error": "Cannot apply leave for past dates"}), 400

    # Check for overlapping approved/pending leaves
    overlap = Leave.query.filter(
        Leave.employee_id == emp_id,
        Leave.status.in_([LeaveStatus.PENDING, LeaveStatus.APPROVED]),
        Leave.start_date <= end,
        Leave.end_date   >= start,
    ).first()
    if overlap:
        return jsonify({"error": "Overlapping leave already exists", "existing_leave_id": overlap.id}), 400

    leave = Leave(
        employee_id = emp_id,
        leave_type  = data["leave_type"],
        start_date  = start,
        end_date    = end,
        reason      = data["reason"],
    )
    leave.calculate_days()
    db.session.add(leave)
    db.session.commit()

    send_leave_notification.delay(leave.id, "applied")
    return jsonify({"message": "Leave applied successfully", "leave": leave.to_dict()}), 201


# ── My leaves ──────────────────────────────────────────────────────────────────
@leaves_bp.get("/my")
@jwt_required()
def my_leaves():
    """
    Get own leave history.
    ---
    tags: [Leaves]
    parameters:
      - {in: query, name: status, type: string}
      - {in: query, name: year,   type: integer}
      - {in: query, name: page,   type: integer, default: 1}
    responses:
      200:
        description: Leave records
    """
    emp_id = int(get_jwt_identity())
    status = request.args.get("status")
    year   = request.args.get("year", type=int)
    page   = request.args.get("page", 1, type=int)

    query = Leave.query.filter_by(employee_id=emp_id)
    if status: query = query.filter_by(status=status)
    if year:   query = query.filter(db.extract("year", Leave.start_date) == year)

    paginated = query.order_by(Leave.applied_at.desc()).paginate(page=page, per_page=20, error_out=False)
    return jsonify({
        "leaves": [l.to_dict() for l in paginated.items],
        "total":  paginated.total,
        "page":   page,
    }), 200


# ── All leaves (HR/Manager) ────────────────────────────────────────────────────
@leaves_bp.get("/")
@jwt_required()
@min_role_required(RoleEnum.MANAGER)
def all_leaves():
    """
    Get all leave requests. Manager/HR/Admin only.
    ---
    tags: [Leaves]
    parameters:
      - {in: query, name: employee_id, type: integer}
      - {in: query, name: status,      type: string}
      - {in: query, name: leave_type,  type: string}
      - {in: query, name: page,        type: integer, default: 1}
    responses:
      200:
        description: All leave requests
    """
    emp_id     = request.args.get("employee_id", type=int)
    status     = request.args.get("status")
    leave_type = request.args.get("leave_type")
    page       = request.args.get("page", 1, type=int)

    query = Leave.query
    if emp_id:     query = query.filter_by(employee_id=emp_id)
    if status:     query = query.filter_by(status=status)
    if leave_type: query = query.filter_by(leave_type=leave_type)

    paginated = query.order_by(Leave.applied_at.desc()).paginate(page=page, per_page=30, error_out=False)
    return jsonify({
        "leaves": [l.to_dict() for l in paginated.items],
        "total":  paginated.total,
        "page":   page,
    }), 200


# ── Review leave (approve/reject) ──────────────────────────────────────────────
@leaves_bp.put("/<int:leave_id>/review")
@jwt_required()
@min_role_required(RoleEnum.MANAGER)
def review_leave(leave_id):
    """
    Approve or reject a leave request.
    ---
    tags: [Leaves]
    parameters:
      - {in: path, name: leave_id, type: integer, required: true}
      - in: body
        name: body
        required: true
        schema:
          required: [action]
          properties:
            action:  {type: string, enum: [approved, rejected]}
            comment: {type: string}
    responses:
      200:
        description: Leave reviewed
      400:
        description: Leave already reviewed
    """
    leave = Leave.query.get_or_404(leave_id)
    data  = request.get_json() or {}

    if leave.status != LeaveStatus.PENDING:
        return jsonify({"error": f"Leave is already {leave.status}"}), 400

    action = data.get("action")
    if action not in [LeaveStatus.APPROVED, LeaveStatus.REJECTED]:
        return jsonify({"error": "action must be 'approved' or 'rejected'"}), 400

    leave.status         = action
    leave.reviewed_by    = int(get_jwt_identity())
    leave.review_comment = data.get("comment")
    leave.reviewed_at    = datetime.utcnow()
    db.session.commit()

    send_leave_notification.delay(leave.id, action)
    return jsonify({"message": f"Leave {action}", "leave": leave.to_dict()}), 200


# ── Cancel leave ───────────────────────────────────────────────────────────────
@leaves_bp.put("/<int:leave_id>/cancel")
@jwt_required()
def cancel_leave(leave_id):
    """
    Cancel a pending leave (own leave only, unless HR+).
    ---
    tags: [Leaves]
    parameters:
      - {in: path, name: leave_id, type: integer, required: true}
    responses:
      200:
        description: Leave cancelled
      403:
        description: Not authorized to cancel this leave
    """
    leave      = Leave.query.get_or_404(leave_id)
    emp_id     = int(get_jwt_identity())
    claims     = get_jwt()
    user_role  = claims.get("role")

    is_own = leave.employee_id == emp_id
    is_hr  = user_role in [RoleEnum.HR, RoleEnum.ADMIN, RoleEnum.SUPER_ADMIN]

    if not (is_own or is_hr):
        return jsonify({"error": "Cannot cancel another employee's leave"}), 403
    if leave.status not in [LeaveStatus.PENDING, LeaveStatus.APPROVED]:
        return jsonify({"error": f"Cannot cancel a {leave.status} leave"}), 400
    if leave.start_date <= date.today() and not is_hr:
        return jsonify({"error": "Cannot cancel leave that has already started"}), 400

    leave.status = LeaveStatus.CANCELLED
    db.session.commit()

    send_leave_notification.delay(leave.id, "cancelled")
    return jsonify({"message": "Leave cancelled", "leave": leave.to_dict()}), 200
