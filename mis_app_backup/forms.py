# mis_app/forms.py
"""
Django Forms for MIS Application
"""

from django import forms
from django.contrib.auth.forms import UserCreationForm
from .models import User, ExternalConnection, SavedReport, Dashboard

class LoginForm(forms.Form):
    """Login form for user authentication."""
    username = forms.CharField(
        max_length=150,
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': 'Username',
            'autofocus': True
        })
    )
    password = forms.CharField(
        widget=forms.PasswordInput(attrs={
            'class': 'form-control',
            'placeholder': 'Password'
        })
    )

class UserRegistrationForm(UserCreationForm):
    """Extended user registration form."""
    email = forms.EmailField(
        required=True,
        widget=forms.EmailInput(attrs={'class': 'form-control'})
    )
    first_name = forms.CharField(
        max_length=30,
        required=True,
        widget=forms.TextInput(attrs={'class': 'form-control'})
    )
    last_name = forms.CharField(
        max_length=30,
        required=True,
        widget=forms.TextInput(attrs={'class': 'form-control'})
    )
    department = forms.CharField(
        max_length=100,
        required=False,
        widget=forms.TextInput(attrs={'class': 'form-control'})
    )
    phone_number = forms.CharField(
        max_length=20,
        required=False,
        widget=forms.TextInput(attrs={'class': 'form-control'})
    )

    class Meta:
        model = User
        fields = ('username', 'first_name', 'last_name', 'email', 
                 'department', 'phone_number', 'password1', 'password2')

class ConnectionForm(forms.ModelForm):
    """Form for creating/editing database connections."""
    class Meta:
        model = ExternalConnection
        fields = ['nickname', 'dbtype', 'host', 'port', 'username', 
                 'password', 'dbname', 'schema', 'filepath']
        widgets = {
            'nickname': forms.TextInput(attrs={'class': 'form-control'}),
            'dbtype': forms.Select(attrs={'class': 'form-control'}),
            'host': forms.TextInput(attrs={'class': 'form-control'}),
            'port': forms.NumberInput(attrs={'class': 'form-control'}),
            'username': forms.TextInput(attrs={'class': 'form-control'}),
            'password': forms.PasswordInput(attrs={'class': 'form-control'}),
            'dbname': forms.TextInput(attrs={'class': 'form-control'}),
            'schema': forms.TextInput(attrs={'class': 'form-control'}),
            'filepath': forms.TextInput(attrs={'class': 'form-control'}),
        }

class ReportForm(forms.ModelForm):
    """Form for creating/editing reports."""
    class Meta:
        model = SavedReport
        fields = ['report_name', 'description', 'report_type', 'connection', 
                 'source_table', 'is_public', 'is_scheduled']
        widgets = {
            'report_name': forms.TextInput(attrs={'class': 'form-control'}),
            'description': forms.Textarea(attrs={'class': 'form-control', 'rows': 3}),
            'report_type': forms.Select(attrs={'class': 'form-control'}),
            'connection': forms.Select(attrs={'class': 'form-control'}),
            'source_table': forms.TextInput(attrs={'class': 'form-control'}),
            'is_public': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'is_scheduled': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        }

class DashboardForm(forms.ModelForm):
    """Form for creating/editing dashboards."""
    class Meta:
        model = Dashboard
        fields = ['title', 'description', 'theme', 'is_public', 
                 'is_auto_refresh', 'refresh_interval']
        widgets = {
            'title': forms.TextInput(attrs={'class': 'form-control'}),
            'description': forms.Textarea(attrs={'class': 'form-control', 'rows': 3}),
            'theme': forms.Select(attrs={'class': 'form-control'}),
            'is_public': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'is_auto_refresh': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'refresh_interval': forms.NumberInput(attrs={'class': 'form-control'}),
        }