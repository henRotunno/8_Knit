from django.db import models
from django.urls import reverse
from django.conf import settings

# Create your models here.
"""""
Standard table for all users, required username, email, password.

Auto assigns user_id, primary key
"""""
# ---Parent table---
class User(models.Model):
    user_id = models.AutoField(primary_key=True) # Primary key
    username = models.CharField(max_length=14)
    email = models.EmailField(max_length=50, unique=True)
    password = models.CharField(max_length=16)
    account = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
        null=True, blank=True, related_name="knit_user",
    )

from .moderation import validate_not_nsfw

class Profile(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    profile_picture = models.ImageField(
        upload_to="pfps/", blank=True, null=True,
        validators=[validate_not_nsfw],
    )

    age = models.PositiveIntegerField(blank=True, null=True)
    location = models.CharField(max_length=100, blank=True)
    outward_message = models.CharField(max_length=70, blank=True)
    fun_fact = models.CharField(max_length=50, blank=True)


""""
Table for all of the UNIQUE activities 
Sorted by activity_name
"""""

class Activities(models.Model):
    activity_id = models.AutoField(primary_key=True) # one to many from User table
    activity_name = models.CharField(max_length=40, unique=True) # constraint, avoid duplicate activities
    category = models.CharField(max_length=30, blank=True, default="")
    favorited_by = models.ManyToManyField(
        settings.AUTH_USER_MODEL,
        related_name="favorite_activities",
        blank=True,
    )

    class Meta:
        ordering = ['activity_name']

    def __str__(self):
        return self.activity_name

    def get_absolute_url(self):
        return reverse("activity-detail", kwargs={"pk": self.pk})
""""
Table for notifications, describes what the notification is, the time, and if the message was read
"""""
class Notifications(models.Model):
    notification_id = models.AutoField(primary_key=True) # primary key
    user_id = models.ForeignKey(User, on_delete=models.CASCADE) # Foreign key
    notification_message = models.TextField()
    time = models.DateTimeField(auto_now_add=True)
    read_message = models.BooleanField(default=False) # 1 or 0
""""
Table for recent activies, includes the approx location, group size, activity name, and time.
"""""
class RecentActivities(models.Model):
    user_id = models.ForeignKey(User, on_delete=models.CASCADE)
    activity_id = models.ForeignKey(Activities, on_delete=models.CASCADE)
    activity_name = models.CharField(max_length=40)
    time = models.DateTimeField(auto_now_add=True)
    approx_location = models.CharField(max_length=40, null=True, blank=True)
    group_size = models.IntegerField(null=True,blank=True)

""""
Table for all of the recommendation feature  
Includes the recommended activities.
"""""
class Recommendations(models.Model):
    user_id = models.ForeignKey(User, on_delete=models.CASCADE)
    activity_id = models.ForeignKey(Activities, on_delete=models.CASCADE)
    recommendation_name = models.CharField(max_length=40)

# render view (function based 1)
class Friends(models.Model):
    user_id = models.ForeignKey(User, on_delete=models.CASCADE, related_name="friendships")
    friend = models.ForeignKey(User, on_delete=models.CASCADE, related_name="friend_of")

    def __str__(self):
        return self.friend.username

    def get_absolute_url(self):
        return reverse("friend-detail", kwargs={"pk": self.pk})
# http response (function based 2)


class ActivityPerformance(models.Model):
    # How long the activity recommendation request took, in milliseconds
    response_time_ms = models.FloatField()

    # Whether the request completed successfully
    successful = models.BooleanField(default=True)

    # When the performance measurement was recorded
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"Activity response: {self.response_time_ms:.2f} ms"




class Cyber(models.Model):
    cats = [
        ("LOGIN_SUCCESS", "Successful Login"),
        ("LOGIN_FAILURE", "Failed Login"),
        ("LOGOUT", "Logout"),
        ("CREATE_ACCOUNT", "Create Account"),
    ]

    username = models.CharField(max_length=150)
    event_type = models.CharField(
        max_length=30,
        choices=cats
    )


    ip_address = models.GenericIPAddressField(
    null=True,
    blank=True
    )
    timestamp = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.event_type} - {self.username}"

















