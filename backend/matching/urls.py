from django.urls import path

from . import views

urlpatterns = [
    path("requirements/", views.RequirementListCreateView.as_view(), name="requirement-list"),
    path("requirements/<int:pk>/", views.RequirementDetailView.as_view(), name="requirement-detail"),
    path("requirements/<int:pk>/matches/", views.RequirementMatchesView.as_view(), name="requirement-matches"),
]
