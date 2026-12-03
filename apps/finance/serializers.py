from rest_framework import serializers

from apps.finance.models import Payment


class PaymentSerializer(serializers.ModelSerializer):
    class Meta:
        model = Payment
        fields = [
            'id', 'rental', 'shift', 'method', 'amount', 'commission_amount',
            'status', 'external_ref', 'paid_at',
            'created_at', 'updated_at',
        ]
        read_only_fields = ['id', 'created_at', 'updated_at']
