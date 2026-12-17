from django.contrib.auth.models import AbstractUser


class User(AbstractUser):
    """The app's user model.

    FoodFlights has a single user, who logs in to the admin. A custom model from the start
    means fields can be added later without migrating away from Django's built-in User.
    """
