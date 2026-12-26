import re

from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse

from .models import User


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
                   EMAIL_HOST_USER="", EMAIL_HOST_PASSWORD="")
class AccountWindowTests(TestCase):
    def setUp(self):
        self.data = dict(first_name="Asha", last_name="Shah", username="asha",
                         email="asha@example.org", password1="Lake!Study6432",
                         password2="Lake!Study6432")

    def test_registration_and_login(self):
        response = self.client.post(reverse("signup"), {**self.data, "role": "admin"})
        user = User.objects.get(username="asha")
        self.assertEqual(user.role, "student")
        target = reverse("student", args=[user.student.pk])
        self.assertRedirects(response, target)
        self.client.logout()
        response = self.client.post(reverse("login"), {
            "username": user.username, "password": self.data["password1"],
        })
        self.assertRedirects(response, target)

    def test_inline_errors(self):
        response = self.client.post(reverse("signup"), {**self.data, "password2": "mismatch"})
        self.assertContains(response, "id_password2_error")
        self.assertContains(response, 'value="asha"')
        self.assertNotContains(response, self.data["password1"])
        response = self.client.post(reverse("login"), dict(username="asha", password="wrong"))
        self.assertContains(response, 'role="alert"')
        self.assertContains(response, 'value="asha"')

    def test_reset(self):
        user = User.objects.create_user(username="asha", email=self.data["email"],
                                        password=self.data["password1"])
        response = self.client.post(reverse("forgot_password"), {"email": user.email})
        self.assertRedirects(response, reverse("password_reset_done"))
        url = re.search(r"http://testserver(/accounts/reset/\S+)", mail.outbox[0].body)[1]
        confirm = self.client.get(url, follow=True)
        self.assertContains(confirm, "new_password1")
        password = "DifferentLake!973"
        response = self.client.post(confirm.redirect_chain[-1][0], {
            "new_password1": password, "new_password2": password,
        })
        self.assertRedirects(response, reverse("password_reset_complete"))
        user.refresh_from_db()
        self.assertTrue(user.check_password(password))
        self.assertContains(self.client.get(url), "Link unavailable")
