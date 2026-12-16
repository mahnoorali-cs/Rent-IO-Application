from django.urls import path

from . import views

urlpatterns = [
    # auth
    path("auth/signup/", views.SignupView.as_view(), name="auth-signup"),
    path("auth/otp/send/", views.SendCodeView.as_view(), name="auth-otp-send"),
    path("auth/otp/verify/", views.VerifyCodeView.as_view(), name="auth-otp-verify"),
    path("auth/token/refresh/", views.RefreshView.as_view(), name="auth-token-refresh"),
    path("auth/logout/", views.LogoutView.as_view(), name="auth-logout"),
    # profile
    path("me/", views.MeView.as_view(), name="me"),
    path("me/avatar/", views.AvatarView.as_view(), name="me-avatar"),
    path("me/phone/change/", views.ChangePhoneView.as_view(), name="me-phone-change"),
    path("me/phone/verify/", views.VerifyPhoneView.as_view(), name="me-phone-verify"),
    path("me/email/change/", views.ChangeEmailView.as_view(), name="me-email-change"),
    path("me/email/verify/", views.VerifyEmailView.as_view(), name="me-email-verify"),
    path("me/notification-settings/", views.NotificationSettingsView.as_view(), name="me-notification-settings"),
    path("me/devices/", views.DeviceView.as_view(), name="me-devices"),
    path("me/devices/<str:push_token>/", views.DeviceDeleteView.as_view(), name="me-device-delete"),
]
