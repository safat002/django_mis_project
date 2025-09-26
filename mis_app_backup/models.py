import uuid
from django.db import models
from django.contrib.auth.models import AbstractUser
from django.utils import timezone
from django.conf import settings

class User(AbstractUser):
    """Extended User model with MIS-specific fields"""
    USER_TYPE_CHOICES = [
        ('Admin', 'Administrator'),
        ('Moderator', 'Moderator'),
        ('User', 'Regular User'),
        ('Viewer', 'View Only'),
    ]
    
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user_type = models.CharField(max_length=50, choices=USER_TYPE_CHOICES, default='User')
    pinned_dashboards = models.JSONField(default=list, blank=True)
    pinned_reports = models.JSONField(default=list, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.username


class UserGroup(models.Model):
    """User groups for permission management"""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=100, unique=True)
    description = models.TextField(blank=True)
    users = models.ManyToManyField(User, related_name='user_groups', blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.name


class ExternalConnection(models.Model):
    """External database connections"""
    DB_TYPE_CHOICES = [
        ('postgresql', 'PostgreSQL'),
        ('mysql', 'MySQL'),
        ('sqlite', 'SQLite'),
        ('oracle', 'Oracle'),
        ('mssql', 'Microsoft SQL Server'),
        ('snowflake', 'Snowflake'),
    ]
    
    HEALTH_STATUS_CHOICES = [
        ('healthy', 'Healthy'),
        ('unhealthy', 'Unhealthy'),
        ('error', 'Error'),
        ('unknown', 'Unknown'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    nickname = models.CharField(max_length=100, unique=True)
    db_type = models.CharField(max_length=50, choices=DB_TYPE_CHOICES)
    host = models.CharField(max_length=255, blank=True, null=True)
    port = models.CharField(max_length=10, blank=True, null=True)
    username = models.CharField(max_length=100, blank=True, null=True)
    password = models.CharField(max_length=255, blank=True, null=True)
    db_name = models.CharField(max_length=100, blank=True, null=True)
    schema = models.CharField(max_length=100, blank=True, null=True)
    filepath = models.CharField(max_length=255, blank=True, null=True)  # For SQLite
    is_default = models.BooleanField(default=False)
    owner = models.ForeignKey(User, on_delete=models.CASCADE, related_name='db_connections')
    hidden_tables = models.TextField(blank=True, null=True)
    last_health_check = models.DateTimeField(null=True, blank=True)
    health_status = models.CharField(max_length=20, choices=HEALTH_STATUS_CHOICES, default='unknown')
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.nickname} ({self.db_type})"

    def get_uri(self):
        """Build SQLAlchemy connection URI"""
        if self.db_type == 'sqlite':
            return f"sqlite:///{self.filepath}"
        
        driver_map = {
            'postgresql': '+psycopg2',
            'mysql': '+pymysql',
            'oracle': '+cx_oracle',
            'mssql': '+pyodbc',
        }
        
        driver = driver_map.get(self.db_type, '')
        uri = f"{self.db_type}{driver}://{self.username}:{self.password}@{self.host}:{self.port}/{self.db_name}"
        
        if self.db_type == 'postgresql' and self.schema:
            uri += f"?options=-csearch_path%3D{self.schema}"
        
        return uri

    class Meta:
        unique_together = ['owner', 'nickname']


class GroupPermission(models.Model):
    """Group-based permissions for database access"""
    PERMISSION_LEVELS = [
        ('view', 'View Only'),
        ('edit', 'Edit Access'),
        ('admin', 'Admin Access'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    group = models.ForeignKey(UserGroup, on_delete=models.CASCADE, related_name='permissions')
    connection = models.ForeignKey(ExternalConnection, on_delete=models.CASCADE)
    table_name = models.CharField(max_length=255)  # '*' for all tables
    permission_level = models.CharField(max_length=50, choices=PERMISSION_LEVELS)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ['group', 'connection', 'table_name']


class SavedReport(models.Model):
    """Saved report configurations"""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    report_name = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    report_config = models.JSONField()
    pivot_config = models.JSONField(null=True, blank=True)
    data_prep_recipe = models.JSONField(default=list, blank=True)
    owner = models.ForeignKey(User, on_delete=models.CASCADE, related_name='owned_reports')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.report_name

    class Meta:
        unique_together = ['owner', 'report_name']
        ordering = ['-updated_at']


class ReportShare(models.Model):
    """Tracks reports shared between users."""
    class Permission(models.TextChoices):
        VIEW = 'view', 'View Only'
        EDIT = 'edit', 'Can Edit'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    report = models.ForeignKey('SavedReport', on_delete=models.CASCADE, related_name='shares')
    shared_with = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='shared_reports')
    permission = models.CharField(max_length=4, choices=Permission.choices, default=Permission.VIEW)
    shared_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='reports_shared_by')
    shared_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        # Ensure a user can only be granted permission for a report once
        unique_together = ('report', 'shared_with')

    def __str__(self):
        return f"'{self.report.report_name}' shared with '{self.shared_with.username}'"


class Dashboard(models.Model):
    """Dashboard configurations"""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    config = models.JSONField(default=dict, blank=True)
    config_v2 = models.JSONField(default=dict, blank=True) # For the new, structured schema
    config_version = models.IntegerField(default=1)
    owner = models.ForeignKey(User, on_delete=models.CASCADE, related_name='owned_dashboards')
    is_public = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.title

    class Meta:
        ordering = ['-updated_at']


class DashboardShare(models.Model):
    """Dashboard sharing permissions"""
    PERMISSION_CHOICES = [
        ('view', 'View Only'),
        ('edit', 'Edit Access'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    dashboard = models.ForeignKey(Dashboard, on_delete=models.CASCADE)
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='received_dashboard_shares')
    permission = models.CharField(max_length=10, choices=PERMISSION_CHOICES, default='view')
    shared_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, related_name='given_dashboard_shares')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ['dashboard', 'user']


class Widget(models.Model):
    """Dashboard widgets"""
    WIDGET_TYPE_CHOICES = [
        ('chart', 'Chart Widget'),
        ('metric', 'Metric Widget'),
        ('table', 'Data Table'),
        ('filter', 'Filter Widget'),
        ('text', 'Text Widget'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    dashboard = models.ForeignKey(Dashboard, on_delete=models.CASCADE, related_name='widgets')
    type = models.CharField(max_length=50, choices=WIDGET_TYPE_CHOICES)
    title = models.CharField(max_length=200, blank=True)
    config = models.JSONField(default=dict, blank=True)
    position = models.JSONField(default=dict, blank=True)  # {x, y, w, h}
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.title or 'Untitled'} ({self.type})"

    class Meta:
        ordering = ['created_at']


class Notification(models.Model):
    """User notifications"""
    PRIORITY_CHOICES = [
        ('low', 'Low'),
        ('medium', 'Medium'),
        ('high', 'High'),
        ('critical', 'Critical'),
    ]

    TYPE_CHOICES = [
        ('dashboard_shared', 'Dashboard Shared'),
        ('dashboard_access_changed', 'Dashboard Access Changed'),
        ('dashboard_data_refresh', 'Dashboard Data Updated'),
        ('dashboard_refresh_failed', 'Dashboard Refresh Failed'),
        ('widget_error', 'Widget Error'),
        ('report_shared', 'Report Shared'),
        ('report_execution_complete', 'Report Execution Complete'),
        ('report_execution_failed', 'Report Execution Failed'),
        ('scheduled_report_success', 'Scheduled Report Success'),
        ('scheduled_report_failed', 'Scheduled Report Failed'),
        ('data_source_added', 'New Data Source Added'),
        ('data_upload_complete', 'Data Upload Complete'),
        ('data_upload_failed', 'Data Upload Failed'),
        ('data_freshness_warning', 'Stale Data Warning'),
        ('schema_change_detected', 'Database Schema Changed'),
        ('connection_health_degraded', 'Connection Health Issues'),
        ('role_changed', 'User Role Changed'),
        ('ownership_transferred', 'Ownership Transferred'),
        ('team_invite', 'Team Invitation'),
        ('security_alert', 'Security Alert'),
        ('performance_regression', 'Performance Issues Detected'),
        ('storage_warning', 'Storage Limit Warning'),
        ('maintenance_scheduled', 'Scheduled Maintenance'),
        ('comment_added', 'New Comment'),
        ('mention_received', 'You Were Mentioned'),
        ('review_requested', 'Review Requested'),
        ('anomaly_detected', 'Data Anomaly Detected'),
        ('kpi_threshold_reached', 'KPI Threshold Reached'),
        ('insight_generated', 'New Insights Available'),
        ('welcome', 'Welcome'),
        ('daily_digest', 'Daily Digest'),
        ('performance_insights', 'Performance Insights'),
        ('performance_warning', 'Performance Warning'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    type = models.CharField(max_length=50, choices=TYPE_CHOICES)
    recipient = models.ForeignKey(User, on_delete=models.CASCADE, related_name='notifications')
    title = models.CharField(max_length=200)
    message = models.TextField()
    priority = models.CharField(max_length=10, choices=PRIORITY_CHOICES, default='medium')
    metadata = models.JSONField(default=dict, blank=True)
    related_object_type = models.CharField(max_length=50, blank=True, null=True)
    related_object_id = models.CharField(max_length=100, blank=True, null=True)
    is_read = models.BooleanField(default=False)
    read_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.title} - {self.recipient.username}"

    class Meta:
        ordering = ['-created_at']


class ExportHistory(models.Model):
    """Export history tracking"""
    FORMAT_CHOICES = [
        ('csv', 'CSV'),
        ('excel', 'Excel'),
        ('json', 'JSON'),
        ('pdf', 'PDF'),
        ('html', 'HTML'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='exports')
    format_type = models.CharField(max_length=10, choices=FORMAT_CHOICES)
    filename = models.CharField(max_length=255)
    row_count = models.IntegerField()
    file_size = models.IntegerField()  # Size in bytes
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.filename} ({self.format_type})"

    class Meta:
        ordering = ['-created_at']


class CleanedDataSource(models.Model):
    """Cleaned and prepared data sources (Corrected)"""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=255)
    view_name = models.CharField(max_length=255) # The actual view name in the database
    connection = models.ForeignKey(ExternalConnection, on_delete=models.CASCADE, null=True)
    owner = models.ForeignKey(User, on_delete=models.CASCADE, related_name='cleaned_data_sources')
    source_config = models.JSONField(default=dict) # The report config used as the base
    recipe = models.JSONField(default=list) # The data preparation steps
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.name

    class Meta:
        # A user cannot have two cleaned sources with the same name
        unique_together = ['owner', 'name']
        ordering = ['-created_at']


class DrillDownPath(models.Model):
    """Drill down paths for data exploration"""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    connection = models.ForeignKey(ExternalConnection, on_delete=models.CASCADE)
    table_name = models.CharField(max_length=255)
    field_order = models.TextField()  # Comma-separated list of field names
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ['connection', 'table_name']


class ConnectionJoin(models.Model):
    """Predefined joins between tables in a connection."""
    
    JOIN_TYPE_CHOICES = [
        ('INNER', 'Inner Join'),
        ('LEFT', 'Left Join'),
        ('RIGHT', 'Right Join'),
        ('FULL', 'Full Outer Join'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    connection = models.ForeignKey(ExternalConnection, on_delete=models.CASCADE, related_name='joins')
    left_table = models.CharField(max_length=255)
    left_column = models.CharField(max_length=255)
    right_table = models.CharField(max_length=255)
    right_column = models.CharField(max_length=255)
    join_type = models.CharField(max_length=10, choices=JOIN_TYPE_CHOICES, default='INNER')
    cardinality = models.CharField(max_length=50, blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ['connection', 'left_table', 'left_column', 'right_table', 'right_column']

    def __str__(self):
        return f"{self.left_table}.{self.left_column} -> {self.right_table}.{self.right_column}"


class CanvasLayout(models.Model):
    """Visual layout for data modeling canvas."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    connection = models.ForeignKey(ExternalConnection, on_delete=models.CASCADE)
    table_name = models.CharField(max_length=255)
    x_pos = models.IntegerField(default=0)
    y_pos = models.IntegerField(default=0)
    collapsed = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ['connection', 'table_name']

    def __str__(self):
        return f"{self.table_name} @ ({self.x_pos}, {self.y_pos})"


class DashboardDataContext(models.Model):
    """Centralized data configuration for dashboards"""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    dashboard = models.OneToOneField(Dashboard, on_delete=models.CASCADE, related_name='data_context')
    connection = models.ForeignKey(ExternalConnection, on_delete=models.SET_NULL, null=True, blank=True)
    selected_tables = models.JSONField(default=list, blank=True)
    joins = models.JSONField(default=list, blank=True)
    calculated_fields = models.JSONField(default=list, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Data context for {self.dashboard.title}"

class DashboardVersionHistory(models.Model):
    """
    Stores snapshots of a dashboard's configuration over time.
    Supports the version history and rollback feature.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    dashboard = models.ForeignKey(Dashboard, on_delete=models.CASCADE, related_name='history')
    version_number = models.PositiveIntegerField()
    config_snapshot = models.JSONField(default=dict)
    saved_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True)
    saved_at = models.DateTimeField(auto_now_add=True)
    notes = models.CharField(max_length=255, blank=True, help_text="e.g., 'Pre-Q3 presentation layout'")

    class Meta:
        ordering = ['-saved_at']
        unique_together = ['dashboard', 'version_number']

    def __str__(self):
        return f"{self.dashboard.title} - Version {self.version_number}"


class WidgetComment(models.Model):
    """
    Handles threaded comments on specific dashboard widgets.
    Supports the collaboration feature.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    dashboard = models.ForeignKey(Dashboard, on_delete=models.CASCADE, related_name='comments')
    widget_id = models.CharField(max_length=100) # The widget's unique ID from the config JSON
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    parent = models.ForeignKey('self', on_delete=models.CASCADE, null=True, blank=True, related_name='replies')
    content = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['created_at']

    def __str__(self):
        return f"Comment by {self.user.username} on widget {self.widget_id}"
    
class AuditLog(models.Model):
    """Audit trail for user actions"""
    ACTION_TYPES = [
        ('create', 'Create'),
        ('update', 'Update'),
        ('delete', 'Delete'),
        ('view', 'View'),
        ('export', 'Export'),
        ('login', 'Login'),
        ('logout', 'Logout'),
        ('share', 'Share'),
        ('execute', 'Execute'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='audit_logs')
    action = models.CharField(max_length=50, choices=ACTION_TYPES)
    object_type = models.CharField(max_length=50)  # dashboard, report, connection, etc.
    object_id = models.CharField(max_length=100)
    object_name = models.CharField(max_length=200, blank=True)
    details = models.JSONField(default=dict, blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.user.username} {self.action} {self.object_type} at {self.created_at}"

    class Meta:
        ordering = ['-created_at']


# Legacy compatibility - create aliases for Flask models if needed
DBConnection = ExternalConnection  # For backward compatibility