"""Mentor-only, preview-first academic data entry and CSV import."""
import csv
import io
import json
import logging
from hashlib import sha256
from pathlib import Path

from django.conf import settings

from django.contrib.auth.decorators import login_required
from django.core import signing
from django.core.exceptions import ValidationError
from django.db import transaction
from django.http import HttpResponse, HttpResponseForbidden, JsonResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from .forms import ScreeningForm, feature_label
from .monitoring import diagnostics
from .models import AcademicSnapshot, Student
from .utils.dropout import fields
from .utils.counterfactual import alternatives
from .utils.ml_models import load_model, score_snapshot
from .utils.shapley import explain
from .views import staff_access, visible_students

logger = logging.getLogger(__name__)
COLUMNS = ["student_id", *fields(2)]
BOOLEAN = {"yes": "True", "true": "True", "1": "True", "no": "False", "false": "False", "0": "False"}
MAX_ROWS = 500


class InvalidInput(Exception):
    pass


def parse_id(text):
    if not text.isascii() or not text.isdecimal() or len(text) > 19 or not 0 < int(text) < 2**63:
        raise InvalidInput("Select a valid numeric student ID.")
    return int(text)


def parse_csv(upload):
    if not upload or upload.size > 1024 * 1024:
        raise InvalidInput("Choose a UTF-8 CSV file up to 1 MB.")
    try:
        reader = csv.reader(io.StringIO(upload.read().decode("utf-8-sig"), newline=""), strict=True)
        header = [item.strip() for item in next(reader, [])]
        if sorted(header) != sorted(COLUMNS):
            raise InvalidInput("CSV columns must match the template, including the optional semester 2 columns.")
        rows = {}
        for line in reader:
            if not any(value.strip() for value in line):
                continue
            if len(rows) >= MAX_ROWS:
                raise InvalidInput(f"Import up to {MAX_ROWS} rows at a time.")
            if len(line) != len(header):
                raise InvalidInput(f"Line {reader.line_num} has the wrong number of columns.")
            values = dict(zip(header, (value.strip() for value in line)))
            try:
                pk = parse_id(values.pop("student_id"))
            except InvalidInput as exc:
                raise InvalidInput(f"Line {reader.line_num} needs a numeric student ID.") from exc
            if pk in rows:
                raise InvalidInput(f"Duplicate student ID {pk} on line {reader.line_num}.")
            rows[pk] = values
    except (UnicodeDecodeError, csv.Error) as exc:
        raise InvalidInput("Check CSV quoting and UTF-8 encoding.") from exc
    if not rows:
        raise InvalidInput("Add at least one record below the header.")
    return rows


def validate_row(pk, values):
    for name in ("fees_current", "debtor", "scholarship"):
        raw = values.get(name, "").lower()
        values[name] = BOOLEAN.get(raw, raw)
    form = ScreeningForm(values)
    if not form.is_valid():
        errors = []
        for key, messages in form.errors.items():
            label = feature_label(key) + " — " if key != "__all__" else ""
            errors.append(label + str(messages[0]))
        raise InvalidInput(f"ID {pk} · " + " ".join(errors))
    return form.save(commit=False)


def describe(record, model):
    result = score_snapshot(record, model)
    term = model[str(record.semester)]
    keys = term["features"]
    values = [getattr(record, key) for key in keys]
    base, effects = explain(term, values)
    result.update(
        version=term["version"], checks=diagnostics(term, record.semester, values),
        baseline=base, log_odds=base + sum(effects),
        training_size=term["shap"]["size"], benchmark_size=term["shap"]["test_size"],
        factors=[dict(key=key, label=feature_label(key), value=value, effect=effect, global_mean=mean)
                 for key, value, effect, mean in zip(keys, values, effects, term["shap"]["global"], strict=True)],
    )
    return result


def snapshot_values(record):
    return {key: getattr(record, key) for key in COLUMNS[1:]} if record else None


def fingerprint(data):
    return sha256(json.dumps(data, sort_keys=True, allow_nan=False).encode()).hexdigest()


def prepare(request, model, save):
    batch = request.POST.get("mode") == "csv"
    if batch:
        rows = parse_csv(request.FILES.get("file"))
    else:
        identifier = request.POST.get("student_id", "")
        if identifier == "demo" and not save:
            return {"result": describe(validate_row("demo", request.POST.dict()), model)}
        rows = {parse_id(identifier): request.POST.dict()}

    students = visible_students(request.user).filter(pk__in=rows).order_by("pk")
    if save:
        students = students.select_for_update()
    names = dict(students.values_list("pk", "name"))
    current = AcademicSnapshot.objects.in_bulk(names)
    pending, preview, revisions = [], [], []
    for pk, values in rows.items():
        if pk not in names:
            raise InvalidInput(f"Unknown student ID {pk}. Check the student directory.")
        record = validate_row(pk, values)
        record.student_id = pk
        existing = current.get(pk)
        if existing and existing.semester == 2 and record.semester == 1:
            raise InvalidInput(f"ID {pk} has semester 2 data. Include it to avoid deleting records.")
        if not batch and request.POST.get("revision") != fingerprint(snapshot_values(existing)):
            raise InvalidInput("This record changed. Reopen it before editing.")
        pending.append(record)
        revisions.append([pk, snapshot_values(existing), snapshot_values(record)])
        preview.append(dict(student_id=pk, name=names[pk], update=bool(existing),
                            **score_snapshot(record, model)))

    # Revalidate the exact input, model and previous state on commit, including for re-uploaded CSVs.
    state = fingerprint([request.user.pk, batch, revisions, model])
    if save:
        try:
            previous = signing.loads(request.POST.get("confirmation", ""), salt="screening", max_age=900)
        except signing.BadSignature as exc:
            raise InvalidInput("Preview the records again before saving.") from exc
        if state != previous:
            raise InvalidInput("Data or model changed. Check a new preview before saving.")
        for record in pending:
            source = "CSV import" if batch else "Screening"
            if record.pk in current:
                saved = current[record.pk]
                for name, value in snapshot_values(record).items():
                    setattr(saved, name, value)
                saved._risk_source = source
                saved.save(force_update=True)
            else:
                record._risk_source = source
                record.save(force_insert=True)
    response = {"saved": save, "confirmation": signing.dumps(state, salt="screening")}
    if batch:
        response["records"] = preview
    else:
        response["result"] = describe(pending[0], model)
        response["revision"] = fingerprint(snapshot_values(pending[0]))
    return response


@login_required
@never_cache
@require_http_methods(["GET", "POST"])
def screening(request):
    if not staff_access(request.user):
        return HttpResponseForbidden()
    if request.method == "GET" and "template" in request.GET:
        response = HttpResponse(content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = 'attachment; filename="trinity-academics.csv"'
        csv.writer(response).writerow(COLUMNS)
        return response

    model = load_model()
    if not model or not all(term.get("shap") for term in model.values()):
        return JsonResponse({"error": "Screening unavailable. Check the model and SHAP reference."}, status=503)
    try:
        if request.method == "GET":
            pk = parse_id(request.GET.get("student_id", ""))
            if not visible_students(request.user).filter(pk=pk).exists():
                return JsonResponse({"error": "Student not found."}, status=404)
            record = AcademicSnapshot.objects.filter(pk=pk).first()
            if record:
                record.full_clean(exclude=["student"], validate_unique=False, validate_constraints=False)
            values = snapshot_values(record)
            return JsonResponse({"fields": values, "revision": fingerprint(values),
                                 "result": describe(record, model) if record else None})
        action = request.POST.get("action")
        if action == "counterfactual":
            value = request.POST.get("target", "")
            if not value.isascii() or not value.isdecimal() or len(value) > 2 or int(value) < 1:
                raise InvalidInput("Choose a whole-number target from 1 to 99.")
            record = validate_row("preview", request.POST.dict())
            selected = model[str(record.semester)]
            return JsonResponse(alternatives(record, selected, int(value),
                                             request.POST.get("lock_units") == "1",
                                             request.POST.get("lock_grade") == "1"))
        if action not in ("preview", "save"):
            raise InvalidInput("Select preview or save.")
        if action == "save":
            with transaction.atomic():
                response = prepare(request, model, save=True)
        else:
            response = prepare(request, model, save=False)
        return JsonResponse(response)
    except ValidationError:
        return JsonResponse({"error": "Invalid academic snapshot. Check the saved record in admin."}, status=400)
    except InvalidInput as exc:
        return JsonResponse({"error": str(exc)}, status=400)
    except (ValueError, KeyError, ArithmeticError, TypeError):
        logger.exception("Screening model or explanation failed")
        return JsonResponse({"error": "Could not verify the screening result. No changes saved."}, status=503)


@login_required
@never_cache
@require_http_methods(["GET"])
def analytics(request):
    if not staff_access(request.user):
        return HttpResponseForbidden()
    path = Path(settings.RISK_MODEL_PATH)
    try:
        report = json.loads(path.with_name("analytics.json").read_bytes())
        digest = sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
        if report["schema"] != 1 or digest != report["model"] or not load_model():
            raise ValueError("Stale analytics")
        for key in ("1", "2"):
            term = report["terms"][key]
            if term["features"] != list(fields(int(key))) or len(term["matrix"]) != 99:
                raise ValueError("Incomplete analytics")
            term["labels"] = [feature_label(name) for name in term["features"]]
    except (OSError, ValueError, TypeError, KeyError):
        return JsonResponse({"error": "Analytics unavailable for this model. Rebuild the report with build_lab.py."}, status=503)
    return JsonResponse(report)
