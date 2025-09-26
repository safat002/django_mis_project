# tests/test_permissions.py

from django.test import TestCase
from django.contrib.auth import get_user_model
from mis_app.models import UserPermission, ExternalConnection
# We will import the service once it is created
# from mis_app.services import get_accessible_connections

User = get_user_model()

class PermissionIntegrationTests(TestCase):

    def setUp(self):
        self.viewer_user = User.objects.create_user(username='testviewer', email='viewer@example.com', password='password', user_type='User')
        self.admin_user = User.objects.create_user(username='adminuser', email='admin@example.com', password='password', user_type='Admin')
        self.connection = ExternalConnection.objects.create(owner=self.admin_user, nickname='Test Connection')

    def test_user_without_permission_cannot_see_connection(self):
        # This will fail until get_accessible_connections is implemented
        try:
            from mis_app.services import get_accessible_connections
            accessible_connections = get_accessible_connections(self.viewer_user)
            self.assertNotIn(self.connection, accessible_connections)
        except ImportError:
            self.fail("mis_app.services not created yet")

    def test_granting_permission_makes_connection_visible(self):
        UserPermission.objects.create(
            user=self.viewer_user,
            resource_type='connection',
            resource_id=str(self.connection.id),
            resource_name=self.connection.nickname,
            permission_level='view'
        )
        # This will fail until get_accessible_connections is implemented
        try:
            from mis_app.services import get_accessible_connections
            accessible_connections = get_accessible_connections(self.viewer_user)
            self.assertIn(self.connection, accessible_connections)
        except ImportError:
            self.fail("mis_app.services not created yet")

    def test_revoking_permission_hides_connection(self):
        permission = UserPermission.objects.create(
            user=self.viewer_user,
            resource_type='connection',
            resource_id=str(self.connection.id),
            resource_name=self.connection.nickname,
            permission_level='view'
        )
        permission.delete()
        # This will fail until get_accessible_connections is implemented
        try:
            from mis_app.services import get_accessible_connections
            accessible_connections = get_accessible_connections(self.viewer_user)
            self.assertNotIn(self.connection, accessible_connections)
        except ImportError:
            self.fail("mis_app.services not created yet")
