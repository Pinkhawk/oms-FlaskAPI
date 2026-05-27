from flask import Blueprint, request, jsonify
from flask_jwt_extended import jwt_required, get_jwt_identity
from app import db, limiter
from app.models import Employee, RoleEnum
from app.middleware.rbac import roles_required, min_role_required, self_or_roles
from app.services.cache import cache_get, cache_set, cache_delete_pattern

employees_bp = Blueprint("employees", __name__)
CACHE_TTL = 120  # 2 minutes


# ── List all employees ─────────────────────────────────────────────────────────
@employees_bp.get("/")
@jwt_required()
@min_role_required(RoleEnum.HR)
def list_employees():
    """
    List all employees with optional filters.
    ---
    tags: [Employees]
    parameters:
      - {in: query, name: department_id, type: integer}
      - {in: query, name: role,          type: string}
      - {in: query, name: is_active,     type: boolean}
      - {in: query, name: page,          type: integer, default: 1}
      - {in: query, name: per_page,      type: integer, default: 20}
    responses:
      200:
        description: Paginated list of employees
    """
    page        = request.args.get("page", 1, type=int)
    per_page    = min(request.args.get("per_page", 20, type=int), 100)
    dept_id     = request.args.get("department_id", type=int)
    role        = request.args.get("role")
    is_active   = request.args.get("is_active", "true").lower() == "true"

    cache_key = f"employees:list:{page}:{per_page}:{dept_id}:{role}:{is_active}"
    cached = cache_get(cache_key)
    if cached:
        return jsonify(cached), 200

    query = Employee.query.filter_by(is_active=is_active)
    if dept_id:
        query = query.filter_by(department_id=dept_id)
    if role:
        query = query.filter_by(role=role)

    paginated = query.paginate(page=page, per_page=per_page, error_out=False)
    result = {
        "employees": [e.to_dict() for e in paginated.items],
        "total":    paginated.total,
        "pages":    paginated.pages,
        "page":     page,
        "per_page": per_page,
    }
    cache_set(cache_key, result, CACHE_TTL)
    return jsonify(result), 200


# ── Get single employee ────────────────────────────────────────────────────────
@employees_bp.get("/<int:employee_id>")
@jwt_required()
@self_or_roles(RoleEnum.HR, RoleEnum.ADMIN, RoleEnum.SUPER_ADMIN)
def get_employee(employee_id):
    """
    Get a single employee by ID.
    ---
    tags: [Employees]
    parameters:
      - {in: path, name: employee_id, type: integer, required: true}
    responses:
      200:
        description: Employee details
      404:
        description: Not found
    """
    cache_key = f"employees:{employee_id}"
    cached = cache_get(cache_key)
    if cached:
        return jsonify(cached), 200

    emp = Employee.query.get_or_404(employee_id)
    current_id = int(get_jwt_identity())
    include_sensitive = (emp.id == current_id)
    result = emp.to_dict(include_sensitive=include_sensitive)
    cache_set(cache_key, result, CACHE_TTL)
    return jsonify(result), 200


# ── Create employee ────────────────────────────────────────────────────────────
@employees_bp.post("/")
@jwt_required()
@roles_required(RoleEnum.HR, RoleEnum.ADMIN, RoleEnum.SUPER_ADMIN)
def create_employee():
    """
    Create a new employee.
    ---
    tags: [Employees]
    parameters:
      - in: body
        name: body
        required: true
        schema:
          required: [first_name, last_name, email, employee_code]
          properties:
            first_name:     {type: string}
            last_name:      {type: string}
            email:          {type: string}
            employee_code:  {type: string}
            password:       {type: string}
            phone:          {type: string}
            role:           {type: string}
            department_id:  {type: integer}
            designation:    {type: string}
            date_of_joining:{type: string, format: date}
    responses:
      201:
        description: Employee created
      409:
        description: Email or code already exists
    """
    data = request.get_json() or {}
    required = ["first_name", "last_name", "email", "employee_code"]
    missing = [f for f in required if not data.get(f)]
    if missing:
        return jsonify({"error": f"Missing: {', '.join(missing)}"}), 400

    if Employee.query.filter_by(email=data["email"]).first():
        return jsonify({"error": "Email already exists"}), 409
    if Employee.query.filter_by(employee_code=data["employee_code"]).first():
        return jsonify({"error": "Employee code already exists"}), 409

    from datetime import date
    emp = Employee(
        first_name     = data["first_name"],
        last_name      = data["last_name"],
        email          = data["email"],
        employee_code  = data["employee_code"],
        phone          = data.get("phone"),
        role           = data.get("role", RoleEnum.EMPLOYEE),
        department_id  = data.get("department_id"),
        designation    = data.get("designation"),
        date_of_joining= date.fromisoformat(data["date_of_joining"]) if data.get("date_of_joining") else date.today(),
        date_of_birth  = date.fromisoformat(data["date_of_birth"]) if data.get("date_of_birth") else None,
        address        = data.get("address"),
    )
    if data.get("password"):
        emp.set_password(data["password"])

    db.session.add(emp)
    db.session.commit()
    cache_delete_pattern("employees:list:*")
    return jsonify({"message": "Employee created", "employee": emp.to_dict()}), 201


# ── Update employee ────────────────────────────────────────────────────────────
@employees_bp.put("/<int:employee_id>")
@jwt_required()
@self_or_roles(RoleEnum.HR, RoleEnum.ADMIN, RoleEnum.SUPER_ADMIN)
def update_employee(employee_id):
    """
    Update employee details.
    ---
    tags: [Employees]
    parameters:
      - {in: path, name: employee_id, type: integer, required: true}
      - in: body
        name: body
        schema:
          properties:
            first_name:    {type: string}
            last_name:     {type: string}
            phone:         {type: string}
            designation:   {type: string}
            department_id: {type: integer}
            address:       {type: string}
    responses:
      200:
        description: Employee updated
    """
    emp = Employee.query.get_or_404(employee_id)
    data = request.get_json() or {}

    updatable = ["first_name", "last_name", "phone", "designation", "address", "date_of_birth"]
    for field in updatable:
        if field in data:
            setattr(emp, field, data[field])

    # Only HR+ can change role/department
    from flask_jwt_extended import get_jwt
    claims = get_jwt()
    if claims.get("role") in [RoleEnum.HR, RoleEnum.ADMIN, RoleEnum.SUPER_ADMIN]:
        if "department_id" in data:
            emp.department_id = data["department_id"]
        if "role" in data and data["role"] in RoleEnum.ALL:
            emp.role = data["role"]
        if "is_active" in data:
            emp.is_active = bool(data["is_active"])

    if data.get("password"):
        emp.set_password(data["password"])

    db.session.commit()
    cache_delete_pattern(f"employees:{employee_id}")
    cache_delete_pattern("employees:list:*")
    return jsonify({"message": "Employee updated", "employee": emp.to_dict()}), 200


# ── Delete (deactivate) employee ───────────────────────────────────────────────
@employees_bp.delete("/<int:employee_id>")
@jwt_required()
@roles_required(RoleEnum.ADMIN, RoleEnum.SUPER_ADMIN)
def delete_employee(employee_id):
    """
    Deactivate an employee (soft delete).
    ---
    tags: [Employees]
    parameters:
      - {in: path, name: employee_id, type: integer, required: true}
    responses:
      200:
        description: Employee deactivated
    """
    emp = Employee.query.get_or_404(employee_id)
    emp.is_active = False
    db.session.commit()
    cache_delete_pattern(f"employees:{employee_id}")
    cache_delete_pattern("employees:list:*")
    return jsonify({"message": f"Employee {emp.full_name} deactivated"}), 200
