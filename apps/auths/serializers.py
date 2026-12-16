from typing import Any

from django.contrib.auth import password_validation
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, transaction
from django.utils.translation import gettext_lazy as _
from rest_framework import serializers
from rest_framework.exceptions import AuthenticationFailed, PermissionDenied

from apps.auths import verification
from apps.auths.models import ClubUser

EMAIL_TAKEN_MESSAGE = _("The given email is already taken in our system")
INVALID_CREDENTIALS_ERROR = _("Credentials for the user are wrong")
WRONG_PASSWORD_ERROR = _("The current password is wrong")
SAME_PASSWORD_ERROR = _("The new password must differ from the current one")
EMAIL_NOT_VERIFIED_ERROR = _("Email is not verified")
INVALID_CODE_ERROR = _("The verification code is invalid or has expired")


class RegisterSerializer(serializers.ModelSerializer):
    class Meta:
        model = ClubUser
        fields = [
            'id',
            'email',
            'first_name',
            'last_name',
            'phone_number',
            'address',
            'preferred_language',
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
        profile = {
            key: value for key, value in attrs.items() if key != 'password'
        }
        password_validation.validate_password(
            attrs['password'], ClubUser(**profile),
        )
        return attrs

    def create(self, validated_data: dict[str, Any]) -> ClubUser:
        # Two requests with the same email can both pass validate_email;
        # the unique index stops the second one.
        try:
            with transaction.atomic():
                # New sign-ups must confirm their email; the model default
                # (True) keeps existing and admin-made users verified.
                return ClubUser.objects.create_user(
                    **validated_data, is_email_verified=False,
                )
        except IntegrityError as error:
            raise serializers.ValidationError(
                {'email': [EMAIL_TAKEN_MESSAGE]},
            ) from error


class LoginSerializer(serializers.Serializer):
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True)

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        email: str = attrs['email'].lower()
        user = ClubUser.objects.filter(email=email).first()
        if user is None:
            # Hash anyway so an unknown email takes as long as a wrong
            # password.
            ClubUser().set_password(attrs['password'])
            raise AuthenticationFailed(INVALID_CREDENTIALS_ERROR)
        if (
            not user.check_password(attrs['password'])
            or not user.is_active
            or user.deleted_at is not None
        ):
            raise AuthenticationFailed(INVALID_CREDENTIALS_ERROR)
        if not user.is_email_verified:
            raise PermissionDenied(EMAIL_NOT_VERIFIED_ERROR)
        attrs['user'] = user
        return attrs


class LogoutSerializer(serializers.Serializer):
    refresh = serializers.CharField()


class CurrentPasswordSerializer(serializers.Serializer):
    """Confirms a sensitive action with the user's current password."""

    password = serializers.CharField(write_only=True)

    def validate_password(self, value: str) -> str:
        if not self.context['request'].user.check_password(value):
            raise serializers.ValidationError(WRONG_PASSWORD_ERROR)
        return value


class PasswordChangeSerializer(serializers.Serializer):
    old_password = serializers.CharField(write_only=True)
    new_password = serializers.CharField(write_only=True)

    def validate_old_password(self, value: str) -> str:
        if not self.context['request'].user.check_password(value):
            raise serializers.ValidationError(WRONG_PASSWORD_ERROR)
        return value

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        if attrs['old_password'] == attrs['new_password']:
            raise serializers.ValidationError(
                {'new_password': [SAME_PASSWORD_ERROR]},
            )
        try:
            password_validation.validate_password(
                attrs['new_password'], self.context['request'].user,
            )
        except DjangoValidationError as error:
            raise serializers.ValidationError(
                {'new_password': list(error.messages)},
            ) from error
        return attrs

    def save(self, **kwargs: Any) -> ClubUser:
        user: ClubUser = self.context['request'].user
        user.set_password(self.validated_data['new_password'])
        user.save(update_fields=['password', 'updated_at'])
        return user


class UserSerializer(serializers.ModelSerializer):
    """Read serializer: what the API returns about a user."""

    class Meta:
        model = ClubUser
        fields = [
            'id',
            'email',
            'first_name',
            'last_name',
            'phone_number',
            'address',
            'role',
            'preferred_language',
            'is_email_verified',
        ]
        read_only_fields = fields


class UserUpdateSerializer(serializers.ModelSerializer):
    """Write serializer for PATCH /me: only the fields a user may change."""

    class Meta:
        model = ClubUser
        fields = [
            'first_name',
            'last_name',
            'phone_number',
            'address',
            'preferred_language',
        ]


class VerifyEmailSerializer(serializers.Serializer):
    email = serializers.EmailField()
    code = serializers.CharField(
        min_length=verification.CODE_LENGTH,
        max_length=verification.CODE_LENGTH,
    )

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        user = ClubUser.objects.awaiting_verification().filter(
            email=attrs['email'].lower(),
        ).first()
        if user is None or not verification.check_code(user.pk, attrs['code']):
            raise serializers.ValidationError({'code': [INVALID_CODE_ERROR]})
        attrs['user'] = user
        return attrs

    def save(self, **kwargs: Any) -> ClubUser:
        user: ClubUser = self.validated_data['user']
        user.is_email_verified = True
        user.save(update_fields=['is_email_verified', 'updated_at'])
        return user


class ResendCodeSerializer(serializers.Serializer):
    email = serializers.EmailField()
