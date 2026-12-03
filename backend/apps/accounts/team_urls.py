"""Team and whitelist URL routes."""

from django.urls import path

from apps.accounts.views import (
    SupervisorListView,
    TeamMembershipDetailView,
    TeamMembershipListCreateView,
)

urlpatterns = [
    path("memberships/", TeamMembershipListCreateView.as_view(), name="team-memberships"),
    path(
        "memberships/<uuid:membership_id>/",
        TeamMembershipDetailView.as_view(),
        name="team-membership-detail",
    ),
    path("supervisors/", SupervisorListView.as_view(), name="team-supervisors"),
]
