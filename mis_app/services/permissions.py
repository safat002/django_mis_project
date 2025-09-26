# mis_app/services/permissions.py

from django.contrib.auth import get_user_model
from mis_app.models import UserPermission, GroupPermission, ExternalConnection

User = get_user_model()

def has_permission(user, permission_codename, obj):
    """Check if a user has a specific permission for a given object."""
    # Superusers have all permissions
    if user.is_superuser:
        return True

    # Check for user-specific permissions
    user_perms = UserPermission.objects.filter(user=user, resource_type='connection', resource_id=str(obj.id))
    if user_perms.filter(permission_level=permission_codename).exists():
        return True

    # Check for group permissions
    user_groups = user.user_groups.all()
    group_perms = GroupPermission.objects.filter(group__in=user_groups, resource_type='connection', resource_id=str(obj.id))
    if group_perms.filter(permission_level=permission_codename).exists():
        return True

    return False

def get_accessible_connections(user):
    """Get all connections a user has 'view' access to."""
    if user.is_superuser:
        return ExternalConnection.objects.all()

    accessible_connections = []
    all_connections = ExternalConnection.objects.all()

    for connection in all_connections:
        if has_permission(user, 'view', connection):
            accessible_connections.append(connection)

    return accessible_connections
