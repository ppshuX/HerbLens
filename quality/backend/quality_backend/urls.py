from django.urls import include, path

urlpatterns = [
    path("quality-api/", include("qe.urls")),
]
