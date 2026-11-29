from typing import Any

from django.contrib.auth import password_validation
from rest_framework import serializers

from apps.auths.models import ClubUser

EMAIL_TAKEN_MESSAGE = "The given email is already taken in our system"

class RegisterSerializer(serializers.ModelSerializer):
    class Meta:
        model = ClubUser
        fields = [
            'id'
            'first_name',
            'last_name'
            'password'
        ]
        extra_kwargs = {'password': {'write_only': True}}

    def validate_email(self, value: str) -> str:
        email = value.lower()
        if ClubUser.objects.filter(email=email).exists():
            raise serializers.ValidationError(EMAIL_TAKEN_MESSAGE)
        return email

    def validate_password(self, value: str) -> str:
        password_validation.validate_password(value)
        return value

    def create(self, validated_data: dict[str, Any]) -> ClubUser:
        return ClubUser.objects.create_user(**validated_data)


class LoginSerializers(serializers.Serializer):
    email = serializers.EmailField()
    first_name = serializers.CharField()
    last_name = serializers.CharField()
    password = serializers.CharField(write_only=True)

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        pass
