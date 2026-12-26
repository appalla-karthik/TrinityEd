# TrinityEd_app/forms.py
from django import forms
from django.contrib.auth import get_user_model
from TrinityEd_app.models import AcademicSnapshot, Student
from .utils.dropout import BASE, UNITS, fields

User = get_user_model()

class StudentForm(forms.ModelForm):
    enrollment_no = forms.CharField(max_length=20, required=False, help_text="Enter enrollment number for the student.")

    class Meta:
        model = Student
        fields = ['user']  # Only user field from Student model

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        logged_in_students = User.objects.filter(last_login__isnull=False, role='student')
        existing_student_ids = Student.objects.values_list('user_id', flat=True)
        eligible_users = logged_in_students.exclude(id__in=existing_student_ids)
        self.fields['user'].queryset = eligible_users

    def save(self, *args, **kwargs):
        instance = super().save(*args, **kwargs)
        # Update the related User model's enrollment_no
        if self.cleaned_data.get('enrollment_no'):
            instance.user.enrollment_no = self.cleaned_data['enrollment_no']
            instance.user.save()
        return instance


class SnapshotForm(forms.ModelForm):
    class Meta:
        model = AcademicSnapshot
        fields = "__all__"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for key in ("fees_current", "debtor", "scholarship"):
            self.fields[key] = forms.TypedChoiceField(
                label=self.fields[key].label, choices=[("", "Select"), ("True", "Yes"), ("False", "No")],
                coerce=lambda value: value == "True",
            )


class ScreeningForm(SnapshotForm):
    """Only model features are editable. The view resolves the student separately."""
    class Meta(SnapshotForm.Meta):
        fields = tuple(fields(2))

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for key, field in self.fields.items():
            field.label = LABELS[key if key in BASE else key[3:]]
            if isinstance(field, forms.FloatField):
                field.widget.attrs.update(min=0, max=20 if key.startswith("s") else 200)
            elif isinstance(field, forms.IntegerField):
                field.widget.attrs.update(min=0, max=32767)

    def groups(self):
        for title, keys in (
            ("At enrollment", BASE),
            ("Semester 1", [f"s1_{unit}" for unit in UNITS]),
            ("Semester 2", [f"s2_{unit}" for unit in UNITS]),
        ):
            yield title, [self[key] for key in keys]


LABELS = {
    "admission_grade": "Admission grade / 200", "prior_grade": "Prior grade / 200",
    "fees_current": "Tuition up to date", "debtor": "Outstanding debt",
    "scholarship": "Scholarship", "credited": "Units credited",
    "enrolled": "Units enrolled", "evaluations": "Evaluations",
    "approved": "Units passed", "grade": "Mean grade / 20",
    "without_evaluations": "Units without evaluation",
}


def feature_label(key):
    return LABELS[key] if key in LABELS else f"S{key[1]} · {LABELS[key[3:]]}"
