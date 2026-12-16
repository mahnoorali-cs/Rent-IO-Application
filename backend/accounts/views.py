from drf_spectacular.utils import extend_schema
from rest_framework import generics, status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.views import TokenRefreshView

from . import services
from .models import NotificationSettings, OtpChannel, OtpPurpose, UserDevice
from .serializers import (
    AuthTokensSerializer, AvatarSerializer, ChangeEmailSerializer, ChangePhoneSerializer, CodeSentSerializer,
    DeviceSerializer, NotificationSettingsSerializer, RefreshTokenSerializer, SendCodeSerializer, SignupSerializer,
    UserSerializer, VerifyCodeSerializer, VerifyEmailSerializer, VerifyPhoneSerializer,
)


def client_ip(request) -> str | None:
    # REMOTE_ADDR only. Behind nginx, set DRF's NUM_PROXIES and read X-Forwarded-For there instead.
    return request.META.get("REMOTE_ADDR")


def code_sent(channel: str, destination: str, purpose: str) -> Response:
    data = CodeSentSerializer.build(channel=channel, destination=destination, purpose=purpose)
    return Response(data, status=status.HTTP_202_ACCEPTED)


def tokens_response(result: services.LoginResult, request) -> Response:
    body = {"access": result.access, "refresh": result.refresh, "is_new_user": result.is_new_user,
            "user": UserSerializer(result.user, context={"request": request}).data}
    return Response(body)


# ---------------------------------------------------------------- auth (public)

class SignupView(APIView):
    permission_classes = [AllowAny]
    throttle_scope = "otp_send"

    @extend_schema(tags=["Auth"], request=SignupSerializer, responses={202: CodeSentSerializer},
                   summary="Sign up: create the account and text a code to the phone")
    def post(self, request):
        data = SignupSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        services.signup(**data.validated_data, ip=client_ip(request))
        return code_sent(OtpChannel.PHONE, data.validated_data["phone"], OtpPurpose.SIGNUP)


class SendCodeView(APIView):
    permission_classes = [AllowAny]
    throttle_scope = "otp_send"

    @extend_schema(tags=["Auth"], request=SendCodeSerializer, responses={202: CodeSentSerializer},
                   summary="Log in: send a code (also Resend code). Same reply whether or not the account exists")
    def post(self, request):
        data = SendCodeSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        services.send_code(destination=data.validated_data["destination"], purpose=data.validated_data["purpose"],
                           ip=client_ip(request))
        return code_sent(**data.validated_data)


class VerifyCodeView(APIView):
    permission_classes = [AllowAny]
    throttle_scope = "otp_verify"

    @extend_schema(tags=["Auth"], request=VerifyCodeSerializer, responses={200: AuthTokensSerializer},
                   summary="Enter code: check it and get access + refresh tokens")
    def post(self, request):
        data = VerifyCodeSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        return tokens_response(services.verify_login(**data.validated_data), request)


class RefreshView(TokenRefreshView):
    """New access token (and a new refresh token; the old one stops working)."""

    @extend_schema(tags=["Auth"], summary="Refresh the access token")
    def post(self, request, *args, **kwargs):
        return super().post(request, *args, **kwargs)


class LogoutView(APIView):
    @extend_schema(tags=["Auth"], request=RefreshTokenSerializer, responses={204: None},
                   summary="Log out: the refresh token stops working")
    def post(self, request):
        data = RefreshTokenSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        services.logout(request.user, data.validated_data["refresh"])
        return Response(status=status.HTTP_204_NO_CONTENT)


# ---------------------------------------------------------------- profile (/me)

@extend_schema(tags=["Profile"])
class MeView(generics.RetrieveUpdateAPIView):
    serializer_class = UserSerializer
    http_method_names = ["get", "patch", "options"]

    def get_object(self):
        return self.request.user


class AvatarView(APIView):
    @extend_schema(tags=["Profile"], request={"multipart/form-data": AvatarSerializer}, responses={200: UserSerializer},
                   summary="Change picture")
    def put(self, request):
        data = AvatarSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        user = services.set_avatar(request.user, data.validated_data["file"])
        return Response(UserSerializer(user, context={"request": request}).data)

    @extend_schema(tags=["Profile"], responses={204: None}, summary="Remove picture")
    def delete(self, request):
        services.remove_avatar(request.user)
        return Response(status=status.HTTP_204_NO_CONTENT)


class _ContactChangeView(APIView):
    throttle_scope = "otp_send"
    channel: str
    serializer_class: type

    def post(self, request):
        data = self.serializer_class(data=request.data)
        data.is_valid(raise_exception=True)
        value = next(iter(data.validated_data.values()))
        services.start_contact_change(request.user, channel=self.channel, value=value, ip=client_ip(request))
        purpose = OtpPurpose.CHANGE_PHONE if self.channel == OtpChannel.PHONE else OtpPurpose.CHANGE_EMAIL
        return code_sent(self.channel, value, purpose)


class _ContactVerifyView(APIView):
    throttle_scope = "otp_verify"
    channel: str
    serializer_class: type

    def post(self, request):
        data = self.serializer_class(data=request.data)
        data.is_valid(raise_exception=True)
        field = "phone" if self.channel == OtpChannel.PHONE else "email"
        user = services.confirm_contact_change(request.user, channel=self.channel,
                                               value=data.validated_data[field], code=data.validated_data["code"])
        return Response(UserSerializer(user, context={"request": request}).data)


@extend_schema(tags=["Profile"], request=ChangePhoneSerializer, responses={202: CodeSentSerializer},
               summary="Change phone: send a code to the new number")
class ChangePhoneView(_ContactChangeView):
    channel, serializer_class = OtpChannel.PHONE, ChangePhoneSerializer


@extend_schema(tags=["Profile"], request=VerifyPhoneSerializer, responses={200: UserSerializer},
               summary="Change phone: enter the code")
class VerifyPhoneView(_ContactVerifyView):
    channel, serializer_class = OtpChannel.PHONE, VerifyPhoneSerializer


@extend_schema(tags=["Profile"], request=ChangeEmailSerializer, responses={202: CodeSentSerializer},
               summary="Change email: send a code to the new address")
class ChangeEmailView(_ContactChangeView):
    channel, serializer_class = OtpChannel.EMAIL, ChangeEmailSerializer


@extend_schema(tags=["Profile"], request=VerifyEmailSerializer, responses={200: UserSerializer},
               summary="Change email: enter the code")
class VerifyEmailView(_ContactVerifyView):
    channel, serializer_class = OtpChannel.EMAIL, VerifyEmailSerializer


@extend_schema(tags=["Profile"])
class NotificationSettingsView(generics.RetrieveUpdateAPIView):
    serializer_class = NotificationSettingsSerializer
    http_method_names = ["get", "patch", "options"]

    def get_object(self):
        return NotificationSettings.objects.get_or_create(user=self.request.user)[0]


# ---------------------------------------------------------------- push devices

class DeviceView(APIView):
    @extend_schema(tags=["Profile"], request=DeviceSerializer, responses={200: DeviceSerializer},
                   summary="Register this phone for push notifications")
    def post(self, request):
        data = DeviceSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        device, _ = UserDevice.objects.update_or_create(
            push_token=data.validated_data["push_token"],
            defaults={"user": request.user, "platform": data.validated_data["platform"]},
        )
        return Response(DeviceSerializer(device).data)


class DeviceDeleteView(APIView):
    @extend_schema(tags=["Profile"], responses={204: None}, summary="Stop push to this phone (on log out)")
    def delete(self, request, push_token: str):
        UserDevice.objects.filter(user=request.user, push_token=push_token).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
