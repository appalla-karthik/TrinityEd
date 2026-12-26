from django.contrib.auth import views as auth
from django.urls import path

from .forms import NewPasswordForm, ResetRequestForm
from .views import CustomLoginView, SignUpView, custom_logout, LogoutView

urlpatterns = [
    path("login/", CustomLoginView.as_view(), name="login"),
    path("signup/", SignUpView.as_view(), name="signup"),
    path("logout/", LogoutView, name="logout"),
    path("custom-logout/", custom_logout, name="custom_logout"),
    path("forgot-password/", auth.PasswordResetView.as_view(
        template_name="accounts/reset.html", form_class=ResetRequestForm,
        email_template_name="accounts/email/reset.txt",
    ), name="forgot_password"),
    path("forgot-password/sent/", auth.PasswordResetDoneView.as_view(
        template_name="accounts/reset_sent.html"), name="password_reset_done"),
    path("reset/<uidb64>/<token>/", auth.PasswordResetConfirmView.as_view(
        template_name="accounts/reset_confirm.html", form_class=NewPasswordForm,
    ), name="password_reset_confirm"),
    path("reset/complete/", auth.PasswordResetCompleteView.as_view(
        template_name="accounts/reset_complete.html"), name="password_reset_complete"),
]
