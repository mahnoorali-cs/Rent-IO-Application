from django.urls import path

from . import views

urlpatterns = [
    path("pricing-plans/", views.PricingPlanListView.as_view(), name="pricing-plans"),
    path("me/listing-fee/", views.ListingFeeView.as_view(), name="listing-fee"),
    path("me/properties/<uuid:public_id>/submit/", views.SubmitView.as_view(), name="property-submit"),
    path("me/properties/<uuid:public_id>/boosts/", views.BoostView.as_view(), name="property-boost"),
    path("payments/<uuid:public_id>/", views.PaymentDetailView.as_view(), name="payment-detail"),
    path("payments/webhooks/<slug:gateway>/", views.WebhookView.as_view(), name="payment-webhook"),
    # Test gateway checkout page: answers 404 unless DJANGO_DEBUG=True.
    path("payments/test-gateway/<uuid:public_id>/", views.TestGatewayPageView.as_view(), name="test-gateway-page"),
]
