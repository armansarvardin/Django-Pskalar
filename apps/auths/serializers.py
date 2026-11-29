from rest_framework import serializers

from apps.auths.models import ClubUser


class RegisterSerializer(serializers.ModelSerializer):
    class Meta:
        model = ClubUser
        