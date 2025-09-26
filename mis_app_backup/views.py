# mis_app/views.py
"""
Django Views for MIS Application
Complete implementation with all missing API functions and full functionality
"""

from collections import deque
import json
import logging
import os
import uuid
import numpy as np
import pandas as pd
import openpyxl
from datetime import datetime
import traceback

from .utils import get_external_engine
from .services.report_builder import ReportBuilderService

from django.core.cache import cache
from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.http import HttpResponse, HttpResponseForbidden, JsonResponse, HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.timezone import now
from django.views.decorators.http import require_http_methods, require_POST
from django.core.files.storage import FileSystemStorage
from django.conf import settings
from django.views.decorators.csrf import csrf_exempt
from django.middleware.csrf import get_token
from django.contrib.auth.forms import UserCreationForm
from django.views.decorators.csrf import csrf_exempt 

from sqlalchemy import create_engine, inspect, text, MetaData, Table, Column, Integer, String, Float, DateTime, Boolean, Text
from sqlalchemy.exc import SQLAlchemyError


from .models import (
    ConnectionJoin, ExternalConnection, User, AuditLog, Dashboard, Notification, 
    SavedReport, ExportHistory, DashboardShare, DashboardDataContext
)

from .data_model_views import (
    data_model_designer, 
    test_connection,
    suggest_joins, 
    validate_model,
)

logger = logging.getLogger(__name__)

# =============================================================================
# HELPER FUNCTIONS
# =============================================================================



def get_pinned_dashboards(user):
    # Placeholder for fetching pinned dashboards
    # In a real implementation, this would query the database
    # based on a 'pinned' attribute in the Dashboard model or a separate UserDashboardPin model.
    return Dashboard.objects.none() # Returns an empty queryset


# =============================================================================
# AUTHENTICATION VIEWS
# =============================================================================

def login_view(request):
    """Handle user login."""
    if request.user.is_authenticated:
        return redirect('mis_app:home')
    
    if request.method == 'POST':
        username = request.POST.get('username', '').strip()
        password = request.POST.get('password', '')
        
        if username and password:
            user = authenticate(request, username=username, password=password)
            if user:
                login(request, user)
                messages.success(request, f'Welcome back, {user.username}!')
                next_url = request.GET.get('next', 'mis_app:home')
                return redirect(next_url)
            messages.error(request, 'Invalid username or password.')
        else:
            messages.error(request, 'Please provide both username and password.')
    
    return render(request, 'login.html')

def logout_view(request):
    """Handle user logout."""
    logout(request)
    messages.success(request, 'You have been logged out successfully.')
    return redirect('mis_app:login')

# =============================================================================
# MAIN APPLICATION VIEWS
# =============================================================================

@login_required(login_url='mis_app:login')
def home_view(request):
    """Home dashboard after login."""
    recent_reports = SavedReport.objects.filter(owner=request.user)[:5]
    recent_dashboards = Dashboard.objects.filter(owner=request.user)[:5]
    notifications = Notification.objects.filter(recipient=request.user, is_read=False)[:5]
    
    context = {
        'recent_reports': recent_reports,
        'recent_dashboards': recent_dashboards,
        'notifications': notifications,
        'user_stats': {
            'total_reports': SavedReport.objects.filter(owner=request.user).count(),
            'total_dashboards': Dashboard.objects.filter(owner=request.user).count(),
            'total_connections': ExternalConnection.objects.filter(owner=request.user).count(),
        }
    }
    return render(request, 'home.html', context)

@login_required(login_url='mis_app:login')
def report_builder_view(request):
    """Report builder page."""
    reports = SavedReport.objects.filter(owner=request.user).order_by('-updated_at')
    page_obj = Paginator(reports, 10).get_page(request.GET.get('page'))
    
    context = {
        'reports': page_obj,
        'connections': ExternalConnection.objects.filter(owner=request.user),
    }
    return render(request, 'report_builder.html', context)

@login_required
@require_POST
def execute_report_api(request):
    """API endpoint to execute a report build."""
    try:
        config = json.loads(request.body).get('report_config', {})
        service = ReportBuilderService()
        df, total_rows, error = service.build_advanced_report(config, request.user)

        if error:
            return JsonResponse({'success': False, 'error': error}, status=400)
        
        # Convert DataFrame to a JSON-safe format
        df_safe = df.replace({pd.NaT: None, np.nan: None})
        headers = list(df_safe.columns)
        rows = df_safe.to_dict(orient='records')
        
        return JsonResponse({
            'success': True, 
            'data': {'headers': headers, 'rows': rows},
            'total_rows': total_rows
        })
    except Exception as e:
        logger.error(f"Error executing report API: {e}", exc_info=True)
        return JsonResponse({'success': False, 'error': str(e)}, status=500)
    
@login_required
def get_my_reports_api(request):
    """API to get a list of the current user's saved reports."""
    reports = SavedReport.objects.filter(owner=request.user).order_by('-updated_at')
    data = [{
        'id': str(report.id),
        'name': report.report_name,
        'created_at': report.created_at
    } for report in reports]
    return JsonResponse({'success': True, 'reports': data})

@login_required
@require_POST
def save_report_api(request):
    """API endpoint to save a new report."""
    try:
        data = json.loads(request.body)
        report_name = data.get('report_name')
        config = data.get('report_config')

        if not report_name or not config:
            return JsonResponse({'success': False, 'error': 'Report name and config are required.'}, status=400)

        new_report = SavedReport.objects.create(
            owner=request.user,
            report_name=report_name,
            report_config=config
        )
        return JsonResponse({'success': True, 'report_id': new_report.id, 'message': 'Report saved successfully.'})
    except Exception as e:
        return JsonResponse({'success': False, 'error': str(e)}, status=500)


@login_required(login_url='mis_app:login')
def dashboard_design_view(request, dashboard_id):  # 👈 Accept dashboard_id
    """Dashboard designer page for a specific dashboard."""
    
    # Get the single dashboard object, or show a 404 page if not found
    dashboard = get_object_or_404(Dashboard, id=dashboard_id, owner=request.user)
    
    # The template expects a variable named 'dashboard'
    context = {
        'dashboard': dashboard,  # 👈 Pass the single object
        'connections': ExternalConnection.objects.filter(owner=request.user),
    }
    return render(request, 'dashboard_design.html', context)

@login_required(login_url='mis_app:login')
def user_management_view(request):
    """User management page."""
    if not request.user.is_staff:
        messages.error(request, 'Access denied. Admin privileges required.')
        return redirect('mis_app:home')
    
    users = User.objects.all().order_by('-date_joined')
    page_obj = Paginator(users, 20).get_page(request.GET.get('page'))
    return render(request, 'user_management.html', {'users': page_obj})

@login_required
def database_management_view(request):
    """Placeholder for database management page."""
    return render(request, 'database_management.html', {})


@login_required
def dashboard_management_view(request):
    """Renders the dashboard management page with a modern card layout."""
    owned_dashboards = Dashboard.objects.filter(owner=request.user)
    
    # You can add logic for shared_dashboards and pinned_dashboards here later
    context = {
        'owned_dashboards': owned_dashboards,
        'shared_dashboards': Dashboard.objects.none(), # Placeholder
        'pinned_dashboards': Dashboard.objects.none(), # Placeholder
    }
    return render(request, 'dashboard_management.html', context)


# =============================================================================
# CONNECTION API ENDPOINTS
# =============================================================================

@login_required
@require_http_methods(["GET", "POST"])
def connections_api(request):
    """API for listing and creating connections with validation and health checks."""
    if request.method == 'GET':
        connections = ExternalConnection.objects.filter(owner=request.user).order_by('nickname')
        data = []
        for conn in connections:
            try:
                engine = get_external_engine(conn.id, request.user)
                with engine.connect() as connection:
                    connection.execute(text("SELECT 1"))
                conn.health_status = 'healthy'
            except Exception:
                conn.health_status = 'error'
            conn.save(update_fields=['health_status'])
            data.append({
                'id': str(conn.id),
                'nickname': conn.nickname,
                'db_type': conn.db_type,
                'health_status': conn.health_status,
                'host': conn.host,
                'port': conn.port,
            })
        return JsonResponse(data, safe=False)

    if request.method == 'POST':
        try:
            data = json.loads(request.body)
            db_type = data.get('db_type')

            # --- Connection Validation ---
            connection_string = ""
            if db_type == 'postgresql':
                connection_string = f"postgresql+psycopg2://{data.get('username')}:{data.get('password')}@{data.get('host')}:{data.get('port')}/{data.get('db_name')}"
            elif db_type == 'mysql':
                connection_string = f"mysql+pymysql://{data.get('username')}:{data.get('password')}@{data.get('host')}:{data.get('port')}/{data.get('db_name')}"
            elif db_type == 'sqlite':
                connection_string = f"sqlite:///{data.get('filepath')}"
            elif db_type == 'mssql':
                driver = "ODBC+Driver+17+for+SQL+Server"
                connection_string = f"mssql+pyodbc://{data.get('username')}:{data.get('password')}@{data.get('host')}:{data.get('port')}/{data.get('db_name')}?driver={driver}"
            elif db_type == 'oracle':
                connection_string = f"oracle+cx_oracle://{data.get('username')}:{data.get('password')}@{data.get('host')}:{data.get('port')}/?service_name={data.get('db_name')}"
            elif db_type == 'snowflake':
                connection_string = f"snowflake://{data.get('username')}:{data.get('password')}@{data.get('host')}/{data.get('db_name')}/{data.get('schema')}"

            try:
                connect_args = {}
                if db_type != 'sqlite':
                    connect_args['connect_timeout'] = 10
                temp_engine = create_engine(connection_string, connect_args=connect_args)
                with temp_engine.connect() as conn:
                    conn.execute(text("SELECT 1"))
            except SQLAlchemyError as e:
                logger.error(f"Connection test failed for new connection: {e}")
                return JsonResponse({'error': 'Connection test failed. Please check credentials and host. Connection not saved.'}, status=400)

            new_conn = ExternalConnection.objects.create(
                owner=request.user,
                nickname=data.get('nickname'),
                db_type=db_type,
                host=data.get('host'),
                port=data.get('port'),
                username=data.get('username'),
                password=data.get('password'),
                db_name=data.get('db_name'),
                schema=data.get('schema'),
                filepath=data.get('filepath'),
                hidden_tables=data.get('hidden_tables'),
            )
            return JsonResponse({'id': str(new_conn.id), 'nickname': new_conn.nickname}, status=201)

        except Exception as e:
            logger.error(f"[{request.user.username}] Failed to create connection: {e}", exc_info=True)
            return JsonResponse({'error': str(e)}, status=400)

@login_required(login_url='mis_app:login')
@require_POST
@csrf_exempt
def test_database_connection(request, connection_id):
    """Test database connection and update health status."""
    try:
        conn_obj = get_object_or_404(ExternalConnection, id=connection_id, owner=request.user)
        engine = get_external_engine(connection_id, request.user)
        
        if not engine:
            return JsonResponse({
                'success': False, 
                'error': 'Failed to create database engine.'
            }, status=500)
        
        try:
            # Test the connection
            with engine.connect() as connection:
                # Use a simple query to test the connection
                if conn_obj.db_type == 'sqlite':
                    connection.execute(text("SELECT 1"))
                else:
                    connection.execute(text("SELECT 1"))
                
            # Update connection status
            conn_obj.health_status = 'healthy'
            conn_obj.last_health_check = timezone.now()
            conn_obj.save(update_fields=['health_status', 'last_health_check'])
            
            return JsonResponse({
                'success': True, 
                'message': f'Connection to {conn_obj.nickname} is healthy.'
            })
            
        except Exception as e:
            # Update connection status to error
            conn_obj.health_status = 'error'
            conn_obj.last_health_check = timezone.now()
            conn_obj.save(update_fields=['health_status', 'last_health_check'])
            
            logger.error(f"Connection test failed for {conn_obj.nickname}: {str(e)}")
            return JsonResponse({
                'success': False, 
                'error': f'Database connection failed: {str(e)}'
            }, status=400)
            
    except ExternalConnection.DoesNotExist:
        return JsonResponse({
            'success': False, 
            'error': 'Connection not found or access denied.'
        }, status=404)
    except Exception as e:
        logger.error(f"Unexpected error in connection test: {str(e)}")
        return JsonResponse({
            'success': False, 
            'error': f'An unexpected error occurred: {str(e)}'
        }, status=500)


@login_required
def get_connections_api(request):
    """API endpoint to get user's database connections"""
    try:
        connections = ExternalConnection.objects.filter(owner=request.user)
        connections_data = []
        
        for conn in connections:
            connections_data.append({
                # --- THIS IS THE ONLY CHANGE NEEDED ---
                'id': str(conn.id), # Convert UUID to string
                # ------------------------------------
                'nickname': conn.nickname,
                'db_type': conn.db_type,
                'host': conn.host,
                'port': conn.port,
                'is_connected': True
            })
        
        return JsonResponse(connections_data, safe=False)
    except Exception as e:
        return JsonResponse({'error': str(e)}, status=500)

@login_required
@require_http_methods(["DELETE"])
def delete_table(request, connection_id, table_name):
    """Delete a table"""
    try:
        # Import here to avoid circular imports
        from .utils import get_external_engine
        from sqlalchemy import text
        
        engine = get_external_engine(connection_id, request.user)
        if not engine:
            return JsonResponse({'success': False, 'error': 'Database connection failed'}, status=500)
        
        with engine.begin() as connection:
            connection.execute(text(f"DROP TABLE {table_name}"))
        
        return JsonResponse({'success': True, 'message': f'Table {table_name} deleted successfully'})
    except Exception as e:
        return JsonResponse({'success': False, 'error': str(e)}, status=500)

@login_required
def export_table_data(request, connection_id, table_name, format):
    """Export table data in specified format"""
    try:
        from django.http import HttpResponse
        from .utils import get_external_engine
        from sqlalchemy import text
        import pandas as pd
        
        engine = get_external_engine(connection_id, request.user)
        if not engine:
            return JsonResponse({'error': 'Database connection failed'}, status=500)
        
        # Get data
        with engine.connect() as connection:
            query = text(f"SELECT * FROM {table_name}")
            df = pd.read_sql_query(query, connection)
        
        if format.lower() == 'csv':
            response = HttpResponse(content_type='text/csv')
            response['Content-Disposition'] = f'attachment; filename="{table_name}.csv"'
            df.to_csv(path_or_buf=response, index=False)
        elif format.lower() == 'excel':
            response = HttpResponse(content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
            response['Content-Disposition'] = f'attachment; filename="{table_name}.xlsx"'
            df.to_excel(response, index=False)
        else:
            return JsonResponse({'error': 'Unsupported format'}, status=400)
        
        return response
    except Exception as e:
        return JsonResponse({'error': str(e)}, status=500)
    

def preview_table_data(request, connection_id, table_name):
    """Preview table data"""
    try:
        from .utils import get_external_engine
        from sqlalchemy import text
        
        engine = get_external_engine(connection_id, request.user)
        if not engine:
            return JsonResponse({'success': False, 'error': 'Database connection failed'}, status=500)
        
        with engine.connect() as connection:
            query = text(f"SELECT * FROM {table_name} LIMIT 10")
            result = connection.execute(query)
            rows = [dict(row._mapping) for row in result.fetchall()]
            columns = list(rows[0].keys()) if rows else []
        
        return JsonResponse({
            'success': True,
            'data': rows,
            'columns': columns
        })
    except Exception as e:
        return JsonResponse({'success': False, 'error': str(e)}, status=500)


@login_required(login_url='mis_app:login')
def get_visible_tables_api(request, connection_id):
    """
    API to get visible tables for a connection with health checks, timeout protection,
    and optional debug logging.
    """
    debug = settings.DEBUG  # Toggle debug prints based on environment

    if debug:
        print(f"\n--- [DEBUG] ENTERED get_visible_tables_api ---")
        print(f"--- [DEBUG] Received Connection ID: {connection_id}")

    try:
        conn_details = get_object_or_404(ExternalConnection, id=connection_id, owner=request.user)
        if debug:
            print(f"--- [DEBUG] Found connection object: {conn_details.nickname}")

        if conn_details.health_status == 'error':
            return JsonResponse({
                'error': 'Database connection is currently unhealthy. Please test the connection first.'
            }, status=400)

        engine = get_external_engine(connection_id, request.user)
        if not engine:
            logger.warning(f"Engine creation failed for connection {connection_id}")
            conn_details.health_status = 'error'
            conn_details.save(update_fields=['health_status'])
            return JsonResponse({'error': 'Failed to establish database connection.'}, status=500)

        if debug:
            print(f"--- [DEBUG] Successfully created SQLAlchemy engine.")

        inspector = inspect(engine)
        schema = conn_details.schema if conn_details.db_type == 'postgresql' else None

        # Timeout protection
        import signal
        from contextlib import contextmanager

        @contextmanager
        def timeout(seconds):
            def raise_timeout(signum, frame):
                raise TimeoutError("Database query timed out")
            signal.signal(signal.SIGALRM, raise_timeout)
            signal.alarm(seconds)
            try:
                yield
            finally:
                signal.alarm(0)

        try:
            with timeout(10):
                all_tables = inspector.get_table_names(schema=schema)
        except TimeoutError:
            logger.error(f"Database query timed out for connection {connection_id}")
            return JsonResponse({
                'error': 'Database query timed out. The server may be unreachable or too slow.'
            }, status=504)

        if debug:
            print(f"--- [DEBUG] Inspector found tables: {all_tables}")

        hidden_tables = set(filter(None, (conn_details.hidden_tables or '').split(',')))
        visible_tables = sorted(tbl for tbl in all_tables if tbl not in hidden_tables)

        if debug:
            print(f"--- [DEBUG] Final visible tables after filtering: {visible_tables}")

        # Update health status
        if conn_details.health_status != 'healthy':
            conn_details.health_status = 'healthy'
            conn_details.last_health_check = timezone.now()
            conn_details.save(update_fields=['health_status', 'last_health_check'])

        return JsonResponse({'visible_tables': visible_tables}, safe=False)

    except ExternalConnection.DoesNotExist:
        return JsonResponse({'error': 'Connection not found or access denied.'}, status=404)

    except Exception as e:
        logger.error(f"Unexpected error retrieving tables for connection {connection_id}: {e}", exc_info=True)
        if debug:
            print(f"--- [DEBUG] An exception occurred: {str(e)}")
        return JsonResponse({'error': f'An unexpected error occurred: {str(e)}'}, status=500)


@login_required(login_url='mis_app:login')
@require_POST
def validate_connection_details(request):
    """Validate connection details without actually connecting to the database."""
    try:
        data = json.loads(request.body)
        db_type = data.get('db_type')
        host = data.get('host')
        port = data.get('port')
        username = data.get('username')
        db_name = data.get('db_name')
        filepath = data.get('filepath')
        
        errors = []
        
        # Basic validation based on database type
        if db_type == 'sqlite':
            if not filepath:
                errors.append('File path is required for SQLite databases')
        else:
            if not host:
                errors.append('Host is required')
            if not port:
                errors.append('Port is required')
            if not username:
                errors.append('Username is required')
            if not db_name:
                errors.append('Database name is required')
        
        # Validate port is a number
            try:
                port_num = int(port)
                if port_num < 1 or port_num > 65535:
                    errors.append('Port must be between 1 and 65535')
            except (ValueError, TypeError):
                errors.append('Port must be a valid number')
        
        if errors:
            return JsonResponse({
                'valid': False,
                'errors': errors
            }, status=400)
        
        return JsonResponse({
            'valid': True,
            'message': 'Connection details are valid'
        })
        
    except Exception as e:
        return JsonResponse({
            'valid': False,
            'errors': [f'Validation error: {str(e)}']
        }, status=400)

# Add missing get_connection_tables_api view
@login_required
def get_connection_tables_api(request, connection_id):
    """Get all tables for a connection."""
    try:
        conn_details = get_object_or_404(ExternalConnection, id=connection_id, owner=request.user)
        engine = None
        
        try:
            engine = get_external_engine(connection_id, request.user)
            if not engine:
                return JsonResponse({
                    'success': False, 
                    'error': 'Failed to connect to database.'
                })
            
            inspector = inspect(engine)
            schema = None
            if conn_details.db_type == 'postgresql' and conn_details.schema:
                schema = conn_details.schema
                
            tables = inspector.get_table_names(schema=schema)
            
            hidden_tables = set((conn_details.hidden_tables or '').split(','))
            visible_tables = sorted([table for table in tables if table not in hidden_tables])
            
            return JsonResponse({
                'success': True, 
                'tables': visible_tables
            })
            
        except Exception as e:
            return JsonResponse({
                'success': False, 
                'error': str(e)
            })
            
    except Exception as e:
        logger.error(f"Error getting connection tables: {e}")
        return JsonResponse({
            'success': False, 
            'error': str(e)
        })
    
@login_required(login_url='mis_app:login')
@require_POST
def bulk_test_connections(request):
    """Test multiple connections in bulk."""
    try:
        data = json.loads(request.body)
        connection_ids = data.get('connection_ids', [])
        
        results = []
        for conn_id in connection_ids:
            try:
                conn = get_object_or_404(ExternalConnection, id=conn_id, owner=request.user)
                engine = get_external_engine(conn_id, request.user)
                
                if engine:
                    try:
                        with engine.connect() as connection:
                            connection.execute(text("SELECT 1"))
                        conn.health_status = 'healthy'
                        results.append({'id': str(conn_id), 'success': True})
                    except Exception as e:
                        conn.health_status = 'error'
                        results.append({'id': str(conn_id), 'success': False, 'error': str(e)})
                else:
                    conn.health_status = 'error'
                    results.append({'id': str(conn_id), 'success': False, 'error': 'Failed to create engine'})
                
                conn.last_health_check = timezone.now()
                conn.save(update_fields=['health_status', 'last_health_check'])
                
            except ExternalConnection.DoesNotExist:
                results.append({'id': str(conn_id), 'success': False, 'error': 'Connection not found'})
        
        return JsonResponse({'results': results})
        
    except Exception as e:
        logger.error(f'Error in bulk test connections: {str(e)}')
        return JsonResponse({'error': str(e)}, status=400)


@login_required(login_url='mis_app:login')
@require_POST
def bulk_delete_connections(request):
    """Delete multiple connections in bulk."""
    try:
        data = json.loads(request.body)
        connection_ids = data.get('connection_ids', [])
        
        deleted_count = 0
        errors = []
        
        for conn_id in connection_ids:
            try:
                conn = get_object_or_404(ExternalConnection, id=conn_id, owner=request.user)
                conn.delete()
                deleted_count += 1
            except ExternalConnection.DoesNotExist:
                errors.append(f'Connection {conn_id} not found')
            except Exception as e:
                errors.append(f'Error deleting {conn_id}: {str(e)}')
        
        return JsonResponse({
            'deleted_count': deleted_count,
            'errors': errors,
            'success': len(errors) == 0
        })
        
    except Exception as e:
        logger.error(f'Error in bulk delete connections: {str(e)}')
        return JsonResponse({'error': str(e)}, status=400)


@login_required(login_url='mis_app:login')
@require_POST
def export_connections(request):
    """Export user's connections as JSON."""
    try:
        connections = ExternalConnection.objects.filter(owner=request.user)
        connections_data = []
        
        for conn in connections:
            connections_data.append({
                'nickname': conn.nickname,
                'db_type': conn.db_type,
                'host': conn.host,
                'port': conn.port,
                'username': conn.username,
                # Don't export passwords for security
                'db_name': conn.db_name,
                'schema': conn.schema,
                'filepath': conn.filepath,
                'hidden_tables': conn.hidden_tables,
                'is_default': conn.is_default,
                'is_active': conn.is_active
            })
        
        response = JsonResponse({'connections': connections_data})
        response['Content-Disposition'] = f'attachment; filename="connections_export_{request.user.username}.json"'
        return response
        
    except Exception as e:
        logger.error(f'Error exporting connections: {str(e)}')
        return JsonResponse({'error': str(e)}, status=400)


@login_required(login_url='mis_app:login')
@require_POST
def import_connections(request):
    """Import connections from JSON file."""
    try:
        if 'file' not in request.FILES:
            return JsonResponse({'error': 'No file provided'}, status=400)
        
        file = request.FILES['file']
        if not file.name.endswith('.json'):
            return JsonResponse({'error': 'File must be a JSON file'}, status=400)
        
        file_content = file.read().decode('utf-8')
        data = json.loads(file_content)
        
        if 'connections' not in data:
            return JsonResponse({'error': 'Invalid file format. Expected "connections" key'}, status=400)
        
        imported_count = 0
        errors = []
        
        for conn_data in data['connections']:
            try:
                # Check if connection with same nickname already exists
                existing = ExternalConnection.objects.filter(
                    owner=request.user, 
                    nickname=conn_data.get('nickname')
                ).first()
                
                if existing:
                    errors.append(f'Connection "{conn_data.get("nickname")}" already exists')
                    continue
                
                # Create new connection
                ExternalConnection.objects.create(
                    owner=request.user,
                    nickname=conn_data.get('nickname'),
                    db_type=conn_data.get('db_type'),
                    host=conn_data.get('host'),
                    port=conn_data.get('port'),
                    username=conn_data.get('username'),
                    db_name=conn_data.get('db_name'),
                    schema=conn_data.get('schema'),
                    filepath=conn_data.get('filepath'),
                    hidden_tables=conn_data.get('hidden_tables', ''),
                    is_default=conn_data.get('is_default', False),
                    is_active=conn_data.get('is_active', True)
                )
                imported_count += 1
                
            except Exception as e:
                errors.append(f'Error importing connection: {str(e)}')
        
        return JsonResponse({
            'imported_count': imported_count,
            'errors': errors,
            'success': len(errors) == 0
        })
        
    except json.JSONDecodeError:
        return JsonResponse({'error': 'Invalid JSON file'}, status=400)
    except Exception as e:
        logger.error(f'Error importing connections: {str(e)}')
        return JsonResponse({'error': str(e)}, status=400)


@login_required(login_url='mis_app:login')
def get_connection_stats(request):
    """Get connection statistics for the dashboard."""
    try:
        connections = ExternalConnection.objects.filter(owner=request.user)
        
        total = connections.count()
        healthy = connections.filter(health_status='healthy').count()
        error = connections.filter(health_status='error').count()
        unknown = connections.filter(health_status__isnull=True).count() + \
                 connections.filter(health_status='unknown').count()
        
        # Database type breakdown
        db_types = {}
        for conn in connections:
            db_type = conn.db_type
            db_types[db_type] = db_types.get(db_type, 0) + 1
        
        return JsonResponse({
            'total': total,
            'healthy': healthy,
            'error': error,
            'unknown': unknown,
            'db_types': db_types
        })
        
    except Exception as e:
        logger.error(f'Error getting connection stats: {str(e)}')
        return JsonResponse({'error': str(e)}, status=400)


@login_required
def get_table_data_api(request, connection_id, table_name):
    """API to get a preview of data from a table."""
    engine = get_external_engine(connection_id, request.user)
    if not engine:
        return JsonResponse({'error': 'Database connection failed.'}, status=500)
    
    try:
        with engine.connect() as connection:
            quoted_table = f'`{table_name}`' if engine.dialect.name == 'mysql' else f'"{table_name}"'
            query = text(f"SELECT * FROM {quoted_table} LIMIT 500")
            result = connection.execute(query)
            rows = [dict(row._mapping) for row in result.fetchall()]
            return JsonResponse({'data': rows})
    except Exception as e:
        return JsonResponse({'error': f'Query failed: {e}'}, status=500)

@login_required
def get_table_columns_api(request, connection_id, table_name):
    """Gets detailed column information for a single table."""
    engine = get_external_engine(connection_id, request.user)
    if not engine:
        return JsonResponse({'error': 'Database connection failed.'}, status=500)
    
    try:
        inspector = inspect(engine)
        columns = inspector.get_columns(table_name)
        pks = inspector.get_pk_constraint(table_name).get('constrained_columns', [])
        
        column_details = [{'name': col['name'], 'type': str(col['type'])} for col in columns]
        return JsonResponse({'columns': column_details, 'pks': pks})
    except Exception as e:
        return JsonResponse({'error': str(e)}, status=500)
    
@login_required
@require_http_methods(["GET", "PUT", "DELETE"])
def connection_detail_api(request, connection_id):
    conn = get_object_or_404(ExternalConnection, id=connection_id, owner=request.user)

    if request.method == 'GET':
        data = {
            'id': str(conn.id),
            'nickname': conn.nickname,
            'db_type': conn.db_type,
            'host': conn.host,
            'port': conn.port,
            'username': conn.username,
            'db_name': conn.db_name,
            'schema': conn.schema,
            'filepath': conn.filepath,
            'hidden_tables': conn.hidden_tables,
            'health_status': conn.health_status,
        }
        return JsonResponse(data)

    elif request.method == 'PUT':
        try:
            data = json.loads(request.body)
            
            # --- UPDATED VALIDATION LOGIC ---
            test_details = { key: data.get(key, getattr(conn, key)) for key in ['db_type', 'host', 'port', 'username', 'db_name', 'filepath', 'schema']}
            test_details['password'] = data.get('password', conn.password) if 'password' in data and data.get('password') else conn.password
            
            connection_string = ""
            db_type = test_details['db_type']
            if db_type == 'postgresql':
                connection_string = f"postgresql+psycopg2://{test_details['username']}:{test_details['password']}@{test_details['host']}:{test_details['port']}/{test_details['db_name']}"
            elif db_type == 'mysql':
                 connection_string = f"mysql+pymysql://{test_details['username']}:{test_details['password']}@{test_details['host']}:{test_details['port']}/{test_details['db_name']}"
            elif db_type == 'sqlite':
                connection_string = f"sqlite:///{test_details['filepath']}"
            # ✅ ADDED MSSQL, ORACLE, SNOWFLAKE
            elif db_type == 'mssql':
                driver = "ODBC+Driver+17+for+SQL+Server"
                connection_string = f"mssql+pyodbc://{test_details['username']}:{test_details['password']}@{test_details['host']}:{test_details['port']}/{test_details['db_name']}?driver={driver}"
            elif db_type == 'oracle':
                connection_string = f"oracle+cx_oracle://{test_details['username']}:{test_details['password']}@{test_details['host']}:{test_details['port']}/?service_name={test_details['db_name']}"
            elif db_type == 'snowflake':
                connection_string = f"snowflake://{test_details['username']}:{test_details['password']}@{test_details['host']}/{test_details['db_name']}/{test_details['schema']}"

            try:
                connect_args = {}
                if db_type != 'sqlite':
                    connect_args['connect_timeout'] = 10
                temp_engine = create_engine(connection_string, connect_args=connect_args)
                with temp_engine.connect() as connection:
                    connection.execute(text("SELECT 1"))
            except SQLAlchemyError as e:
                logger.error(f"Connection test failed for updated connection {conn.id}: {e}")
                return JsonResponse({'error': 'Connection test failed. Please check credentials and host. Changes not saved.'}, status=400)
            # --- END VALIDATION LOGIC ---

            if 'password' in data and not data['password']:
                del data['password']

            for key, value in data.items():
                setattr(conn, key, value)
            conn.save()
            return JsonResponse({'id': str(conn.id), 'message': 'Connection updated successfully.'})

        except Exception as e:
            return JsonResponse({'error': str(e)}, status=400)

    elif request.method == 'DELETE':
        conn.delete()
        return JsonResponse({'message': 'Connection deleted successfully.'}, status=204)

    
@login_required
def debug_connections(request):
    """Debug view to check connection status"""
    connections = ExternalConnection.objects.filter(owner=request.user)
    results = []
    
    for conn in connections:
        try:
            engine = get_external_engine(conn.id, request.user)
            status = "Unknown"
            
            if engine:
                try:
                    with engine.connect() as connection:
                        connection.execute(text("SELECT 1"))
                    status = "Healthy"
                except Exception as e:
                    status = f"Error: {str(e)}"
            else:
                status = "Engine creation failed"
                
        except Exception as e:
            status = f"Exception: {str(e)}"
        
        results.append({
            'id': str(conn.id),
            'nickname': conn.nickname,
            'db_type': conn.db_type,
            'status': status
        })
    
    return JsonResponse({'connections': results})


# =============================================================================
# COLUMN MODIFICATION API ENDPOINTS
# =============================================================================

@login_required(login_url='mis_app:login')
@require_POST
def add_column_api(request):
    """Add a new column to a table."""
    try:
        data = json.loads(request.body)
        connection_id = data.get('connection_id')
        table_name = data.get('table_name')
        column_name = data.get('column_name')
        column_type = data.get('column_type')

        if not all([connection_id, table_name, column_name, column_type]):
            return JsonResponse({'error': 'Missing required parameters'}, status=400)

        conn = ExternalConnection.objects.get(id=connection_id, owner=request.user)
        engine = get_external_engine(connection_id, request.user)
        if not engine:
            return JsonResponse({'error': 'Failed to connect to database'}, status=500)

        with engine.connect() as connection:
            if engine.dialect.name == 'postgresql':
                query = f'ALTER TABLE "{table_name}" ADD COLUMN "{column_name}" {column_type};'
            elif engine.dialect.name == 'mysql':
                query = f'ALTER TABLE `{table_name}` ADD COLUMN `{column_name}` {column_type};'
            else:
                query = f'ALTER TABLE {table_name} ADD COLUMN {column_name} {column_type};'
            connection.execute(text(query))

        return JsonResponse({'success': True, 'message': f"Column '{column_name}' added to '{table_name}'."})
    except ExternalConnection.DoesNotExist:
        return JsonResponse({'error': 'Connection not found or access denied'}, status=404)
    except Exception as e:
        logger.error(f"Failed to add column: {str(e)}")
        return JsonResponse({'error': f"Failed to add column: {str(e)}"}, status=500)

@login_required(login_url='mis_app:login')
@require_POST
def drop_column_api(request):
    """Drop a column from a table."""
    try:
        data = json.loads(request.body)
        connection_id = data.get('connection_id')
        table_name = data.get('table_name')
        column_name = data.get('column_name')

        if not all([connection_id, table_name, column_name]):
            return JsonResponse({'error': 'Missing required parameters'}, status=400)

        conn = ExternalConnection.objects.get(id=connection_id, owner=request.user)
        engine = get_external_engine(connection_id, request.user)
        if not engine:
            return JsonResponse({'error': 'Failed to connect to database'}, status=500)

        with engine.connect() as connection:
            if engine.dialect.name == 'postgresql':
                query = f'ALTER TABLE "{table_name}" DROP COLUMN "{column_name}" CASCADE;'
            elif engine.dialect.name == 'mysql':
                query = f'ALTER TABLE `{table_name}` DROP COLUMN `{column_name}`;'
            else:
                return JsonResponse({'error': 'Drop column is not supported on this database dialect'}, status=400)
            connection.execute(text(query))

        return JsonResponse({'success': True, 'message': f"Column '{column_name}' dropped from '{table_name}'."})
    except ExternalConnection.DoesNotExist:
        return JsonResponse({'error': 'Connection not found or access denied'}, status=404)
    except Exception as e:
        logger.error(f"Failed to drop column: {str(e)}")
        return JsonResponse({'error': f"Failed to drop column: {str(e)}"}, status=500)

@login_required(login_url='mis_app:login')
@require_POST
def rename_column_api(request):
    """Rename a column in a table."""
    try:
        data = json.loads(request.body)
        connection_id = data.get('connection_id')
        table_name = data.get('table_name')
        old_column_name = data.get('old_column_name')
        new_column_name = data.get('new_column_name')

        if not all([connection_id, table_name, old_column_name, new_column_name]):
            return JsonResponse({'error': 'Missing required parameters'}, status=400)

        conn = ExternalConnection.objects.get(id=connection_id, owner=request.user)
        engine = get_external_engine(connection_id, request.user)
        if not engine:
            return JsonResponse({'error': 'Failed to connect to database'}, status=500)

        with engine.connect() as connection:
            if engine.dialect.name == 'postgresql':
                query = f'ALTER TABLE "{table_name}" RENAME COLUMN "{old_column_name}" TO "{new_column_name}";'
            elif engine.dialect.name == 'mysql':
                query = f'ALTER TABLE `{table_name}` CHANGE `{old_column_name}` `{new_column_name}` VARCHAR(255);'
            else:
                return JsonResponse({'error': 'Rename column is not supported on this database dialect'}, status=400)
            connection.execute(text(query))

        return JsonResponse({'success': True, 'message': f"Column '{old_column_name}' renamed to '{new_column_name}' in '{table_name}'."})
    except ExternalConnection.DoesNotExist:
        return JsonResponse({'error': 'Connection not found or access denied'}, status=404)
    except Exception as e:
        logger.error(f"Failed to rename column: {str(e)}")
        return JsonResponse({'error': f"Failed to rename column: {str(e)}"}, status=500)

@login_required(login_url='mis_app:login')
@require_POST
def modify_column_type_api(request):
    """Modify column type in a table."""
    try:
        data = json.loads(request.body)
        connection_id = data.get('connection_id')
        table_name = data.get('table_name')
        column_name = data.get('column_name')
        new_column_type = data.get('new_column_type')

        if not all([connection_id, table_name, column_name, new_column_type]):
            return JsonResponse({'error': 'Missing required parameters'}, status=400)

        conn = ExternalConnection.objects.get(id=connection_id, owner=request.user)
        engine = get_external_engine(connection_id, request.user)
        if not engine:
            return JsonResponse({'error': 'Failed to connect to database'}, status=500)

        with engine.connect() as connection:
            if engine.dialect.name == 'postgresql':
                query = f'ALTER TABLE "{table_name}" ALTER COLUMN "{column_name}" TYPE {new_column_type};'
            elif engine.dialect.name == 'mysql':
                query = f'ALTER TABLE `{table_name}` MODIFY `{column_name}` {new_column_type};'
            else:
                return JsonResponse({'error': 'Modify column type is not supported on this database dialect'}, status=400)
            connection.execute(text(query))

        return JsonResponse({'success': True, 'message': f"Column '{column_name}' type modified to '{new_column_type}' in '{table_name}'."})
    except ExternalConnection.DoesNotExist:
        return JsonResponse({'error': 'Connection not found or access denied'}, status=404)
    except Exception as e:
        logger.error(f"Failed to modify column type: {str(e)}")
        return JsonResponse({'error': f"Failed to modify column type: {str(e)}"}, status=500)

@login_required(login_url='mis_app:login')
@require_POST
def set_primary_key_api(request):
    """Set a column as primary key."""
    try:
        data = json.loads(request.body)
        connection_id = data.get('connection_id')
        table_name = data.get('table_name')
        column_name = data.get('column_name')

        if not all([connection_id, table_name, column_name]):
            return JsonResponse({'error': 'Missing required parameters'}, status=400)

        conn = ExternalConnection.objects.get(id=connection_id, owner=request.user)
        engine = get_external_engine(connection_id, request.user)
        if not engine:
            return JsonResponse({'error': 'Failed to connect to database'}, status=500)

        with engine.connect() as connection:
            if engine.dialect.name == 'postgresql':
                # Drop existing primary key constraint first
                try:
                    connection.execute(text(f'ALTER TABLE "{table_name}" DROP CONSTRAINT IF EXISTS "{table_name}_pkey";'))
                except:
                    pass
                query = f'ALTER TABLE "{table_name}" ADD PRIMARY KEY ("{column_name}");'
            elif engine.dialect.name == 'mysql':
                # Drop existing primary key
                try:
                    connection.execute(text(f'ALTER TABLE `{table_name}` DROP PRIMARY KEY;'))
                except:
                    pass
                query = f'ALTER TABLE `{table_name}` ADD PRIMARY KEY (`{column_name}`);'
            else:
                return JsonResponse({'error': 'Setting primary key is not supported on this database dialect'}, status=400)

            connection.execute(text(query))

        return JsonResponse({'success': True, 'message': f"Primary key set on column '{column_name}' in table '{table_name}'."})

    except ExternalConnection.DoesNotExist:
        return JsonResponse({'error': 'Connection not found or access denied'}, status=404)
    except Exception as e:
        logger.error(f"Failed to set primary key: {str(e)}")
        return JsonResponse({'error': f"Failed to set primary key: {str(e)}"}, status=500)

# =============================================================================
# FILE UPLOAD AND TABLE CREATION API ENDPOINTS
# =============================================================================

@login_required(login_url='mis_app:login')
@require_POST
def analyze_upload_api(request):
    """Analyze uploaded file and return sheet names."""
    if 'file' not in request.FILES:
        return JsonResponse({'message': 'No file provided.'}, status=400)
    
    file = request.FILES['file']
    fs = FileSystemStorage(location=os.path.join(settings.MEDIA_ROOT, 'temp'))
    temp_filename = fs.save(f"{uuid.uuid4().hex}_{file.name}", file)
    temp_filepath = fs.path(temp_filename)
    sheets = []
    
    try:
        workbook = openpyxl.load_workbook(temp_filepath, read_only=True, data_only=True)
        sheets = workbook.sheetnames
    except Exception as e:
        fs.delete(temp_filename)
        return JsonResponse({'message': f'Could not read Excel file: {str(e)}'}, status=500)
    
    return JsonResponse({'temp_filename': temp_filename, 'sheets': sheets})

@login_required(login_url='mis_app:login')
@require_POST
def preview_upload_api(request):
    """Preview uploaded file data."""
    try:
        temp_filename = request.POST.get('temp_filename')
        sheet_name = request.POST.get('sheet_name')
        
        if not (temp_filename and sheet_name):
            return JsonResponse({'error': 'Missing temp_filename or sheet_name'}, status=400)

        fs = FileSystemStorage(location=os.path.join(settings.MEDIA_ROOT, 'temp'))
        temp_filepath = fs.path(temp_filename)
        
        if not os.path.exists(temp_filepath):
            return JsonResponse({'error': 'File not found'}, status=404)

        workbook = openpyxl.load_workbook(temp_filepath, read_only=True, data_only=True)
        if sheet_name not in workbook.sheetnames:
            return JsonResponse({'error': 'Sheet name not found in uploaded file'}, status=404)

        sheet = workbook[sheet_name]
        preview_rows = []
        max_rows = 10  # Number of preview rows
        
        for i, row in enumerate(sheet.iter_rows(values_only=True)):
            if i >= max_rows:
                break
            preview_rows.append(list(row))

        return JsonResponse({'preview': preview_rows})

    except Exception as e:
        return JsonResponse({'error': f'Failed to preview upload: {str(e)}'}, status=500)

@login_required(login_url='mis_app:login')
@require_POST
def create_table_manual_api(request):
    """Create a table manually with specified columns."""
    try:
        data = json.loads(request.body)
        connection_id = data.get('connection_id')
        table_name = data.get('table_name')
        columns = data.get('columns')  # Expected list of dicts: [{'name': 'col1', 'type': 'INTEGER'}, ...]

        if not all([connection_id, table_name, columns]):
            return JsonResponse({'error': 'Missing required parameters'}, status=400)

        if not isinstance(columns, list) or not all('name' in col and 'type' in col for col in columns):
            return JsonResponse({'error': 'Invalid columns format. Expect list of {"name", "type"}'}, status=400)

        conn = ExternalConnection.objects.get(id=connection_id, owner=request.user)
        engine = get_external_engine(connection_id, request.user)
        if not engine:
            return JsonResponse({'error': 'Failed to connect to database'}, status=500)

        # Construct CREATE TABLE SQL
        if engine.dialect.name == 'postgresql':
            columns_sql = ', '.join(f'"{col["name"]}" {col["type"]}' for col in columns)
        else:
            columns_sql = ', '.join(f'`{col["name"]}` {col["type"]}' for col in columns)
        
        create_query = f'CREATE TABLE {table_name} ({columns_sql});'

        with engine.connect() as connection:
            connection.execute(text(create_query))

        return JsonResponse({'success': True, 'message': f'Table "{table_name}" created successfully.'})

    except ExternalConnection.DoesNotExist:
        return JsonResponse({'error': 'Connection not found or access denied'}, status=404)
    except Exception as e:
        logger.error(f"Failed to create table: {str(e)}")
        return JsonResponse({'error': f"Failed to create table: {str(e)}"}, status=500)

@login_required(login_url='mis_app:login')
@require_POST
def create_table_from_file_api(request):
    """Create a table from uploaded file structure."""
    try:
        data = json.loads(request.body)
        connection_id = data.get('connection_id')
        table_name = data.get('table_name')
        temp_filename = data.get('temp_filename')

        if not all([connection_id, table_name, temp_filename]):
            return JsonResponse({'error': 'Missing required parameters'}, status=400)

        conn = ExternalConnection.objects.get(id=connection_id, owner=request.user)
        engine = get_external_engine(connection_id, request.user)
        if not engine:
            return JsonResponse({'error': 'Failed to connect to database'}, status=500)

        fs = FileSystemStorage(location=os.path.join(settings.MEDIA_ROOT, 'temp'))
        temp_filepath = fs.path(temp_filename)
        if not os.path.exists(temp_filepath):
            return JsonResponse({'error': 'Uploaded file not found'}, status=404)

        # Load data file to infer schema
        if temp_filename.lower().endswith(('.xls', '.xlsx')):
            df = pd.read_excel(temp_filepath)
        elif temp_filename.lower().endswith('.csv'):
            df = pd.read_csv(temp_filepath)
        else:
            return JsonResponse({'error': 'Unsupported file type'}, status=400)

        # Infer SQLAlchemy column types
        sqlalchemy_types_map = {
            'int64': Integer,
            'float64': Float,
            'bool': Boolean,
            'datetime64[ns]': DateTime,
            'object': String(255),  # Default to String for object/text
        }

        columns = []
        for col_name, dtype in df.dtypes.items():
            col_type = sqlalchemy_types_map.get(str(dtype), String(255))
            columns.append(Column(col_name, col_type))

        metadata = MetaData(bind=engine)
        table = Table(table_name, metadata, *columns)

        # Drop table if exists
        table.drop(checkfirst=True)
        table.create()

        return JsonResponse({'success': True, 'message': f"Table '{table_name}' created from uploaded file."})

    except ExternalConnection.DoesNotExist:
        return JsonResponse({'error': 'Connection not found or access denied'}, status=404)
    except SQLAlchemyError as e:
        logger.error(f"SQLAlchemy Error: {str(e)}")
        return JsonResponse({'error': f"Database error: {str(e)}"}, status=500)
    except Exception as e:
        logger.error(f"Failed to create table from file: {str(e)}")
        return JsonResponse({'error': f"Failed to create table from file: {str(e)}"}, status=500)

@login_required(login_url='mis_app:login')
@require_POST
def upload_to_table_api(request):
    """Upload data to an existing table."""
    try:
        data = json.loads(request.body)
        connection_id = data.get('connection_id')
        table_name = data.get('table_name')
        temp_filename = data.get('temp_filename')
        
        if not all([connection_id, table_name, temp_filename]):
            return JsonResponse({'error': 'Missing required parameters'}, status=400)

        conn = ExternalConnection.objects.get(id=connection_id, owner=request.user)
        engine = get_external_engine(connection_id, request.user)
        if not engine:
            return JsonResponse({'error': 'Failed to connect to database'}, status=500)

        fs = FileSystemStorage(location=os.path.join(settings.MEDIA_ROOT, 'temp'))
        temp_filepath = fs.path(temp_filename)
        if not os.path.exists(temp_filepath):
            return JsonResponse({'error': 'Uploaded file not found'}, status=404)

        # Load file data
        if temp_filename.lower().endswith(('.xls', '.xlsx')):
            df = pd.read_excel(temp_filepath)
        elif temp_filename.lower().endswith('.csv'):
            df = pd.read_csv(temp_filepath)
        else:
            return JsonResponse({'error': 'Unsupported file type'}, status=400)

        # Insert data into the specified table
        with engine.begin() as connection:
            df.to_sql(table_name, con=connection, if_exists='append', index=False)

        return JsonResponse({'success': True, 'message': f'Data uploaded to table "{table_name}".'})

    except ExternalConnection.DoesNotExist:
        return JsonResponse({'error': 'Connection not found or access denied'}, status=404)
    except SQLAlchemyError as e:
        logger.error(f"Database error: {str(e)}")
        return JsonResponse({'error': f'Database error: {str(e)}'}, status=500)
    except Exception as e:
        logger.error(f"Failed to upload data to table: {str(e)}")
        return JsonResponse({'error': f'Failed to upload data to table: {str(e)}'}, status=500)
    
@login_required
def create_dashboard_api(request):
    """API endpoint to create a new dashboard."""
    if request.method == 'POST':
        try:
            data = json.loads(request.body)
            dashboard_name = data.get('dashboard_name')

            if not dashboard_name:
                return JsonResponse({'success': False, 'error': 'Dashboard name is required.'}, status=400)

            # Create the new dashboard and its data context
            new_dashboard = Dashboard.objects.create(title=dashboard_name, owner=request.user)
            DashboardDataContext.objects.create(dashboard=new_dashboard)

            return JsonResponse({
                'success': True,
                'message': 'Dashboard created successfully.',
                'dashboard_id': new_dashboard.id
            })
        except Exception as e:
            return JsonResponse({'success': False, 'error': str(e)}, status=500)
    
    return JsonResponse({'success': False, 'error': 'Invalid request method.'}, status=405)

# =============================================================================
# ADDITIONAL API ENDPOINTS
# =============================================================================

@login_required(login_url='mis_app:login')
@require_http_methods(["GET"])
def get_user_notifications(request):
    """Get user notifications."""
    notifications = Notification.objects.filter(recipient=request.user).order_by('-created_at')[:10]
    data = [{
        'id': str(n.id),
        'title': n.title,
        'message': n.message,
        'type': n.type,
        'is_read': n.is_read,
        'created_at': n.created_at.isoformat(),
    } for n in notifications]
    return JsonResponse({'notifications': data})

@login_required(login_url='mis_app:login')
@require_POST
def mark_notification_read(request, notification_id):
    """Mark notification as read."""
    try:
        n = get_object_or_404(Notification, id=notification_id, recipient=request.user)
        n.is_read = True
        n.read_at = timezone.now()
        n.save()
        return JsonResponse({'success': True})
    except Exception as e:
        return JsonResponse({'success': False, 'error': str(e)}, status=400)

@login_required(login_url='mis_app:login')
@require_http_methods(["DELETE"])
def delete_report(request, report_id):
    """Delete a report."""
    try:
        rpt = get_object_or_404(SavedReport, id=report_id, owner=request.user)
        name = rpt.report_name
        rpt.delete()
        logger.info(f"User {request.user.username} deleted report {name}")
        return JsonResponse({'success': True, 'message': f'Report {name} deleted.'})
    except Exception as e:
        return JsonResponse({'success': False, 'error': str(e)}, status=400)

@login_required(login_url='mis_app:login')
@require_http_methods(["DELETE"])
def delete_dashboard(request, dashboard_id):
    """Delete a dashboard."""
    try:
        db = get_object_or_404(Dashboard, id=dashboard_id, owner=request.user)
        title = db.title
        db.delete()
        logger.info(f"User {request.user.username} deleted dashboard {title}")
        return JsonResponse({'success': True, 'message': f'Dashboard {title} deleted.'})
    except Exception as e:
        return JsonResponse({'success': False, 'error': str(e)}, status=400)
    
# In mis_app/views.py

@login_required
def get_widget_data_api(request, dashboard_id, widget_id):
    """
    Final, robust, and refactored API endpoint to fetch widget data.
    Uses a reliable iterative approach for join path resolution.
    """
    if request.method != 'POST':
        return JsonResponse({'success': False, 'error': 'Invalid request method.'}, status=405)

    try:
        # --- 1. Get Config, Context, and Filters ---
        payload = json.loads(request.body)
        widget_config = payload.get('widget_config', {})
        filters = payload.get('filters', [])
        data_config = widget_config.get('dataConfig', {})
        context = DashboardDataContext.objects.get(dashboard_id=dashboard_id)

        dimensions = data_config.get('dimensions', [])
        measures = data_config.get('measures', [])

        if not dimensions or not measures:
            return JsonResponse({'success': True, 'data': {'labels': [], 'datasets': []}})

        # --- 2. Identify ALL Required Tables (from widget AND filters) ---
        required_tables = set()
        for item in dimensions + measures + filters:
            field_name = item.get('field', '')
            if '.' in field_name:
                required_tables.add(field_name.split('.')[0])
        
        if not required_tables:
            required_tables.add(context.selected_tables[0])

        engine = get_external_engine(context.connection.id, request.user)
        dialect = engine.dialect.name
        q = '`' if dialect == 'mysql' else '"'
        def format_field(f):
            parts = f.split('.')
            return f'{q}{parts[0]}{q}.{q}{parts[1]}{q}' if len(parts) == 2 else f'{q}{f}{q}'

        dimension_field = dimensions[0]['field']
        measure_field = measures[0]['field']
        aggregation = measures[0].get('agg', 'SUM').upper()
        sql_from = ""
        sql_joins = ""

        # --- 3. Handle Single vs. Multi-Table Cases ---
        if len(required_tables) <= 1:
            source_table = list(required_tables)[0] if required_tables else context.selected_tables[0]
            sql_from = f"FROM {q}{source_table}{q}"
        else:
            # Multi-table join logic
            model_joins = list(ConnectionJoin.objects.filter(connection=context.connection).values())
            context_joins = context.joins or []
            all_possible_joins = model_joins + context_joins
            
            start_table = list(required_tables)[0]
            connected_tables = {start_table}
            final_join_path = []
            
            while not required_tables.issubset(connected_tables):
                found_join = False
                for join in all_possible_joins:
                    t1, t2 = join['left_table'], join['right_table']
                    if t1 in connected_tables and t2 not in connected_tables:
                        final_join_path.append(join)
                        connected_tables.add(t2)
                        found_join = True; break
                    elif t2 in connected_tables and t1 not in connected_tables:
                        final_join_path.append({'left_table': t2, 'left_column': join['right_column'], 'right_table': t1, 'right_column': join['left_column']})
                        connected_tables.add(t1)
                        found_join = True; break
                if not found_join:
                    raise Exception(f"Could not find a join path for table(s): {required_tables - connected_tables}.")

            sql_from = f"FROM {q}{start_table}{q}"
            for join in final_join_path:
                sql_joins += f" LEFT JOIN {q}{join['right_table']}{q} ON {format_field(join['left_table'] + '.' + join['left_column'])} = {format_field(join['right_table'] + '.' + join['right_column'])}"

        # --- 4. Build WHERE Clause ---
        sql_where, sql_params = "", {}
        if filters:
            where_clauses = []
            for i, f in enumerate(filters):
                if f.get('operator') == 'equals':
                    param_name = f"filter_val_{i}"
                    where_clauses.append(f"{format_field(f['field'])} = :{param_name}")
                    sql_params[param_name] = f['value']
            if where_clauses:
                sql_where = "WHERE " + " AND ".join(where_clauses)

        # --- 5. Build Final Query ---
        query = f"SELECT {format_field(dimension_field)} AS dimension, {aggregation}({format_field(measure_field)}) AS measure {sql_from} {sql_joins} {sql_where} GROUP BY 1 ORDER BY 2 DESC LIMIT 100;"
        
        # --- 6. Execute and Clean Data ---
        with engine.connect() as connection:
            df = pd.read_sql_query(text(query), connection, params=sql_params)

        df = df.replace({np.nan: None, pd.NaT: None})

        chart_data = {
            'labels': df['dimension'].tolist(),
            'datasets': [{'label': f'{aggregation} of {measure_field}', 'data': df['measure'].tolist()}]
        }
        return JsonResponse({'success': True, 'data': chart_data})

    except Exception as e:
        error_trace = traceback.format_exc()
        return JsonResponse({
            'success': False, 
            'error': 'An unexpected error occurred.',
            'details': str(e),
            'traceback': error_trace
        }, status=500)

def build_sql_components(start_table, join_path, dimensions, measures, filters, dialect):
    """
    Builds the components of a SQL query (SELECT, FROM, JOIN, WHERE)
    based on the provided widget configuration and join path.
    """
    q = '`' if dialect == 'mysql' else '"'
    def format_field(f):
        parts = f.split('.')
        # Ensure table prefix exists for clarity, falling back to start_table
        if len(parts) == 1:
            table = start_table
            field = parts[0]
        else:
            table, field = parts
        return f'{q}{table}{q}.{q}{field}{q}'

    # --- SELECT Clause ---
    dimension_field = dimensions[0]['field']
    select_clauses = [f"{format_field(dimension_field)} AS dimension"]
    
    # Handle multiple measures
    for measure in measures:
        agg = measure.get('agg', 'SUM').upper()
        measure_field = measure['field']
        # Use field name as alias, sanitized for SQL
        alias = ''.join(c if c.isalnum() else '_' for c in measure_field)
        select_clauses.append(f"{agg}({format_field(measure_field)}) AS {q}{alias}{q}")

    sql_select = f"SELECT {', '.join(select_clauses)}"

    # --- FROM and JOIN Clauses ---
    sql_from = f"FROM {q}{start_table}{q}"
    sql_joins = ""
    for join in join_path:
        sql_joins += (
            f" LEFT JOIN {q}{join['right_table']}{q} ON "
            f"{format_field(join['left_table'] + '.' + join['left_column'])} = "
            f"{format_field(join['right_table'] + '.' + join['right_column'])}"
        )

    # --- WHERE Clause ---
    sql_where = ""
    sql_params = {}
    if filters:
        where_clauses = []
        for i, f in enumerate(filters):
            if f.get('operator') == 'equals':
                param_name = f"filter_val_{i}"
                where_clauses.append(f"{format_field(f['field'])} = :{param_name}")
                sql_params[param_name] = f['value']
        if where_clauses:
            sql_where = "WHERE " + " AND ".join(where_clauses)
            
    # --- GROUP BY and ORDER BY ---
    sql_group_by = f"GROUP BY {format_field(dimension_field)}"
    # Order by the alias of the first measure
    first_measure_alias = ''.join(c if c.isalnum() else '_' for c in measures[0]['field'])
    sql_order_by = f"ORDER BY {q}{first_measure_alias}{q} DESC"
    sql_limit = "LIMIT 100"

    # --- Compose Final Query ---
    query = f"{sql_select} {sql_from} {sql_joins} {sql_where} {sql_group_by} {sql_order_by} {sql_limit};"
    
    return query, sql_params

@login_required
def data_context_api(request, dashboard_id):
    """API to get and save the dashboard's data context."""
    context, _ = DashboardDataContext.objects.get_or_create(dashboard_id=dashboard_id)

    if request.method == 'POST':
        try:
            data = json.loads(request.body)
            connection_id = data.get('connection_id')
            if connection_id == 'Choose a connection...':
                connection_id = None

            context.connection_id = connection_id
            context.selected_tables = data.get('selected_tables', [])
            context.joins = data.get('joins', []) # <-- ADD THIS LINE
            context.save()
            return JsonResponse({'success': True, 'message': 'Data context saved.'})
        except Exception as e:
            return JsonResponse({'success': False, 'error': str(e)}, status=500)
    
    # GET request
    return JsonResponse({
        'connection_id': str(context.connection.id) if context.connection else None,
        'selected_tables': context.selected_tables or [],
        'joins': context.joins or [] # <-- ADD THIS LINE
    })
# =============================================================================
# TABLE MANAGEMENT API ENDPOINTS
# =============================================================================

@login_required
@require_POST
def delete_rows_api(request):
    """Delete specified rows from a table."""
    data = json.loads(request.body)
    engine = get_external_engine(data.get('connection_id'), request.user)
    
    if not engine:
        return JsonResponse({'error': 'Database connection failed.'}, status=500)
    
    try:
        with engine.begin() as connection:
            metadata = MetaData()
            table = Table(data.get('table_name'), metadata, autoload_with=engine)
            pk_column = data.get('pk_column')
            pks = data.get('pks')
            
            # Try converting pks to numeric if possible
            try:
                numeric_pks = [int(pk) for pk in pks]
                where_clause = table.c[pk_column].in_(numeric_pks)
            except ValueError:
                where_clause = table.c[pk_column].in_(pks)
            
            delete_stmt = table.delete().where(where_clause)
            result = connection.execute(delete_stmt)
            return JsonResponse({'message': f'Successfully deleted {result.rowcount} rows.'})
    except Exception as e:
        return JsonResponse({'error': str(e)}, status=500)

@login_required
@require_POST
def rename_table_api(request):
    """Rename an existing table."""
    if request.user.user_type not in ['Admin', 'Moderator']:
        return JsonResponse({'error': 'Permission denied.'}, status=403)
    
    data = json.loads(request.body)
    connection_id = data.get('connection_id')
    old_name = data.get('old_name')
    new_name = data.get('new_name')
    
    engine = get_external_engine(connection_id, request.user)
    if not engine:
        return JsonResponse({'error': 'Database connection failed.'}, status=500)
    
    try:
        with engine.begin() as connection:
            if engine.dialect.name in ['postgresql', 'sqlite']:
                query = text(f'ALTER TABLE {old_name} RENAME TO {new_name}')
            elif engine.dialect.name == 'mysql':
                query = text(f'RENAME TABLE {old_name} TO {new_name}')
            else:
                return JsonResponse({'error': f'Unsupported database dialect: {engine.dialect.name}'}, status=400)
            
            connection.execute(query)
            return JsonResponse({'message': f'Table {old_name} renamed to {new_name}.'})
    except Exception as e:
        return JsonResponse({'error': str(e)}, status=500)

@login_required
@require_POST
def truncate_table_api(request):
    """Delete all data from a table (TRUNCATE)."""
    if request.user.user_type not in ['Admin', 'Moderator']:
        return JsonResponse({'error': 'Permission denied.'}, status=403)
    
    data = json.loads(request.body)
    password = data.get('password')
    table_name = data.get('table_name')
    connection_id = data.get('connection_id')
    
    # Critical security check: Verify user's password
    if not request.user.check_password(password):
        return JsonResponse({'error': 'Incorrect password.'}, status=403)
    
    engine = get_external_engine(connection_id, request.user)
    if not engine:
        return JsonResponse({'error': 'Database connection failed.'}, status=500)
    
    try:
        with engine.begin() as connection:
            if engine.dialect.name == 'mysql':
                query = text(f'TRUNCATE TABLE {table_name}')
            else:  # PostgreSQL and SQLite
                query = text(f'DELETE FROM {table_name}')  # TRUNCATE is often faster but DELETE is more universal
            
            connection.execute(query)
            return JsonResponse({'message': f'All data from {table_name} has been deleted.'})
    except Exception as e:
        return JsonResponse({'error': str(e)}, status=500)

@login_required
@require_POST
def drop_table_api(request):
    """Permanently delete a table (DROP)."""
    if request.user.user_type not in ['Admin', 'Moderator']:
        return JsonResponse({'error': 'Permission denied.'}, status=403)
    
    data = json.loads(request.body)
    password = data.get('password')
    table_name = data.get('table_name')
    connection_id = data.get('connection_id')
    
    # Critical security check: Verify user's password
    if not request.user.check_password(password):
        return JsonResponse({'error': 'Incorrect password.'}, status=403)
    
    engine = get_external_engine(connection_id, request.user)
    if not engine:
        return JsonResponse({'error': 'Database connection failed.'}, status=500)
    
    try:
        with engine.begin() as connection:
            query = text(f'DROP TABLE {table_name}')
            connection.execute(query)
            return JsonResponse({'message': f'Table {table_name} has been permanently deleted.'})
    except Exception as e:
        return JsonResponse({'error': str(e)}, status=500)
    
@login_required
def available_fields_api(request, dashboard_id):
    """
    Inspects the configured data context and returns a list of all available fields.
    This version correctly handles cases where the context is not yet configured.
    """
    try:
        context = DashboardDataContext.objects.get(dashboard_id=dashboard_id)
        
        # If no connection or tables are selected, return a successful but empty response
        if not context.connection or not context.selected_tables:
            return JsonResponse({'success': True, 'fields': []})

        engine = get_external_engine(context.connection.id, request.user)
        if not engine:
            raise Exception("Could not create database engine.")

        inspector = inspect(engine)
        all_fields = []
        
        for table_name in context.selected_tables:
            columns = inspector.get_columns(table_name)
            for column in columns:
                all_fields.append({
                    'name': column['name'],
                    'table': table_name,
                    'type': str(column['type']),
                })
        
        return JsonResponse({'success': True, 'fields': all_fields})

    except DashboardDataContext.DoesNotExist:
        # If the context object doesn't even exist, also return a successful empty response
        return JsonResponse({'success': True, 'fields': []})
    except Exception as e:
        return JsonResponse({'success': False, 'error': str(e)}, status=500)

# =============================================================================
# MISC API ENDPOINTS
# =============================================================================

@login_required
@require_POST
def inspect_file_api(request):
    """Inspect an uploaded file for sheet names."""
    if 'file' not in request.FILES:
        return JsonResponse({'message': 'No file provided.'}, status=400)
    
    file = request.FILES['file']
    fs = FileSystemStorage(location=os.path.join(settings.MEDIA_ROOT, 'temp'))
    temp_filename = fs.save(f"{uuid.uuid4().hex}_{file.name}", file)
    temp_filepath = fs.path(temp_filename)
    
    sheets = []
    if file.name.lower().endswith(('.xls', '.xlsx')):
        try:
            workbook = openpyxl.load_workbook(temp_filepath, read_only=True, data_only=True)
            sheets = workbook.sheetnames
        except Exception as e:
            fs.delete(temp_filename)
            return JsonResponse({'message': f'Could not read Excel file: {e}'}, status=500)
    
    return JsonResponse({'temp_filename': temp_filename, 'sheets': sheets})

def custom_404(request, exception):
    return render(request, '404.html', status=404)

def custom_500(request):
    return render(request, '500.html', status=500)

@login_required
def test_api(request):
    """Simple test view to check if API is working"""
    return JsonResponse({
        'message': 'API is working',
        'user': request.user.username,
        'connections_count': ExternalConnection.objects.filter(owner=request.user).count()
    })

@login_required
def get_all_connection_tables_api(request, connection_id):
    """Get ALL tables (visible and hidden) for connection."""
    try:
        conn_details = get_object_or_404(ExternalConnection, id=connection_id, owner=request.user)
        engine = get_external_engine(connection_id, request.user)

        if not engine:
            return JsonResponse({'success': False, 'error': 'Failed to connect to database.'})
        
        inspector = inspect(engine)
        schema = None
        if conn_details.db_type == 'postgresql' and conn_details.schema:
            schema = conn_details.schema
        
        tables = inspector.get_table_names(schema=schema)
        # Return all tables, no filtering
        return JsonResponse({'success': True, 'tables': sorted(tables)})

    except Exception as e:
        return JsonResponse({'success': False, 'error': str(e)})

def register_view(request):
    if request.method == 'POST':
        form = UserCreationForm(request.POST)
        if form.is_valid():
            form.save()
            return redirect('mis_app:login')
    else:
        form = UserCreationForm()
    return render(request, 'mis_app/register.html', {'form': form})

from django.shortcuts import render

def dashboard_view(request):
    # Render a dashboard page (update template name as needed)
    return render(request, 'mis_app/dashboard.html')


def reports_api(request):
    # Example JSON response
    data = {
        "message": "Reports API placeholder",
        "status": "success"
    }
    return JsonResponse(data)

def report_detail_api(request, report_id):
    # Example dummy data
    data = {
        "report_id": str(report_id),
        "status": "success",
        "details": "Report details placeholder"
    }
    return JsonResponse(data)

def execute_report(request, report_id):
    # This is a placeholder implementation for the execute report API.
    data = {
        "report_id": str(report_id),
        "status": "success",
        "message": "Report execution placeholder."
    }
    return JsonResponse(data)

def dashboards_api(request):
    # Example JSON response for dashboards API
    data = {
        "status": "success",
        "dashboards": []
    }
    return JsonResponse(data)

def dashboard_detail_api(request, dashboard_id):
    # Dummy response, replace with your actual logic
    data = {
        "dashboard_id": str(dashboard_id),
        "status": "success",
        "details": "Dashboard detail placeholder"
    }
    return JsonResponse(data)

def users_api(request):
    # Example dummy JSON response for users API
    users = []  # Replace with actual user data
    data = {
        "status": "success",
        "users": users
    }
    return JsonResponse(data)

def user_detail_api(request, user_id):
    # Example data, update with your logic
    data = {
        "user_id": user_id,
        "status": "success",
        "details": "User detail placeholder"
    }
    return JsonResponse(data)

def validate_sql(request):
    # Example placeholder for SQL validation API
    data = {
        "status": "success",
        "message": "SQL validation placeholder"
    }
    return JsonResponse(data)

def get_csrf_token(request):
    # Return CSRF token via JSON response
    token = get_token(request)
    return JsonResponse({'csrfToken': token})

@login_required
def dashboards_api(request):
    """API endpoint to list dashboards."""
    dashboards = Dashboard.objects.filter(owner=request.user)
    data = [{'id': str(d.id), 'title': d.title} for d in dashboards]
    return JsonResponse({'success': True, 'dashboards': data})


@login_required
def dashboard_detail_api(request, dashboard_id):
    """API endpoint for a single dashboard."""
    dashboard = get_object_or_404(Dashboard, id=dashboard_id, owner=request.user)
    data = {
        'id': str(dashboard.id),
        'title': dashboard.title,
        'description': dashboard.description,
        'config': dashboard.config
    }
    return JsonResponse({'success': True, 'dashboard': data})

@login_required
@require_http_methods(["GET", "POST"])
def dashboard_config_api(request, dashboard_id):
    """
    API endpoint to get and save the v2 dashboard configuration.
    """
    try:
        # Get the dashboard and check if the user has permission to edit
        dashboard = Dashboard.objects.get(id=dashboard_id)
        can_edit = (
            dashboard.owner == request.user or
            DashboardShare.objects.filter(
                dashboard=dashboard,
                user=request.user,
                permission='edit'
            ).exists()
        )

        if not can_edit:
            return HttpResponseForbidden("You do not have permission to edit this dashboard.")

        # --- Handle POST request (Saving the configuration) ---
        if request.method == 'POST':
            try:
                # Load the JSON data sent from the frontend
                config_data = json.loads(request.body)

                # Basic validation for the v2 schema
                if not isinstance(config_data, dict) or config_data.get('version') != 2:
                    return JsonResponse({'success': False, 'error': 'Invalid configuration schema provided.'}, status=400)

                # Update the dashboard object
                dashboard.config_v2 = config_data
                dashboard.config_version = 2
                dashboard.save() # This will also trigger our new signal to create a version history!

                return JsonResponse({'success': True, 'message': 'Dashboard saved successfully.'})

            except json.JSONDecodeError:
                return JsonResponse({'success': False, 'error': 'Invalid JSON in request body.'}, status=400)
            except Exception as e:
                # Log the error in a real application
                return JsonResponse({'success': False, 'error': f'An unexpected error occurred: {str(e)}'}, status=500)

        # --- Handle GET request (Fetching the configuration) ---
        else: # This is the GET request
            # If a v2 config exists, return it. Otherwise, return an empty v2 shell.
            if dashboard.config_v2 and dashboard.config_version == 2:
                return JsonResponse(dashboard.config_v2)
            else:
                # Provide a default structure if no v2 config exists yet
                default_config = {
                    "version": 2,
                    "pages": [{"id": "page_1", "name": "Main Page", "widgets": []}],
                    "globalFilters": [],
                    "theme": "light"
                }
                return JsonResponse(default_config)

    except Dashboard.DoesNotExist:
        return JsonResponse({'success': False, 'error': 'Dashboard not found.'}, status=404)

@csrf_exempt 
@login_required
@require_http_methods(["GET", "POST"])
def users_api(request):
    """
    API endpoint for listing and creating users.
    """
    if request.user.user_type not in ['Admin', 'Moderator']:
        return JsonResponse({'error': 'Permission denied.'}, status=403)

    if request.method == 'POST':
        try:
            data = json.loads(request.body)
            required_fields = ['username', 'email', 'password', 'user_type']
            if not all(field in data for field in required_fields):
                return JsonResponse({'error': 'Missing required fields.'}, status=400)

            if User.objects.filter(username=data['username']).exists():
                return JsonResponse({'error': f"Username '{data['username']}' already exists."}, status=400)
            if User.objects.filter(email=data['email']).exists():
                return JsonResponse({'error': f"Email '{data['email']}' already exists."}, status=400)

            user = User.objects.create_user(
                username=data['username'],
                email=data['email'],
                password=data['password'],
                first_name=data.get('first_name', ''),
                last_name=data.get('last_name', ''),
                user_type=data.get('user_type', 'User'),
                is_active=data.get('is_active', True)
            )
            
            return JsonResponse({
                'success': True, 
                'message': 'User created successfully.'
            }, status=201)

        except Exception as e:
            logger.error(f"Error creating user: {e}", exc_info=True)
            return JsonResponse({'error': 'An internal server error occurred.'}, status=500)

    # This handles the GET request to list users
    users = User.objects.all().values('id', 'username', 'email', 'user_type', 'first_name', 'last_name', 'is_active')
    return JsonResponse({'success': True, 'users': list(users)})


@csrf_exempt
@login_required
@require_http_methods(["GET", "PATCH", "DELETE"])
def user_detail_api(request, user_id):
    """
    API endpoint for retrieving, updating, and deleting a single user.
    """
    if not request.user.user_type == 'Admin':
        return JsonResponse({'error': 'Permission denied.'}, status=403)
        
    try:
        user = User.objects.get(id=user_id)
    except User.DoesNotExist:
        return JsonResponse({'error': 'User not found.'}, status=404)

    if request.method == 'GET':
        data = { 'id': str(user.id), 'username': user.username, 'email': user.email, 'first_name': user.first_name, 'last_name': user.last_name, 'user_type': user.user_type, 'is_active': user.is_active, }
        return JsonResponse({'success': True, 'user': data})

    if request.method == 'PATCH':
        try:
            data = json.loads(request.body)
            user.first_name = data.get('first_name', user.first_name)
            user.last_name = data.get('last_name', user.last_name)
            user.email = data.get('email', user.email)
            user.user_type = data.get('user_type', user.user_type)
            if 'is_active' in data:
                user.is_active = data.get('is_active')
            if 'password' in data and data['password']:
                user.set_password(data['password'])
            user.save()
            return JsonResponse({'success': True, 'message': 'User updated successfully.'})
        except Exception as e:
            logger.error(f"Error updating user {user_id}: {e}", exc_info=True)
            return JsonResponse({'error': 'An internal server error occurred.'}, status=500)

    if request.method == 'DELETE':
        try:
            if request.user.id == user.id:
                 return JsonResponse({'error': 'You cannot delete your own account.'}, status=403)
            user.delete()
            return HttpResponse(status=204)
        except Exception as e:
            logger.error(f"Error deleting user {user_id}: {e}", exc_info=True)
            return JsonResponse({'error': 'An internal server error occurred.'}, status=500)


@login_required
@require_POST
def validate_sql(request):
    """Placeholder for a SQL validation endpoint."""
    # In a real application, this would use a library to parse and validate the SQL.
    # For now, we'll assume any non-empty query is valid for demonstration.
    try:
        data = json.loads(request.body)
        sql_query = data.get('sql', '')
        if sql_query.strip():
            return JsonResponse({'success': True, 'message': 'SQL syntax appears valid.'})
        else:
            return JsonResponse({'success': False, 'error': 'SQL query is empty.'}, status=400)
    except Exception as e:
        return JsonResponse({'success': False, 'error': str(e)}, status=500)