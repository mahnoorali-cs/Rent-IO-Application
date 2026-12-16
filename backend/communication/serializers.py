from rest_framework import serializers

from listings.models import Property
from listings.serializers import listing_title

from .models import Conversation, Message, Notification

RENT_TYPES = {"cash_payment_to_confirm", "payment_confirmed", "payment_rejected", "rent_reminder"}
OWNER_LISTING_TYPES = {"listing_approved", "listing_rejected", "boost_expiring"}


def initials(name: str) -> str:
    return "".join(part[0] for part in name.split()[:2]).upper()


# ================================================================ chat

class ConversationSerializer(serializers.ModelSerializer):
    """Chats list row and Chat header. Needs services.conversations_for annotations."""

    other_party = serializers.SerializerMethodField()
    property = serializers.SerializerMethodField()
    last_message = serializers.SerializerMethodField()
    unread_count = serializers.IntegerField()

    class Meta:
        model = Conversation
        fields = ["id", "other_party", "property", "last_message", "unread_count"]

    def _me(self):
        return self.context["request"].user

    def get_other_party(self, c) -> dict:
        i_am_landlord = self._me().pk == c.landlord_id
        other = c.customer if i_am_landlord else c.landlord
        role = ("tenant" if c.customer_is_tenant else "customer") if i_am_landlord else "landlord"
        return {"public_id": other.public_id, "full_name": other.full_name, "initials": initials(other.full_name),
                "role": role}

    def get_property(self, c) -> dict:
        p = c.property
        return {"public_id": p.public_id, "title": listing_title(p), "area": p.area.name if p.area_id else None,
                "monthly_rent": p.monthly_rent, "phone_visible": p.show_phone}

    def get_last_message(self, c) -> dict | None:
        if c.last_body is None:
            return None
        return {"body": c.last_body, "created_at": c.last_created_at, "is_mine": c.last_sender_id == self._me().pk}


class StartConversationSerializer(serializers.Serializer):
    property_id = serializers.SlugRelatedField(slug_field="public_id", queryset=Property.objects.all(),
                                               help_text="The listing's public_id")


class MessageSerializer(serializers.ModelSerializer):
    is_mine = serializers.SerializerMethodField()

    class Meta:
        model = Message
        fields = ["id", "body", "created_at", "is_mine"]

    def get_is_mine(self, m) -> bool:
        return m.sender_id == self.context["request"].user.pk


class MessageCreateSerializer(serializers.Serializer):
    body = serializers.CharField(max_length=4000, trim_whitespace=True)


# ================================================================ notifications

class NotificationSerializer(serializers.ModelSerializer):
    is_read = serializers.SerializerMethodField()
    actor = serializers.SerializerMethodField()
    target = serializers.SerializerMethodField()

    class Meta:
        model = Notification
        fields = ["id", "type", "title", "body", "created_at", "is_read", "actor", "target"]

    def get_is_read(self, n) -> bool:
        return n.read_at is not None

    def get_actor(self, n) -> dict | None:
        return {"public_id": n.actor.public_id, "full_name": n.actor.full_name} if n.actor else None

    def get_target(self, n) -> dict:
        """Which screen the app opens when the notification is tapped."""
        prop_id = str(n.property.public_id) if n.property else None
        if n.type == "new_message":
            return {"screen": "chat", "conversation_id": n.conversation_id}
        if n.type in RENT_TYPES and n.rent_installment:
            return {"screen": "rent_record", "tenancy_id": n.rent_installment.tenancy_id,
                    "installment_id": n.rent_installment_id}
        if n.type.startswith("visit_") and n.visit_request:
            owner = n.visit_request.property.owner_id == n.user_id
            return {"screen": "visit_requests" if owner else "my_visits", "visit_request_id": n.visit_request_id,
                    "property_id": str(n.visit_request.property.public_id)}
        if n.type == "tenancy_started":
            return {"screen": "rented_by_me", "property_id": prop_id}
        if n.type in OWNER_LISTING_TYPES:
            return {"screen": "my_property", "property_id": prop_id}
        return {"screen": "property_details", "property_id": prop_id}
