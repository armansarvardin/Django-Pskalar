from typing import Any

from django.contrib.auth import password_validation
from rest_framework import serializers

from apps.auths.models import ClubUser

EMAIL_TAKEN_MESSAGE = "The given email is already taken in our system"
INVALID_CREDENTIALS_ERROR = "Credentials for the user are wrong"


class RegisterSerializer(serializers.ModelSerializer):
    class Meta:
        model = ClubUser
        fields = [
            'id',
            'email',
            'first_name',
            'last_name',
            'password',
        ]
        read_only_fields = ('id',)
        extra_kwargs = {
            'password': {'write_only': True},
            'first_name': {'required': True},
            'last_name': {'required': True},
        }

    def validate_email(self, value: str) -> str:
        email = value.lower()
        if ClubUser.objects.filter(email=email).exists():
            raise serializers.ValidationError(EMAIL_TAKEN_MESSAGE)
        return email

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        password_validation.validate_password(attrs['password'], ClubUser(**{
            key: value for key, value in attrs.items() if key != 'password'
        }))
        return attrs

    def create(self, validated_data: dict[str, Any]) -> ClubUser:
        return ClubUser.objects.create_user(**validated_data)


class LoginSerializer(serializers.Serializer):
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True)

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        user = ClubUser.objects.filter(email=attrs['email'].lower()).first()
        if (
            user is None
            or not user.is_active
            or user.deleted_at is not None
            or not user.check_password(attrs['password'])
        ):
            raise serializers.ValidationError(INVALID_CREDENTIALS_ERROR)
        attrs['user'] = user
        return attrs


class UserSerializer(serializers.ModelSerializer):
    class Meta:
        model = ClubUser
        fields = ['id', 'email', 'first_name', 'last_name', 'phone_number', 'address', 'role', 'preferred_language']
        read_only_fields = ('id', 'email', 'role')
