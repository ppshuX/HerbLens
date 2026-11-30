"""URL routing for HerbLens Agent Runtime API endpoints."""

from django.urls import path

from agent_runtime.views import chat_stream_view, create_session_view, session_detail_view

urlpatterns = [
    path("sessions/", create_session_view, name="session-create"),
    path("sessions/<slug:session_id>/", session_detail_view, name="session-detail"),
    path("chat/stream/", chat_stream_view, name="chat-stream"),
]
