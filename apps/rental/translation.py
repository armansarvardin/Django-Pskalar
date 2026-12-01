from modeltranslation.translator import TranslationOptions, register

from .models import Console, ConsolePrice, Rental, RentalItem


@register(Console)
class ConsoleTranslation(TranslationOptions):
    fields = ("name", "notes")


@register(ConsolePrice)
class PriceTranslation(TranslationOptions):
    fields = ("name",)


@register(Rental)
class RentalTranslation(TranslationOptions):
    fields = ("notes",)


@register(RentalItem)
class ItemTranslation(TranslationOptions):
    fields = ("condition_notes",)
