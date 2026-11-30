from django.urls import path

from qe import views

urlpatterns = [
    path("status/", views.status_view),
    path("traces/", views.traces_view),
    path("traces/<str:trace_id>/", views.trace_detail_view),
    path("traces/<str:trace_id>/diagnosis-preview/", views.diagnosis_preview_view),
    path("traces/<str:trace_id>/diagnose/", views.diagnose_view),
    path("traces/<str:trace_id>/findings/", views.manual_finding_view),
    path("findings/", views.findings_view),
    path("findings/<str:finding_id>/", views.finding_detail_view),
    path("findings/<str:finding_id>/review/", views.finding_review_view),
    path("findings/<str:finding_id>/resolve/", views.finding_resolve_view),
    path("findings/<str:finding_id>/draft/", views.finding_draft_view),
    path("dataset/", views.dataset_view),
    path("dataset/cases/<str:case_id>/approve/", views.case_approve_view),
    path("drafts/", views.drafts_view),
    path("drafts/<str:draft_id>/", views.draft_detail_view),
    path("drafts/<str:draft_id>/promote/", views.draft_promote_view),
    path("runs/", views.runs_view),
    path("runs/compare/", views.runs_compare_view),
    path("runs/<str:run_id>/", views.run_detail_view),
    path("runs/<str:run_id>/baseline/", views.run_baseline_view),
]
