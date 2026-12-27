from django.db import models, transaction, router
from django.core.exceptions import ValidationError
from .utils.dropout import UNITS
from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from accounts.models import User
from datetime import date

# ----------------- Student -----------------
class Student(models.Model):
    mentor = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True, related_name="mentees",
        limit_choices_to={"role": "mentor", "is_active": True},
    )
    user = models.OneToOneField(User, on_delete=models.CASCADE, null=True, blank=True)
    name = models.CharField(max_length=100)
    grade = models.CharField(max_length=20, null=True, blank=True)
    phone = models.CharField(max_length=15, null=True, blank=True)
    attendance_percentage = models.FloatField(default=0.0, validators=[MaxValueValidator(100.0)])
    average_score = models.FloatField(default=0.0, validators=[MaxValueValidator(10.0)])
    is_at_risk = models.BooleanField(default=False)
    enrollment_date = models.DateField(auto_now_add=True)
    enrollment_no = models.CharField(max_length=50, unique=True, null=True, blank=True)
    course = models.CharField(max_length=100, default="Default Course")
    year = models.IntegerField(default=1)
    credits_earned = models.IntegerField(default=0)
    total_credits = models.IntegerField(default=0)
    incidents_count = models.IntegerField(default=0)

    # ✅ Editable fields
    area_of_interest = models.TextField(blank=True, null=True, help_text="Student's academic/career interests")
    need_counselling = models.CharField(
        max_length=10,
        choices=[("yes", "Yes"), ("no", "No")],
        default="no",
        help_text="Does the student need counselling?"
    )

    def __str__(self):
        return self.name or (self.user.username if self.user else "Unknown Student")


# ----------------- Attendance -----------------
class Attendance(models.Model):
    student = models.ForeignKey(Student, on_delete=models.CASCADE, null=True, blank=True)
    date = models.DateField()
    status = models.CharField(max_length=10, choices=[("Present", "Present"), ("Absent", "Absent")])
    percentage = models.FloatField(default=0.0, validators=[MaxValueValidator(100.0)])

    def __str__(self):
        return f"{self.student.name if self.student else 'Unknown'} - {self.date} ({self.status})"

    @property
    def week_number(self):
        return self.date.isocalendar()[1] if self.date else None

    @property
    def recorded_date(self):
        return self.date


# ----------------- Performance -----------------
class Performance(models.Model):
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name='performances')
    test_name = models.CharField(max_length=100)
    subject = models.CharField(max_length=50)
    score = models.FloatField(validators=[MinValueValidator(0), MaxValueValidator(100)])
    max_score = models.FloatField(default=100.0, validators=[MinValueValidator(1)])
    percentage = models.FloatField(default=0.0)
    test_date = models.DateField(default=date.today)
    remarks = models.TextField(blank=True, null=True)

    class Meta:
        ordering = ['-test_date']

    def save(self, *args, **kwargs):
        if self.max_score > 0:
            self.percentage = round((self.score / self.max_score) * 100, 2)
        super().save(*args, **kwargs)

    @property
    def grade(self):
        if self.percentage >= 90:
            return 'A+'
        elif self.percentage >= 80:
            return 'A'
        elif self.percentage >= 70:
            return 'B'
        elif self.percentage >= 60:
            return 'C'
        elif self.percentage >= 50:
            return 'D'
        else:
            return 'F'

    def __str__(self):
        return f"{self.student.name} - {self.test_name} ({self.score}/{self.max_score})"


# ----------------- Fee -----------------
class Fee(models.Model):
    student = models.ForeignKey(Student, on_delete=models.CASCADE)
    total_fee = models.DecimalField(max_digits=10, decimal_places=2)
    paid = models.DecimalField(max_digits=10, decimal_places=2, default=0.0)
    pending = models.DecimalField(max_digits=10, decimal_places=2, default=0.0)
    due_date = models.DateField(null=True, blank=True)
    is_overdue = models.BooleanField(default=False)

    def __str__(self):
        return f"{self.student.name if self.student else 'Unknown'} - Pending: {self.pending}"


# ----------------- Alert -----------------
class Alert(models.Model):
    TYPE_CHOICES = [
        ('info', 'Info'),
        ('warning', 'Warning'),
        ('danger', 'Danger'),
    ]

    title = models.CharField(max_length=200)
    message = models.TextField(null=True, blank=True)
    description = models.TextField()
    type = models.CharField(max_length=10, choices=TYPE_CHOICES, default='info')
    icon = models.CharField(max_length=50, default='notifications')
    timestamp = models.DateTimeField(auto_now_add=True)
    is_read = models.BooleanField(default=False)
    student = models.ForeignKey(Student, on_delete=models.CASCADE, null=True, blank=True, related_name='alerts')

    def __str__(self):
        return self.title or "Alert"


# ----------------- Progress -----------------
class Progress(models.Model):
    student = models.OneToOneField(Student, on_delete=models.CASCADE, related_name='progress_data')
    gpa_labels = models.JSONField(default=list, blank=True)
    gpa_data = models.JSONField(default=list, blank=True)
    attendance_labels = models.JSONField(default=list, blank=True)
    attendance_data = models.JSONField(default=list, blank=True)
    subject_labels = models.JSONField(default=list, blank=True)
    subject_data = models.JSONField(default=list, blank=True)
    grade_summary = models.JSONField(default=list, blank=True)
    incidents_count = models.PositiveIntegerField(default=0)
    incident_list = models.JSONField(default=list, blank=True)
    last_updated = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.student.name} Progress"


# ----------------- CounsellingSession -----------------
class CounsellingSession(models.Model):
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name='sessions')
    name = models.CharField(max_length=100)
    email = models.EmailField(max_length=254)
    mentor = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        limit_choices_to={'role': 'mentor'}
    )
    scheduled_time = models.DateTimeField()
    created_at = models.DateTimeField(auto_now_add=True)
    status = models.CharField(
        max_length=20,
        choices=[('pending', 'Pending'), ('confirmed', 'Confirmed'), ('cancelled', 'Cancelled')],
        default='pending'
    )
    description = models.TextField(blank=True, null=True)

    def __str__(self):
        return f"{self.name} - {self.scheduled_time.date() if self.scheduled_time else 'Not Scheduled'} ({self.status})"


class AcademicSnapshot(models.Model):
    student = models.OneToOneField(Student, primary_key=True, related_name="academic_snapshot",
                                   on_delete=models.CASCADE)
    admission_grade = models.FloatField(validators=[MinValueValidator(0), MaxValueValidator(200)])
    prior_grade = models.FloatField(validators=[MinValueValidator(0), MaxValueValidator(200)])
    fees_current = models.BooleanField("Tuition fees current at enrollment")
    debtor = models.BooleanField("Outstanding debt at enrollment")
    scholarship = models.BooleanField("Scholarship at enrollment")
    s1_credited = models.PositiveSmallIntegerField()
    s1_enrolled = models.PositiveSmallIntegerField()
    s1_evaluations = models.PositiveSmallIntegerField()
    s1_approved = models.PositiveSmallIntegerField()
    s1_grade = models.FloatField(validators=[MinValueValidator(0), MaxValueValidator(20)])
    s1_without_evaluations = models.PositiveSmallIntegerField()
    s2_credited = models.PositiveSmallIntegerField(null=True, blank=True)
    s2_enrolled = models.PositiveSmallIntegerField(null=True, blank=True)
    s2_evaluations = models.PositiveSmallIntegerField(null=True, blank=True)
    s2_approved = models.PositiveSmallIntegerField(null=True, blank=True)
    s2_grade = models.FloatField(null=True, blank=True, validators=[MinValueValidator(0), MaxValueValidator(20)])
    s2_without_evaluations = models.PositiveSmallIntegerField(null=True, blank=True)

    @property
    def semester(self):
        return 2 if self.s2_enrolled is not None else 1

    def clean(self):
        super().clean()
        second = [getattr(self, f"s2_{key}") is not None for key in UNITS]
        if any(second) and not all(second):
            raise ValidationError("Provide all semester two inputs or leave the entire semester blank.")
        for n in (1, 2):
            enrolled = getattr(self, f"s{n}_enrolled")
            for key, label in (("approved", "approvals"), ("credited", "credited units")):
                count = getattr(self, f"s{n}_{key}")
                if isinstance(enrolled, int) and isinstance(count, int) and count > enrolled:
                    raise ValidationError(f"Semester {n} {label} exceed enrolled units.")

    def save(self, *args, **kwargs):
        self.full_clean()
        with transaction.atomic(using=kwargs.get("using") or router.db_for_write(type(self), instance=self)):
            super().save(*args, **kwargs)


class RiskEvent(models.Model):
    # One immutable observation for each distinct saved snapshot or model transition.
    snapshot = models.ForeignKey(AcademicSnapshot, on_delete=models.CASCADE, related_name="events")
    recorded_at = models.DateTimeField(auto_now_add=True)
    semester = models.PositiveSmallIntegerField()
    version = models.CharField(max_length=64)
    source = models.CharField(max_length=24)
    score = models.FloatField()
    cutoff = models.FloatField()
    inputs = models.JSONField()
    baseline = models.FloatField()
    effects = models.JSONField()
    checks = models.JSONField(null=True)

    class Meta:
        indexes = [models.Index(fields=["snapshot", "-id"], name="snapshot_history"),
                   models.Index(fields=["semester", "version", "snapshot"], name="risk_monitor")]


class RiskOutcome(models.Model):
    STATES = (("dropout", "Dropout"), ("graduate", "Graduate"), ("enrolled", "Enrolled"))
    snapshot = models.OneToOneField(AcademicSnapshot, primary_key=True, on_delete=models.CASCADE,
                                    related_name="outcome")
    result = models.CharField(max_length=12, choices=STATES)
    observed_on = models.DateField()
    recorded_at = models.DateTimeField(auto_now_add=True)
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)

    def clean(self):
        from django.utils import timezone
        if self.observed_on and self.observed_on > timezone.localdate():
            raise ValidationError("The outcome date cannot be in the future.")
        if self.observed_on and self.snapshot_id and not RiskEvent.objects.filter(
                snapshot_id=self.snapshot_id, recorded_at__date__lt=self.observed_on).exists():
            raise ValidationError("Use an outcome date later than a saved screening.")


class Intervention(models.Model):
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name="interventions")
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)
    baseline = models.ForeignKey(RiskEvent, on_delete=models.SET_NULL, null=True, related_name="plans")
    followup = models.ForeignKey(RiskEvent, on_delete=models.SET_NULL, null=True, related_name="reviews")
    kind = models.CharField(max_length=30)
    title = models.CharField(max_length=120)
    reason = models.TextField()
    action = models.TextField(max_length=600)
    created_at = models.DateTimeField(auto_now_add=True)
    due = models.DateField(db_index=True)
    started_at = models.DateTimeField(null=True)
    closed_at = models.DateTimeField(null=True)
    status = models.CharField(max_length=16, default="planned", choices=[
        ("planned","Planned"), ("active","In progress"), ("completed","Completed"), ("cancelled","Cancelled")])
    outcome = models.CharField(max_length=24, blank=True, choices=[
        ("improved","Improved"), ("unchanged","No change"), ("declined","Declined"),
        ("unknown","Not yet assessed")])
    notes = models.TextField(max_length=600, blank=True)
    revision = models.PositiveIntegerField(default=1)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["student", "kind"],
            condition=models.Q(closed_at__isnull=True), name="one_open_support_per_kind")]
