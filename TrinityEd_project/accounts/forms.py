from django import forms
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm, PasswordResetForm, SetPasswordForm

from .models import User


def configure_fields(form):
    attrs = {
        "first_name": ("First name", "given-name"),
        "last_name": ("Last name", "family-name"),
        "username": ("Enter your username", "username"),
        "email": ("you@example.com", "email"),
        "password": ("Enter your password", "current-password"),
        "password1": ("8+ characters", "new-password"),
        "password2": ("Repeat password", "new-password"),
        "new_password1": ("8+ characters", "new-password"),
        "new_password2": ("Repeat password", "new-password"),
    }
    for name, field in form.fields.items():
        placeholder, autocomplete = attrs[name]
        field.widget.attrs.update(placeholder=placeholder, autocomplete=autocomplete)
        field.help_text = ""
    if "username" in form.fields:
        form.fields["username"].widget.attrs.pop("autofocus", None)
        form.fields["username"].widget.attrs.update(autocapitalize="none", spellcheck="false")


class CustomUserCreationForm(UserCreationForm):
    email = forms.EmailField(required=True, max_length=254)
    first_name = forms.CharField(max_length=30)
    last_name = forms.CharField(max_length=30)

    class Meta:
        model = User
        fields = ("first_name", "last_name", "email", "username")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        configure_fields(self)
        self.fields["username"].widget.attrs["placeholder"] = "Choose a username"


class CustomAuthenticationForm(AuthenticationForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        configure_fields(self)


class ResetRequestForm(PasswordResetForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        configure_fields(self)


class NewPasswordForm(SetPasswordForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        configure_fields(self)
