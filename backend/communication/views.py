from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiParameter, extend_schema, inline_serializer
from rest_framework import generics, serializers, status
from rest_framework.response import Response
from rest_framework.views import APIView

from common.pagination import DefaultCursorPagination, PagePagination

from . import services
from .models import Conversation, Message, Notification
from .serializers import (ConversationSerializer, MessageCreateSerializer, MessageSerializer, NotificationSerializer,
                          StartConversationSerializer)

NEW_MESSAGES_LIMIT = 100


def my_conversation(request, pk) -> Conversation:
    return get_object_or_404(services.conversations_for(request.user), pk=pk)


class MessagePagination(DefaultCursorPagination):
    page_size = 30
    ordering = ("-created_at", "-id")


# ================================================================ chat

class ConversationListCreateView(generics.ListAPIView):
    serializer_class = ConversationSerializer
    pagination_class = PagePagination
    queryset = Conversation.objects.none()

    def get_queryset(self):
        return services.conversations_for(self.request.user)

    @extend_schema(tags=["Chat"], summary="Chats list (latest first, with unread counts)")
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

    @extend_schema(tags=["Chat"], request=StartConversationSerializer, responses={200: ConversationSerializer,
                   201: ConversationSerializer}, summary="Start (or reopen) a chat about a listing")
    def post(self, request):
        data = StartConversationSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        conversation, created = services.start_conversation(request.user, data.validated_data["property_id"])
        body = ConversationSerializer(my_conversation(request, conversation.pk), context={"request": request}).data
        return Response(body, status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)


class ConversationDetailView(APIView):
    @extend_schema(tags=["Chat"], responses=ConversationSerializer, summary="Chat header")
    def get(self, request, pk):
        return Response(ConversationSerializer(my_conversation(request, pk), context={"request": request}).data)


class MessageListCreateView(generics.ListAPIView):
    serializer_class = MessageSerializer
    pagination_class = MessagePagination
    queryset = Message.objects.none()

    def get_throttles(self):
        self.throttle_scope = "messages" if self.request.method == "POST" else None
        return super().get_throttles()

    def get_queryset(self):
        return my_conversation(self.request, self.kwargs["pk"]).messages.all()

    @extend_schema(tags=["Chat"], summary="Messages: newest first (scroll up with next), or new ones with ?after=",
                   parameters=[OpenApiParameter("after", int, description="Only messages newer than this id, oldest first")])
    def get(self, request, *args, **kwargs):
        after = request.query_params.get("after")
        if after is None:
            return super().get(request, *args, **kwargs)
        if not after.isdigit():
            raise serializers.ValidationError({"after": ["Must be a message id."]})
        newer = self.get_queryset().filter(id__gt=int(after)).order_by("created_at", "id")[:NEW_MESSAGES_LIMIT]
        return Response(MessageSerializer(newer, many=True, context={"request": request}).data)

    @extend_schema(tags=["Chat"], request=MessageCreateSerializer, responses={201: MessageSerializer},
                   summary="Send a message")
    def post(self, request, pk):
        conversation = my_conversation(request, pk)
        data = MessageCreateSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        message = services.send_message(conversation, request.user, data.validated_data["body"])
        return Response(MessageSerializer(message, context={"request": request}).data, status=status.HTTP_201_CREATED)


class ConversationReadView(APIView):
    @extend_schema(tags=["Chat"], request=None, responses={204: None},
                   summary="Mark as read (when the chat opens and on new messages)")
    def post(self, request, pk):
        services.mark_read(my_conversation(request, pk), request.user)
        return Response(status=status.HTTP_204_NO_CONTENT)


# ================================================================ notifications

@extend_schema(tags=["Notifications"], summary="Notifications, newest first")
class NotificationListView(generics.ListAPIView):
    serializer_class = NotificationSerializer
    queryset = Notification.objects.none()

    def get_queryset(self):
        return (Notification.objects.filter(user=self.request.user)
                .select_related("actor", "property", "visit_request__property", "rent_installment"))


class UnreadCountView(APIView):
    @extend_schema(tags=["Notifications"], responses=inline_serializer("UnreadCount", {"count": serializers.IntegerField()}),
                   summary="Bell badge")
    def get(self, request):
        return Response({"count": Notification.objects.filter(user=request.user, read_at__isnull=True).count()})


class NotificationReadView(APIView):
    @extend_schema(tags=["Notifications"], request=None, responses={204: None}, summary="Mark one as read (on tap)")
    def post(self, request, pk):
        services.mark_notification_read(request.user, pk)
        return Response(status=status.HTTP_204_NO_CONTENT)


class NotificationReadAllView(APIView):
    @extend_schema(tags=["Notifications"], request=None, responses={204: None}, summary="Mark all as read")
    def post(self, request):
        services.mark_all_read(request.user)
        return Response(status=status.HTTP_204_NO_CONTENT)
