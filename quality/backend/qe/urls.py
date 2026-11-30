from django.urls import path

from qe import views

urlpatterns = [
    path("status/", views.status_view),
    path("traces/", views.traces_view),
    path("traces/<str:trace_id>/", views.trace_detail_view),
    path("dataset/", views.dataset_view),
    path("runs/", views.runs_view),
    path("runs/compare/", views.runs_compare_view),
    path("runs/<str:run_id>/", views.run_detail_view),
    path("runs/<str:run_id>/baseline/", views.run_baseline_view),
]
