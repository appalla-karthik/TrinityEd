"""Staff-only historical predictions, benchmark audit and local monitoring."""
from datetime import date, timedelta
from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Count, F, Max, Min
from django.http import HttpResponseForbidden, JsonResponse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from .forms import feature_label
from .models import AcademicSnapshot, RiskEvent, RiskOutcome, Student, Intervention
from .monitoring import MIN_SAMPLE, drift, measures, observation, reference
from .utils.dropout import fields
from .utils.ml_models import load_model
from .views import staff_access, visible_students


def staff_only(view):
    @login_required
    @never_cache
    @wraps(view)
    def wrapped(request, *args, **kwargs):
        if not staff_access(request.user):
            return HttpResponseForbidden()
        return view(request, *args, **kwargs)
    return wrapped


def example(models):
    record = AcademicSnapshot(admission_grade=140, prior_grade=140, fees_current=True,
                              debtor=False, scholarship=False, s1_credited=0, s1_enrolled=6,
                              s1_evaluations=6, s1_without_evaluations=0)
    events = []
    for index, (term, passes, grade) in enumerate([(1,0,0),(1,2,11),(1,4,12.5),(2,3,12),(2,5,14)]):
        for key, value in dict(credited=0, enrolled=6, evaluations=6, approved=passes, grade=grade,
                               without_evaluations=0).items():
            setattr(record, f"s{term}_{key}", value)
        events.append(dict(observation(record, models[str(term)], "Example"), id=index+1, recorded_at=None))
    return events


@staff_only
@require_GET
def timeline(request):
    key = request.GET.get("student", "")
    labels = {name: feature_label(name) for name in fields(2)}
    if key == "demo":
        models = load_model()
        if not models or any(not m.get("shap") for m in models.values()):
            return JsonResponse({"error": "Example unavailable."}, status=503)
        return JsonResponse(dict(events=example(models), labels=labels, demo=True))
    if not key.isascii() or not key.isdecimal() or len(key)>19 or int(key)>=2**63 or not visible_students(request.user).filter(pk=key).exists():
        return JsonResponse({"error": "Choose an existing student."}, status=400)
    events = list(RiskEvent.objects.filter(snapshot_id=key).order_by("pk").values(
        "id", "semester", "source", "recorded_at", "score", "version", "cutoff", "checks", "baseline",
        "inputs", "effects"))
    outcome = RiskOutcome.objects.filter(snapshot_id=key).values("result", "observed_on").first()
    plans = list(Intervention.objects.filter(student_id=key).order_by("-pk").values(
        "title", "status", "started_at", "due", "outcome", "closed_at", "baseline_id", "followup_id"))
    return JsonResponse(dict(events=events, plans=plans, outcome=outcome, labels=labels, demo=False, today=timezone.localdate()))


@staff_only
@require_POST
@transaction.atomic
def outcome(request, pk):
    if pk >= 2**63:
        return JsonResponse({"error":"Unknown record."},status=400)
    record = AcademicSnapshot.objects.select_for_update().filter(pk=pk, student__in=visible_students(request.user)).first()
    if not record or not record.events.exists():
        return JsonResponse({"error": "A saved screening is required."}, status=400)
    if RiskOutcome.objects.filter(pk=pk).exists():
        return JsonResponse({"error": "Already recorded. Ask an administrator to correct the outcome."}, status=409)
    try:
        observed = date.fromisoformat(request.POST.get("observed_on", ""))
        result = RiskOutcome(snapshot=record, result=request.POST.get("result"), observed_on=observed,
                             recorded_by=request.user)
        result.full_clean()
    except ValidationError as exc:
        return JsonResponse({"error": exc.messages[0]}, status=400)
    except ValueError:
        return JsonResponse({"error": "Choose a valid outcome and observation date."}, status=400)
    if request.POST.get("verified") != "yes":
        return JsonResponse({"error": "Verify the outcome and use a date later than a saved screening."}, status=400)
    result.save(force_insert=True)
    return JsonResponse({"saved": True})


@staff_only
@require_GET
def monitor(request):
    key, days = request.GET.get("term","2"), request.GET.get("days","0")
    if key not in ("1","2") or days not in ("0","30","90","365"):
        return JsonResponse({"error": "Select a semester and date range."}, status=400)
    models = load_model()
    if not models:
        return JsonResponse({"error": "Screening model unavailable."}, status=503)
    model = models[key]
    version = model["version"]
    ref = reference(version)
    if not ref:
        return JsonResponse({"error": "Monitoring reference missing or outdated. Rebuild with build_monitoring.py."}, status=503)
    term = ref["terms"][key]
    all_events = RiskEvent.objects.filter(semester=int(key), snapshot__student__in=visible_students(request.user))
    versions = list(all_events.values("version").annotate(first=Min("recorded_at"), last=Max("recorded_at"),
                    count=Count("pk"), students=Count("snapshot",distinct=True)).order_by("-last"))
    events = all_events.filter(version=version)
    if days != "0":
        events = events.filter(recorded_at__gte=timezone.now()-timedelta(days=int(days)))

    def latest(query):
        ids = query.values("snapshot_id").annotate(last_id=Max("pk")).values("last_id")
        return RiskEvent.objects.filter(pk__in=ids)

    cohort = list(latest(events).values("inputs","checks","score","cutoff"))
    validation = latest(events.filter(recorded_at__date__lt=F("snapshot__outcome__observed_on")))
    matrix = [0]*4
    brier = 0
    local_groups = {"Yes":[0]*4,"No":[0]*4}
    for score, cutoff, inputs, result in validation.values_list("score","cutoff","inputs","snapshot__outcome__result"):
        truth = result == "dropout"
        pos = int(truth)*2 + int(score >= cutoff)
        matrix[pos] += 1
        local_groups["Yes" if inputs["scholarship"] else "No"][pos] += 1
        brier += (score-truth)**2
    scores = measures(matrix)
    scores["brier"] = brier/sum(matrix) if sum(matrix) else None
    if scores["n"] < MIN_SAMPLE:
        scores = {"n":scores["n"]}
    groups = {title:{label:measures(m) for label,m in group.items()} for title,group in term["groups"].items()}
    local = {name:measures(m) for name,m in local_groups.items()} if min(map(sum,local_groups.values())) >= MIN_SAMPLE else {}
    checks = [row["checks"] for row in cohort if row["checks"]]
    drift_rows = [dict(label=feature_label(name), **drift(profile,[row["inputs"][name] for row in cohort]))
                  for name,profile in zip(term["features"],term["profiles"])]
    drift_rows.sort(key=lambda row: row["psi"] or 0, reverse=True)
    return JsonResponse(dict(version=version, versions=versions, threshold=model["threshold"], n=len(cohort),
        checked=len(checks), unfamiliar=sum(d["unusual"] for d in checks), unstable=sum(d["disagreement"] for d in checks),
        flagged=sum(row["score"]>=row["cutoff"] for row in cohort), validation=scores,
        groups=groups, local=local, test=ref["test"], train=ref["train"], minimum=MIN_SAMPLE, drift=drift_rows))
