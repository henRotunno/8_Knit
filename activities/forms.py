# New addition/changes: students/forms_auth.py
# (you can also put this in forms.py if you want, but I’m keeping it clean/separate)
# This form will power your sign-up page.

from django import forms
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.models import User

from .local_llm import MAX_PROMPT_LENGTH

# 	UserCreationForm is a built-in Django form that already does password validation.
# 	We’re extending it to include email.
class CreateUser(UserCreationForm):
    """
    This form creates a new Django user (NOT a Student row).
    Fields:
    - username
    - password1
    - password2 (confirm password)
    We’re also adding email to store contact info.
    """

    email = forms.EmailField(
        required=True,
        help_text="We'll use this email if we need to contact you."
    )

    class Meta:

        # This is a pre-existing table in Django where we are already storing our internal user's data
        model = User
        fields = ["username", "email", "password1", "password2"]


class ActivityPromptForm(forms.Form):
    prompt = forms.CharField(
        label="What would you like to do?",
        max_length=MAX_PROMPT_LENGTH,
        widget=forms.Textarea(attrs={
            "class": "form-control",
            "rows": 4,
            "placeholder": "Example: How should my friends and I prepare for our first hike?",
        }),
        error_messages={"required": "Please describe the activity you’re looking for."},
    )


from django import forms
from .models import Profile

class ProfileForm(forms.ModelForm):
    class Meta:
        model = Profile
        fields = ["profile_picture", "age", "location", "outward_message", "fun_fact"]
        widgets = {
            "profile_picture": forms.FileInput(attrs={"accept": "image/*"}),
        }
        help_texts = {
            "outward_message": "Your message to the people that view your account!",
        }