"""Apply my ramp marks and added places as soon as they're saved, without waiting for the
next rebuild."""

from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from airports.models import Airport
from personal.models import AddedPlace, RampMark
from places.models import Place

from . import classify, corrections


@receiver((post_save, post_delete), sender=RampMark)
def reclassify_airport(sender, instance, raw=False, **kwargs):
    if raw:
        return
    classify.classify(
        airports=list(Airport.objects.filter(site_no=instance.airport_id))
    )


@receiver(post_save, sender=AddedPlace)
def sync_added_place(sender, instance, raw=False, **kwargs):
    if not raw:
        corrections.sync_added_place(instance)


@receiver(post_delete, sender=AddedPlace)
def delete_added_place_row(sender, instance, **kwargs):
    if instance.place_id:
        Place.objects.filter(pk=instance.place_id).delete()
