from django.urls import path
from . import views

app_name = 'intelligent_import'

urlpatterns = [
    # Dashboard and main views
    path('', views.intelligent_import_dashboard, name='dashboard'),

    # API endpoints
    path('api/sessions/', views.list_sessions, name='list_sessions'),
    path('api/upload-analyze/', views.upload_and_analyze, name='upload_analyze'),
    path('api/define-mapping/', views.define_column_mapping, name='define_mapping'),
    path('api/validate-preview-data/', views.validate_and_preview_data, name='validate_preview_data'),
    path('api/approve-import/', views.approve_and_import, name='approve_import'),

    # Template API endpoints
    path('api/report-templates/', views.report_templates_api, name='report_templates_api'),
    path('api/suggest-mapping/', views.suggest_mapping_api, name='suggest_mapping_api'),
    path('api/session/<uuid:session_id>/report-template/', views.set_session_report_template_api, name='set_session_report_template'),

    # Session management
    path('api/session/<uuid:session_id>/enter/', views.enter_session, name='enter_session'),
    path('api/session/<uuid:session_id>/cancel/', views.cancel_session, name='cancel_session'),
    path('api/session/<uuid:session_id>/delete/', views.delete_session, name='delete_session'),

    # Additional session views
    path('session/<uuid:session_id>/', views.session_detail, name='session_detail'),
    path('session/<uuid:session_id>/approve-master-data/', views.manage_master_data_candidates, name='manage_master_data'),
]
