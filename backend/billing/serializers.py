from datetime import datetime

from rest_framework import serializers

from .models import Payment, PaymentMethod, PricingPlan


class PricingPlanSerializer(serializers.ModelSerializer):
    class Meta:
        model = PricingPlan
        fields = ["code", "kind", "name", "price", "duration_days", "shown_in_suggestions"]


class ListingFeeSerializer(serializers.Serializer):
    free_listing_available = serializers.BooleanField()
    amount = serializers.DecimalField(max_digits=12, decimal_places=2)


class SubmitSerializer(serializers.Serializer):
    payment_method = serializers.ChoiceField(choices=PaymentMethod.choices, required=False, allow_null=True,
                                             help_text="Leave out when the listing is free")


class BoostSerializer(serializers.Serializer):
    plan_code = serializers.SlugField(help_text="boost_7d, boost_15d or boost_30d")
    payment_method = serializers.ChoiceField(choices=PaymentMethod.choices)


class CheckoutSerializer(serializers.Serializer):
    type = serializers.ChoiceField(choices=["redirect"])
    url = serializers.URLField()


class PaymentSerializer(serializers.ModelSerializer):
    property_id = serializers.UUIDField(source="property.public_id")
    plan_code = serializers.CharField(source="pricing_plan.code")
    listing_status = serializers.CharField(source="property.status")
    boost_ends_at = serializers.SerializerMethodField()

    class Meta:
        model = Payment
        fields = ["public_id", "plan_kind", "plan_code", "amount", "currency", "method", "status", "property_id",
                  "listing_status", "boost_ends_at", "paid_at", "created_at"]

    def get_boost_ends_at(self, payment) -> datetime | None:
        boost = getattr(payment, "boost", None) if payment.plan_kind == "boost" else None
        return boost.ends_at if boost else None


class PaymentWithCheckoutSerializer(PaymentSerializer):
    checkout = CheckoutSerializer()

    class Meta(PaymentSerializer.Meta):
        fields = PaymentSerializer.Meta.fields + ["checkout"]


class SubmitResultSerializer(serializers.Serializer):
    status = serializers.CharField(help_text="pending_review (free or already paid) or pending_payment")
    payment = PaymentWithCheckoutSerializer(allow_null=True)
