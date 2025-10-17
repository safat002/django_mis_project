# mis_app/permissions.py

"""
Permission system for MIS Application
Handles user and group permissions with resource-level access control
"""
import json
from functools import wraps
from venv import logger
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.cache import cache
from .services.external_db import ExternalDBService
from .models import User, UserGroup, GroupPermission, UserPermission, ExternalConnection


class PermissionManager:
    """Centralized permission management with caching"""
    
    CACHE_TIMEOUT = 300  # 5 minutes
    
    @staticmethod
    def check_user_permission(user, resource_type, resource_name='*', required_level='view'):
        """Check if user has required permission level for a resource"""
        
        # Superusers and admins have all permissions
        if user.is_superuser or user.user_type == 'Admin':
            return True
        
        # Role-based permissions for system functions
        if resource_type == 'user_management':
            return user.user_type in ['Admin', 'Moderator']
        
        if resource_type == 'database_management':
            return user.user_type in ['Admin', 'Moderator']
        
        if resource_type == 'data_management':
            if required_level == 'upload':
                return user.user_type in ['Admin', 'Moderator', 'Uploader']
            elif required_level == 'schema_modify':
                return user.user_type in ['Admin', 'Moderator']
            else:  # view
                return True
        
        if resource_type == 'data_model':
            if required_level == 'save':
                return user.user_type in ['Admin', 'Moderator']
            else:  # view, arrange
                return True
        
        # Cache key for user permissions
        cache_key = f"user_permissions_{user.id}_{resource_type}_{resource_name}"
        cached_result = cache.get(cache_key)
        if cached_result is not None:
            return PermissionManager._compare_permission_level(cached_result, required_level)
        
        # Check direct user permissions first (these override group permissions)
        user_perm = UserPermission.objects.filter(
            user=user,
            resource_type=resource_type,
            resource_name__in=[resource_name, '*']
        ).order_by('-permission_level').first()
        
        if user_perm and not user_perm.is_expired():
            cache.set(cache_key, user_perm.permission_level, PermissionManager.CACHE_TIMEOUT)
            return PermissionManager._compare_permission_level(user_perm.permission_level, required_level)
        
        # Check group permissions
        user_groups = user.user_groups.filter(is_active=True)
        highest_permission = 'none'
        
        for group in user_groups:
            group_perm = GroupPermission.objects.filter(
                group=group,
                resource_type=resource_type,
                resource_name__in=[resource_name, '*']
            ).order_by('-permission_level').first()
            
            if group_perm:
                if PermissionManager._compare_permission_level(group_perm.permission_level, highest_permission):
                    highest_permission = group_perm.permission_level
        
        # Cache the result
        cache.set(cache_key, highest_permission, PermissionManager.CACHE_TIMEOUT)
        
        return PermissionManager._compare_permission_level(highest_permission, required_level)
    
    @staticmethod
    def _compare_permission_level(user_level, required_level):
        """Compare permission levels"""
        levels = {'none': 0, 'view': 1, 'edit': 2, 'admin': 3}
        return levels.get(user_level, 0) >= levels.get(required_level, 0)
    
    @staticmethod
    def get_user_permissions(user, resource_type=None):
        """
        Get all permissions for a user.
        (FIXED: Corrected 'is not in' syntax error)
        """
        cache_key = f"user_all_permissions_{user.id}_{resource_type or 'all'}"
        cached_permissions = cache.get(cache_key)
        
        # *** THIS IS THE FIX: Changed 'is not in None' to 'is not None' ***
        if cached_permissions is not None:
            return cached_permissions

        permissions = {} # Use a dict to handle overrides correctly

        # Get direct user permissions first
        direct_perms_query = UserPermission.objects.filter(user=user)
        if resource_type:
            direct_perms_query = direct_perms_query.filter(resource_type=resource_type)
        
        for perm in direct_perms_query:
            if not perm.is_expired():
                # Key includes all identifiers to be unique
                key = f"{perm.resource_type}:{perm.resource_id}:{perm.resource_name}"
                permissions[key] = {
                    'resource_type': perm.resource_type,
                    'resource_id': perm.resource_id,
                    'resource_name': perm.resource_name,
                    'permission_level': perm.permission_level
                }

        # Get group permissions, which are overridden by direct permissions
        for group in user.user_groups.filter(is_active=True):
            group_perms_query = GroupPermission.objects.filter(group=group)
            if resource_type:
                group_perms_query = group_perms_query.filter(resource_type=resource_type)
            
            for perm in group_perms_query:
                key = f"{perm.resource_type}:{perm.resource_id}:{perm.resource_name}"
                # Only add if not already set by a more specific direct user permission
                if key not in permissions:
                    permissions[key] = {
                        'resource_type': perm.resource_type,
                        'resource_id': perm.resource_id,
                        'resource_name': perm.resource_name,
                        'permission_level': perm.permission_level
                    }

        # Convert the dictionary of unique permissions to a list
        final_permissions_list = list(permissions.values())
        
        cache.set(cache_key, final_permissions_list, PermissionManager.CACHE_TIMEOUT)
        return final_permissions_list
    
    @staticmethod
    def get_user_accessible_tables(user, connection_id=None):
        """
        Get a list of all table names a user can access, including those granted
        via whole-connection access, specific table permissions, and their own uploads.
        (REVISED AND FIXED VERSION)
        """
        if user.is_superuser or user.user_type == 'Admin':
            # Admins can see all tables. Returning None signifies "all".
            return None

        accessible_tables = set()

        # Step 1: Find all connections the user has access to via their groups.
        connection_permissions = PermissionManager.get_user_permissions(user, 'connection')
        
        for key, level in connection_permissions.items():
            if level != 'none':
                # The key is formatted like "connection:resource_id"
                # We need the resource_id which is the connection's UUID
                try:
                    conn_id_from_perm = key.split(':')[1]
                    
                    # If a specific connection is requested, only process that one
                    if connection_id and str(conn_id_from_perm) != str(connection_id):
                        continue

                    # For each accessible connection, get all its visible tables
                    service = ExternalDBService(conn_id_from_perm)
                    tables_from_connection = service.get_visible_tables()
                    accessible_tables.update(tables_from_connection)
                except (IndexError, TypeError) as e:
                    # Log this issue if it occurs
                    logger.warning(f"Could not parse connection permission key '{key}': {e}")
                    continue

        # Step 2: Add specific tables the user has been granted access to.
        # This allows granting access to a single table without the whole connection.
        table_permissions = PermissionManager.get_user_permissions(user, 'table')
        
        for key, level in table_permissions.items():
            if level != 'none':
                try:
                    # Key is "table:resource_id:resource_name" or "table:resource_name"
                    parts = key.split(':')
                    table_name = parts[-1] # The table name is always the last part
                    perm_connection_id = parts[1] if len(parts) > 2 else None

                    # If filtering by connection, ensure this permission matches
                    if connection_id and str(perm_connection_id) != str(connection_id):
                        continue
                    
                    accessible_tables.add(table_name)
                except IndexError:
                    continue

        # Step 3: Add tables the user personally uploaded (if they have the role).
        if user.can_upload_data():
            from .models import UploadedTable  # Local import to avoid circular dependency
            uploaded_tables_query = UploadedTable.objects.filter(uploaded_by=user)
            if connection_id:
                uploaded_tables_query = uploaded_tables_query.filter(connection_id=connection_id)
            
            user_uploaded_tables = uploaded_tables_query.values_list('table_name', flat=True)
            accessible_tables.update(user_uploaded_tables)

        return sorted(list(accessible_tables))
    
    @staticmethod
    def clear_user_cache(user_id):
        """Clear cached permissions for a user"""
        cache_pattern = f"user_*permissions_{user_id}_*"
        # This would require a more sophisticated cache implementation for pattern deletion
        # For now, we'll use a simple approach
        cache.delete_many([f"user_permissions_{user_id}_{rt}_{rn}" 
                          for rt in ['table', 'report', 'dashboard', 'connection', 'system']
                          for rn in ['*', 'all']])


def permission_required(resource_type, resource_name=None, permission_level='view'):
    """Decorator to check permissions on views"""
    def decorator(view_func):
        @wraps(view_func)
        @login_required
        def _wrapped_view(request, *args, **kwargs):
            # Determine resource name if not provided
            actual_resource_name = resource_name
            if not actual_resource_name:
                if resource_type == 'connection':
                    actual_resource_name = kwargs.get('connection_id', '*')
                elif resource_type == 'table':
                    actual_resource_name = kwargs.get('table_name', '*')
                elif resource_type == 'report':
                    actual_resource_name = kwargs.get('report_id', '*')
                elif resource_type == 'dashboard':
                    actual_resource_name = kwargs.get('dashboard_id', '*')
                else:
                    actual_resource_name = '*'
            
            # Check permission
            if not PermissionManager.check_user_permission(
                request.user, 
                resource_type, 
                actual_resource_name, 
                permission_level
            ):
                if request.content_type == 'application/json' or request.headers.get('Accept') == 'application/json':
                    return JsonResponse({
                        'success': False, 
                        'error': f'Permission denied: {permission_level} access required for {resource_type}'
                    }, status=403)
                raise PermissionDenied(f"You don't have {permission_level} permission for {resource_type}")
            
            return view_func(request, *args, **kwargs)
        return _wrapped_view
    return decorator


def admin_required(view_func):
    """Decorator to require admin privileges"""
    @wraps(view_func)
    @login_required
    def _wrapped_view(request, *args, **kwargs):
        if not request.user.can_access_admin():
            if request.content_type == 'application/json' or request.headers.get('Accept') == 'application/json':
                return JsonResponse({'success': False, 'error': 'Admin access required'}, status=403)
            raise PermissionDenied("Admin access required")
        return view_func(request, *args, **kwargs)
    return _wrapped_view


def user_management_required(view_func):
    """Decorator to require user management privileges"""
    @wraps(view_func)
    @login_required
    def _wrapped_view(request, *args, **kwargs):
        if not request.user.can_manage_users():
            if request.content_type == 'application/json' or request.headers.get('Accept') == 'application/json':
                return JsonResponse({'success': False, 'error': 'User management privileges required'}, status=403)
            raise PermissionDenied("You don't have permission to manage users")
        return view_func(request, *args, **kwargs)
    return _wrapped_view


def database_management_required(view_func):
    """Decorator to require database management privileges"""
    @wraps(view_func)
    @login_required
    def _wrapped_view(request, *args, **kwargs):
        if not request.user.can_manage_database():
            if request.content_type == 'application/json' or request.headers.get('Accept') == 'application/json':
                return JsonResponse({'success': False, 'error': 'Database management privileges required'}, status=403)
            raise PermissionDenied("You don't have permission to manage databases")
        return view_func(request, *args, **kwargs)
    return _wrapped_view


def upload_required(view_func):
    """Decorator to require upload privileges"""
    @wraps(view_func)
    @login_required
    def _wrapped_view(request, *args, **kwargs):
        if not request.user.can_upload_data():
            if request.content_type == 'application/json' or request.headers.get('Accept') == 'application/json':
                return JsonResponse({'success': False, 'error': 'Upload privileges required'}, status=403)
            raise PermissionDenied("You don't have permission to upload data")
        return view_func(request, *args, **kwargs)
    return _wrapped_view


def schema_modify_required(view_func):
    """Decorator to require schema modification privileges"""
    @wraps(view_func)
    @login_required
    def _wrapped_view(request, *args, **kwargs):
        if not request.user.can_modify_schema():
            if request.content_type == 'application/json' or request.headers.get('Accept') == 'application/json':
                return JsonResponse({'success': False, 'error': 'Schema modification privileges required'}, status=403)
            raise PermissionDenied("You don't have permission to modify schema")
        return view_func(request, *args, **kwargs)
    return _wrapped_view


class OwnershipMixin:
    """Mixin to check resource ownership"""
    
    def check_ownership_or_permission(self, request, obj, permission_level='view'):
        """Check if user owns the object or has permission through groups"""
        # Owner always has access
        if hasattr(obj, 'owner') and obj.owner == request.user:
            return True
        
        # Admin has access to everything
        if request.user.user_type == 'Admin':
            return True
        
        # Check if shared with user
        if hasattr(obj, 'shared_with'):
            shared = obj.shared_with.filter(id=request.user.id).first()
            if shared:
                # Check share permission level
                share_model = obj.__class__.__name__ + 'Share'
                if hasattr(obj, share_model.lower() + '_set'):
                    share_obj = getattr(obj, share_model.lower() + '_set').filter(user=request.user).first()
                    if share_obj and PermissionManager._compare_permission_level(share_obj.permission, permission_level):
                        return True
        
        return False
    
def table_permission_required(permission_level='view'):
    """
    Decorator to check group-based permissions for actions on a specific table.
    It reads connection_id and table_name from the request body or URL.
    """
    def decorator(view_func):
        @wraps(view_func)
        def _wrapped_view(request, *args, **kwargs):
            try:
                # Try to get data from JSON body first
                if request.body:
                    data = json.loads(request.body)
                    connection_id = data.get('connection_id')
                    table_name = data.get('table_name')
                else: # Fallback to POST data or URL kwargs
                    connection_id = request.POST.get('connection_id') or kwargs.get('connection_id')
                    table_name = request.POST.get('table_name') or kwargs.get('table_name')

                if not connection_id or not table_name:
                    return JsonResponse({'success': False, 'error': 'Connection ID and table name are required.'}, status=400)

                # Use the PermissionManager to check access
                has_permission = PermissionManager.check_user_permission(
                    user=request.user,
                    resource_type='table',
                    resource_name=table_name,
                    required_level=permission_level
                )
                
                # We also need to check if they have access to the parent connection
                has_conn_permission = PermissionManager.check_user_permission(
                    user=request.user,
                    resource_type='connection',
                    resource_name=connection_id,
                    required_level='view'
                )

                if not (has_permission or has_conn_permission):
                    return JsonResponse({'success': False, 'error': f"Permission denied: You do not have '{permission_level}' access to this table."}, status=403)

                return view_func(request, *args, **kwargs)
            
            except json.JSONDecodeError:
                return JsonResponse({'success': False, 'error': 'Invalid JSON in request body.'}, status=400)
            except Exception as e:
                return JsonResponse({'success': False, 'error': f'An unexpected permission check error occurred: {e}'}, status=500)
        return _wrapped_view
    return decorator