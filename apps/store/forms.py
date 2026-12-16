from typing import Any

from django.conf import settings
from django.forms import ModelForm
from django.utils.translation import gettext

from apps.store.models import Category, Product


class TranslatedNameForm(ModelForm):
    """Admin form where the name is required in every language, like in the
    API.
    """

    NAME_FIELDS = tuple(f"name_{code}" for code, _ in settings.LANGUAGES)

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        for field in self.NAME_FIELDS:
            if field in self.fields:
                self.fields[field].required = True


class CategoryAdminForm(TranslatedNameForm):
    def clean(self) -> dict[str, Any]:
        """A name must be unique among not deleted categories, in every
        language.
        """
        super().clean()
        if self.instance.deleted_at is not None:
            return self.cleaned_data

        others = Category.objects.alive().exclude(pk=self.instance.pk)
        for field in self.NAME_FIELDS:
            value = self.cleaned_data.get(field)
            if value and others.filter(**{field: value}).exists():
                self.add_error(
                    field, gettext("A category with this name already exists.")
                )
        return self.cleaned_data


class ProductAdminForm(TranslatedNameForm):
    def clean_sku(self) -> str:
        """SKU must be unique among not deleted products."""
        sku: str = self.cleaned_data["sku"]
        others = Product.objects.alive().exclude(pk=self.instance.pk)
        if (
            self.instance.deleted_at is None
            and others.filter(sku=sku).exists()
        ):
            self.add_error(
                "sku", gettext("A product with this SKU already exists.")
            )
        return sku
