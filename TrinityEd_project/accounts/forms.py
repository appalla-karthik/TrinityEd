from django import forms
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm, PasswordResetForm, SetPasswordForm

from .models import MentorApplication, User


def configure_fields(form):
    attrs = {
        "institution": ("University or college", "organization"),
        "department": ("Department or team", "off"),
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


class MentorSignupForm(CustomUserCreationForm):
    institution = forms.CharField(max_length=120)
    department = forms.CharField(max_length=100)

    def clean_email(self):
        address = self.cleaned_data["email"]
        if User.objects.filter(email__iexact=address).exists():
            raise forms.ValidationError("Use a work email that is not linked to an existing account.")
        return address


class CustomAuthenticationForm(AuthenticationForm):
    def clean(self):
        try:
            return super().clean()
        except forms.ValidationError:
            # Only disclose review status after verifying the applicant's password.
            username = self.cleaned_data.get("username")
            password = self.cleaned_data.get("password")
            if username and password:
                applicant = User.objects.filter(username=username, role="applicant", is_active=False).first()
                if applicant and applicant.check_password(password):
                    if MentorApplication.objects.filter(user=applicant, status="rejected").exists():
                        raise forms.ValidationError("Your mentor application was declined. Contact your administrator.")
                    raise forms.ValidationError("Your mentor application is awaiting admin approval.")
            raise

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
