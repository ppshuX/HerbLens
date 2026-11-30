from django.urls import path

from qe import views

urlpatterns = [
    path("status/", views.status_view),
    path("traces/", views.traces_view),
    path("traces/<str:trace_id>/", views.trace_detail_view),
]
