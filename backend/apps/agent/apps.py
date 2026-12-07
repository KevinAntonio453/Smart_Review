"""Configuración de la aplicación Django para el agente de ReviewIQ."""

from django.apps import AppConfig


class AgentConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'backend.apps.agent'
    verbose_name = 'Agente IA de ReviewIQ'
