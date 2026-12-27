# accounts/models.py
from django.contrib.auth.models import AbstractUser
from django.db import models

class User(AbstractUser):
    """
    Custom user model with role-based access control and enrollment number.

    Roles:
    - student: Learner/Student
    - mentor: Mentor/Counselor
    - admin: Admin
    """
    
    ROLE_CHOICES = [
        ('student', 'Student'),
        ('mentor', 'Mentor/Counselor'),
        ('applicant', 'Mentor applicant'),
        ('admin', 'Admin'),
    ]
    
    role = models.CharField(max_length=20, choices=ROLE_CHOICES, default='student')
    phone_number = models.CharField(max_length=15, blank=True, null=True)
    date_of_birth = models.DateField(blank=True, null=True)
    profile_picture = models.ImageField(
        upload_to='profiles/', 
        blank=True, 
        null=True, 
        default='profiles/default.png'
    )
    enrollment_no = models.CharField(
        max_length=20, 
        blank=True, 
        null=True, 
        unique=True, 
        help_text="Enrollment number for students (optional for non-students)."
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    def __str__(self):
        return f"{self.username} ({self.get_role_display()})"
    
    # ---------------- Role Properties ----------------
    @property
    def is_student(self):
        return self.role == 'student'
    
    @property
    def is_mentor(self):
        return self.role == 'mentor'
    
    @property
    def is_admin_user(self):
        return self.is_superuser or self.role == 'admin'


class MentorApplication(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="mentor_application")
    institution = models.CharField(max_length=120)
    department = models.CharField(max_length=100)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    submitted_at = models.DateTimeField(auto_now_add=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)
    reviewed_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True,
                                    related_name="reviewed_applications")
