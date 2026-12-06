"""
WebSocket URL routing for the core app.
"""

from django.urls import re_path

from .consumers import AlertConsumer, IncidentConsumer


websocket_urlpatterns = [
    re_path(r'^ws/alerts/$', AlertConsumer.as_asgi()),
    re_path(r'^ws/incidents/$', IncidentConsumer.as_asgi()),
]