"""URL routing for HerbLens Agent Runtime API endpoints."""

from django.urls import path

from agent_runtime.views import chat_stream_view, session_detail_view

urlpatterns = [
    path("chat/stream/", chat_stream_view, name="chat-stream"),
    path("sessions/<slug:session_id>/", session_detail_view, name="session-detail"),
]
