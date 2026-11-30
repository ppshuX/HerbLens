"""URL routing for HerbLens Agent Runtime API endpoints."""

from django.urls import path

from agent_runtime.views import (
    account_preferences_view,
    auth_dev_login_view,
    auth_logout_view,
    auth_session_view,
    chat_stream_view,
    session_context_view,
    session_detail_view,
    sessions_collection_view,
    temporary_chat_stream_view,
)

urlpatterns = [
    path("auth/session/", auth_session_view, name="auth-session"),
    path("auth/dev-login/", auth_dev_login_view, name="auth-dev-login"),
    path("auth/logout/", auth_logout_view, name="auth-logout"),
    path("sessions/", sessions_collection_view, name="sessions-collection"),
    path("sessions/<slug:session_id>/", session_detail_view, name="session-detail"),
    path("sessions/<slug:session_id>/context/", session_context_view, name="session-context"),
    path("preferences/", account_preferences_view, name="account-preferences"),
    path("chat/stream/", chat_stream_view, name="chat-stream"),
    path("chat/temporary/stream/", temporary_chat_stream_view, name="temporary-chat-stream"),
]
