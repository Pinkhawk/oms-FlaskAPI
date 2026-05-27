from functools import wraps
from flask import jsonify
from flask_jwt_extended import verify_jwt_in_request, get_jwt_identity, get_jwt
from app.models import RoleEnum

# Role hierarchy — higher index = more permissions
ROLE_HIERARCHY = {
    RoleEnum.EMPLOYEE:    0,
    RoleEnum.MANAGER:     1,
    RoleEnum.HR:          2,
    RoleEnum.ADMIN:       3,
    RoleEnum.SUPER_ADMIN: 4,
}


def roles_required(*roles):
    """Allow access only if user's role is in the given list."""
    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            verify_jwt_in_request()
            claims = get_jwt()
            user_role = claims.get("role", RoleEnum.EMPLOYEE)
            if user_role not in roles:
                return jsonify({"error": "Insufficient permissions", "required_roles": list(roles)}), 403
            return fn(*args, **kwargs)
        return wrapper
    return decorator


def min_role_required(min_role):
    """Allow access if user's role is at least min_role level."""
    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            verify_jwt_in_request()
            claims = get_jwt()
            user_role = claims.get("role", RoleEnum.EMPLOYEE)
            if ROLE_HIERARCHY.get(user_role, 0) < ROLE_HIERARCHY.get(min_role, 0):
                return jsonify({"error": "Insufficient permissions", "minimum_role": min_role}), 403
            return fn(*args, **kwargs)
        return wrapper
    return decorator


def self_or_roles(*roles):
    """Allow if the user is accessing their own resource OR has a required role."""
    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            verify_jwt_in_request()
            claims = get_jwt()
            user_role = claims.get("role", RoleEnum.EMPLOYEE)
            current_user_id = int(get_jwt_identity())
            target_id = kwargs.get("employee_id") or kwargs.get("id")

            if target_id and int(target_id) == current_user_id:
                return fn(*args, **kwargs)
            if user_role in roles:
                return fn(*args, **kwargs)
            return jsonify({"error": "Insufficient permissions"}), 403
        return wrapper
    return decorator
