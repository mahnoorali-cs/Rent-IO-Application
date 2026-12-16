from django.urls import path

from . import views

urlpatterns = [
    # visits
    path("properties/<uuid:public_id>/visit-requests/", views.VisitRequestCreateView.as_view(), name="visit-create"),
    path("me/visit-requests/", views.MyVisitRequestListView.as_view(), name="my-visits"),
    path("me/properties/<uuid:public_id>/visit-requests/", views.PropertyVisitRequestListView.as_view(),
         name="property-visits"),
    path("visit-requests/<int:pk>/schedule/", views.VisitScheduleView.as_view(), name="visit-schedule"),
    path("visit-requests/<int:pk>/decline/", views.VisitDeclineView.as_view(), name="visit-decline"),
    path("visit-requests/<int:pk>/cancel/", views.VisitCancelView.as_view(), name="visit-cancel"),
    # tenancies
    path("me/properties/<uuid:public_id>/tenant-candidates/", views.TenantCandidatesView.as_view(),
         name="tenant-candidates"),
    path("me/properties/<uuid:public_id>/tenancies/", views.TenancyCreateView.as_view(), name="tenancy-create"),
    path("me/tenancies/", views.MyTenancyListView.as_view(), name="my-tenancies"),
    path("tenancies/<int:pk>/", views.TenancyDetailView.as_view(), name="tenancy-detail"),
    path("tenancies/<int:pk>/end/", views.TenancyEndView.as_view(), name="tenancy-end"),
    # rent record
    path("installments/<int:pk>/payments/", views.RentPaymentCreateView.as_view(), name="rent-payment-create"),
    path("installments/<int:pk>/remind/", views.RentReminderView.as_view(), name="rent-remind"),
    path("rent-payments/<int:pk>/confirm/", views.RentPaymentConfirmView.as_view(), name="rent-payment-confirm"),
    path("rent-payments/<int:pk>/reject/", views.RentPaymentRejectView.as_view(), name="rent-payment-reject"),
    path("rent-payments/<int:pk>/receipt/", views.RentReceiptView.as_view(), name="rent-payment-receipt"),
]
