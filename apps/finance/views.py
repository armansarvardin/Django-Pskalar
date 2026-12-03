from rest_framework import viewsets, permissions

from apps.finance.models import Payment
from apps.finance.serializers import PaymentSerializer


class PaymentViewSet(viewsets.ModelViewSet):
    queryset = Payment.objects.filter(deleted_at__isnull=True)
    serializer_class = PaymentSerializer
    permission_classes = [permissions.IsAuthenticated]
