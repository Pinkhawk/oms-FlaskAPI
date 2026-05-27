from flask import Blueprint, request, jsonify
from flask_jwt_extended import jwt_required
from app import db
from app.models import Department, Employee, RoleEnum
from app.middleware.rbac import roles_required, min_role_required
from app.services.cache import cache_get, cache_set, cache_delete_pattern

departments_bp = Blueprint("departments", __name__)
CACHE_TTL = 300  # 5 minutes


@departments_bp.get("/")
@jwt_required()
def list_departments():
    """
    List all departments.
    ---
    tags: [Departments]
    responses:
      200:
        description: List of departments
    """
    cached = cache_get("departments:all")
    if cached:
        return jsonify(cached), 200

    depts = Department.query.all()
    result = {"departments": [d.to_dict() for d in depts], "total": len(depts)}
    cache_set("departments:all", result, CACHE_TTL)
    return jsonify(result), 200


@departments_bp.get("/<int:dept_id>")
@jwt_required()
def get_department(dept_id):
    """
    Get a department and its employees.
    ---
    tags: [Departments]
    parameters:
      - {in: path, name: dept_id, type: integer, required: true}
    responses:
      200:
        description: Department details with employees
      404:
        description: Department not found
    """
    dept = Department.query.get_or_404(dept_id)
    data = dept.to_dict()
    data["employees"] = [e.to_dict() for e in dept.employees.filter_by(is_active=True).all()]
    return jsonify(data), 200


@departments_bp.post("/")
@jwt_required()
@roles_required(RoleEnum.ADMIN, RoleEnum.SUPER_ADMIN)
def create_department():
    """
    Create a new department.
    ---
    tags: [Departments]
    parameters:
      - in: body
        name: body
        required: true
        schema:
          required: [name]
          properties:
            name:        {type: string}
            description: {type: string}
            manager_id:  {type: integer}
    responses:
      201:
        description: Department created
      409:
        description: Name already exists
    """
    data = request.get_json() or {}
    if not data.get("name"):
        return jsonify({"error": "Department name is required"}), 400

    if Department.query.filter_by(name=data["name"]).first():
        return jsonify({"error": "Department name already exists"}), 409

    dept = Department(
        name        = data["name"],
        description = data.get("description"),
        manager_id  = data.get("manager_id"),
    )
    db.session.add(dept)
    db.session.commit()
    cache_delete_pattern("departments:*")
    return jsonify({"message": "Department created", "department": dept.to_dict()}), 201


@departments_bp.put("/<int:dept_id>")
@jwt_required()
@roles_required(RoleEnum.ADMIN, RoleEnum.SUPER_ADMIN)
def update_department(dept_id):
    """
    Update a department.
    ---
    tags: [Departments]
    parameters:
      - {in: path, name: dept_id, type: integer, required: true}
      - in: body
        name: body
        schema:
          properties:
            name:        {type: string}
            description: {type: string}
            manager_id:  {type: integer}
    responses:
      200:
        description: Department updated
    """
    dept = Department.query.get_or_404(dept_id)
    data = request.get_json() or {}

    if "name" in data:
        existing = Department.query.filter_by(name=data["name"]).first()
        if existing and existing.id != dept_id:
            return jsonify({"error": "Department name already taken"}), 409
        dept.name = data["name"]
    if "description" in data:
        dept.description = data["description"]
    if "manager_id" in data:
        if data["manager_id"] and not Employee.query.get(data["manager_id"]):
            return jsonify({"error": "Manager employee not found"}), 404
        dept.manager_id = data["manager_id"]

    db.session.commit()
    cache_delete_pattern("departments:*")
    return jsonify({"message": "Department updated", "department": dept.to_dict()}), 200


@departments_bp.delete("/<int:dept_id>")
@jwt_required()
@roles_required(RoleEnum.SUPER_ADMIN)
def delete_department(dept_id):
    """
    Delete a department (only if no employees assigned).
    ---
    tags: [Departments]
    parameters:
      - {in: path, name: dept_id, type: integer, required: true}
    responses:
      200:
        description: Department deleted
      400:
        description: Department has employees — cannot delete
    """
    dept = Department.query.get_or_404(dept_id)
    if dept.employees.filter_by(is_active=True).count() > 0:
        return jsonify({"error": "Cannot delete department with active employees"}), 400

    db.session.delete(dept)
    db.session.commit()
    cache_delete_pattern("departments:*")
    return jsonify({"message": f"Department '{dept.name}' deleted"}), 200
