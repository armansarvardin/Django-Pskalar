from rest_framework import serializers

from apps.maintenance.models import MaintenanceProfile, MaintenanceTicket


class MaintenanceProfileSerializer(serializers.ModelSerializer):
    class Meta:
        model = MaintenanceProfile
        fields = ['id', 'user', 'preferred_language', 'created_at', 'updated_at']
        read_only_fields = ['id', 'user', 'created_at', 'updated_at']


class MaintenanceTicketSerializer(serializers.ModelSerializer):
    status_display = serializers.SerializerMethodField()
    priority_display = serializers.SerializerMethodField()

    class Meta:
        model = MaintenanceTicket
        fields = [
            'id',
            'console',
            'reported_by',
            'assigned_to',
            'title',
            'description',
            'status',
            'status_display',
            'priority',
            'priority_display',
            'resolution_notes',
            'translations',
            'last_reminder_sent_at',
            'created_at',
            'updated_at',
        ]
        read_only_fields = [
            'id',
            'reported_by',
            'last_reminder_sent_at',
            'created_at',
            'updated_at',
        ]

    def validate_translations(
        self,
        translations: object,
    ) -> dict[str, dict[str, str]]:
        if not isinstance(translations, dict):
            raise serializers.ValidationError(
                'Translations must be an object with language codes as keys.'
            )

        supported_languages = {'ru', 'kk'}
        translatable_fields = {'title', 'description', 'resolution_notes'}
        if set(translations) - supported_languages:
            raise serializers.ValidationError(
                'Only Russian (ru) and Kazakh (kk) translations are supported.'
            )

        for language, translated_fields in translations.items():
            if not isinstance(translated_fields, dict):
                raise serializers.ValidationError(
                    f'Translations for {language} must be an object.'
                )
            if set(translated_fields) - translatable_fields:
                raise serializers.ValidationError(
                    f'Unsupported translated fields for {language}.'
                )
            if any(
                not isinstance(text, str)
                for text in translated_fields.values()
            ):
                raise serializers.ValidationError(
                    f'Every translated value for {language} must be text.'
                )
        return translations

    def validate(self, attrs: dict[str, object]) -> dict[str, object]:
        if self.instance is None:
            required_fields = ['title', 'description']
        else:
            required_fields = [
                field
                for field in ('title', 'description', 'resolution_notes')
                if field in attrs
            ]

        if attrs.get('resolution_notes'):
            required_fields.append('resolution_notes')

        translations = attrs.get(
            'translations',
            self.instance.translations if self.instance else {},
        )
        missing_translations = []
        for language in ('ru', 'kk'):
            translated_text = (
                translations.get(language, {})
                if isinstance(translations, dict)
                else {}
            )
            for field in required_fields:
                translated_value = (
                    translated_text.get(field)
                    if isinstance(translated_text, dict)
                    else None
                )
                if (
                    not isinstance(translated_value, str)
                    or not translated_value.strip()
                ):
                    missing_translations.append(f'{language}.{field}')

        if missing_translations:
            raise serializers.ValidationError({
                'translations': (
                    'Provide all required translations: '
                    + ', '.join(missing_translations)
                ),
            })
        return attrs

    def to_representation(self, instance: MaintenanceTicket) -> dict[str, object]:
        data = super().to_representation(instance)
        language = self._get_language()
        translated_text = instance.translations.get(language, {})

        for field in ('title', 'description', 'resolution_notes'):
            if translated_text.get(field):
                data[field] = translated_text[field]

        return data

    def get_status_display(self, instance: MaintenanceTicket) -> str:
        labels = {
            'en': {
                MaintenanceTicket.Status.OPEN: 'Open',
                MaintenanceTicket.Status.IN_PROGRESS: 'In progress',
                MaintenanceTicket.Status.COMPLETED: 'Completed',
                MaintenanceTicket.Status.CANCELED: 'Canceled',
            },
            'ru': {
                MaintenanceTicket.Status.OPEN: 'Открыта',
                MaintenanceTicket.Status.IN_PROGRESS: 'В работе',
                MaintenanceTicket.Status.COMPLETED: 'Завершена',
                MaintenanceTicket.Status.CANCELED: 'Отменена',
            },
            'kk': {
                MaintenanceTicket.Status.OPEN: 'Ашық',
                MaintenanceTicket.Status.IN_PROGRESS: 'Орындалуда',
                MaintenanceTicket.Status.COMPLETED: 'Аяқталды',
                MaintenanceTicket.Status.CANCELED: 'Бас тартылды',
            },
        }
        return labels.get(self._get_language(), labels['en'])[instance.status]

    def get_priority_display(self, instance: MaintenanceTicket) -> str:
        labels = {
            'en': {
                MaintenanceTicket.Priority.LOW: 'Low',
                MaintenanceTicket.Priority.NORMAL: 'Normal',
                MaintenanceTicket.Priority.HIGH: 'High',
                MaintenanceTicket.Priority.URGENT: 'Urgent',
            },
            'ru': {
                MaintenanceTicket.Priority.LOW: 'Низкий',
                MaintenanceTicket.Priority.NORMAL: 'Обычный',
                MaintenanceTicket.Priority.HIGH: 'Высокий',
                MaintenanceTicket.Priority.URGENT: 'Срочный',
            },
            'kk': {
                MaintenanceTicket.Priority.LOW: 'Төмен',
                MaintenanceTicket.Priority.NORMAL: 'Қалыпты',
                MaintenanceTicket.Priority.HIGH: 'Жоғары',
                MaintenanceTicket.Priority.URGENT: 'Шұғыл',
            },
        }
        return labels.get(self._get_language(), labels['en'])[instance.priority]

    def _get_language(self) -> str:
        request = self.context.get('request')
        language = getattr(request, 'LANGUAGE_CODE', 'en')
        return language.split('-', maxsplit=1)[0]
