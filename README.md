# TrinityEd — An Explainable AI Framework for Student Dropout Prediction and Early Intervention

**SHAP explanations · Counterfactual analysis · Mentor-led support plans**

TrinityEd helps mentors decide which students to check in with, understand what influenced a risk score, and follow up on an agreed support plan. Students can review their academic progress, attendance and fees, access learning resources, and request counselling.

Built by **Team BytesOfHope** for **Smart India Hackathon 2025**. The Django app uses a macOS-inspired interface with resizable windows and a shared dock.

[Hosted demo](https://trinityed.onrender.com/) · [Quick start](#quick-start) · [Mentor walkthrough](#mentor-walkthrough) · [Model results](#model-results) · [Testing and retraining](#testing-and-retraining) · [Backend guide](BACKEND.md)

![Semester 1 example showing academic inputs, a live score of 78.06 and the strongest SHAP contributions](docs/screenshots/screening.png)

## Model results

TrinityEd uses two scikit-learn gradient boosting classifiers. The first scores students after semester 1. The second uses both semesters. Each score ranges from 0 to 100. A score at or above the model’s cutoff flags the record for mentor review.

| Inputs available | Features | Review cutoff | Accuracy | Dropout recall | Precision | F1 | ROC AUC |
|---|---:|---:|---:|---:|---:|---:|---:|
| Semester 1 | 11 | 36 | 83.05% | 75.35% | 72.79% | 74.05% | 0.889 |
| Semesters 1 and 2 | 17 | 37 | 85.65% | 77.46% | 77.74% | 77.60% | 0.905 |

On the **885 UCI test records**, the semester 2 model identified **220 of 284** recorded dropouts. It missed 64 and flagged 63 students who graduated or were still enrolled. A classifier that never flags anyone would achieve 67.91% accuracy and zero dropout recall.

### Data and evaluation

- **Source** — [Predict Students’ Dropout and Academic Success](https://doi.org/10.24432/C5MC89), UCI Machine Learning Repository, dataset 697, CC BY 4.0.
- **Target** — Dropout is the positive class. Graduate and enrolled at normal course duration form the negative class. Eventual graduation is outside the scope of this prediction.
- **Split** — 4,424 records, with 3,539 for training and 885 for testing. Both models use the same split, stratified by the three original labels with seed 42.
- **Selection** — Five-fold out-of-fold predictions guide the choice of tree configuration and cutoff. The search prioritizes recall while enforcing an accuracy floor. See the [training code](TrinityEd_project/optimize_dropout.py) and [saved results](TrinityEd_project/ml_models/optimized_results.json).

> **Interpretation matters.** The benchmark split was reused during development. The dataset lacks exit dates, so it may include students who had already left by screening time. Evaluate performance and subgroup gaps on a later local cohort before relying on these scores. Use flags to initiate human review.

## Quick start

Use Python 3.13 and Git. The app runs locally with SQLite. Screening and explanations run on the server without an external AI key.

```sh
git clone https://github.com/appalla-karthik/TrinityEd.git
cd TrinityEd
```

If you already have the source, start at the repository root. Create a fresh environment instead of reusing the machine-specific `VE` directory.

**Windows PowerShell**

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r TrinityEd_project/requirements.txt
Set-Location TrinityEd_project
```

**macOS or Linux**

```bash
python3.13 -m venv .venv
source .venv/bin/activate
python -m pip install -r TrinityEd_project/requirements.txt
cd TrinityEd_project
```

**Run Django** from `TrinityEd_project/` with the environment active. If the model or reports are missing, follow [Testing and retraining](#testing-and-retraining) to build them.

```sh
python manage.py migrate
python manage.py check
python manage.py createsuperuser
python manage.py runserver 127.0.0.1:8000
```

1. Sign in to [Django admin](http://127.0.0.1:8000/admin/) with the superuser you just created.
2. Under **Users**, add a separate user and select **Mentor/Counselor** in the role field. Save the user and sign out.
3. [Sign in as the mentor](http://127.0.0.1:8000/accounts/login/) and open the [Mentor Dashboard](http://127.0.0.1:8000/mentor_dashboard/). The built-in example works without a student record.
4. To try the student experience, use [public signup](http://127.0.0.1:8000/accounts/signup/) with a separate account. Signup creates a student profile.

## Mentor walkthrough

### 1. Screen a student and explain the result

Choose **Screen student → Try example**. Editing a complete set of inputs refreshes the score and explanation. The example leaves student records and alerts unchanged.

| Input group | What to enter |
|---|---|
| Enrollment | Admission and prior qualification grades out of 200, tuition status, debt and scholarship at enrollment |
| Semester 1 | Units credited, units enrolled, number of evaluations, units passed, mean grade out of 20 and units without evaluation |
| Semester 2 | Supply all six corresponding values to switch models, or leave all six blank |

Enter zero only when it was observed. Students without a saved academic snapshot remain unscored. Attendance, dashboard GPA and the current fee balance cannot substitute for the model inputs.

Open **SHAP waterfall** to see how each feature moves the prediction away from the training baseline. Contributions are in log-odds. Adding them to the baseline and applying the logistic function recovers the model score before scaling to 100. **Model checks** shows how five training-fold refits scored the inputs and warns about unfamiliar values.

For a real student, **Save record & update alerts** updates the internal review flag and records a changed screening. For batches, use **Import CSV → Download CSV template**. Keep the template headers, use numeric student IDs, and preview the entire file before saving. Each UTF-8 upload supports up to 500 rows and 1 MB.

### 2. Explore counterfactuals

In the example, open **Counterfactual AI**, set **Score below** to **30**, then select **Find paths**.

| Scenario | Units passed | Mean grade / 20 | Model score / 100 |
|---|---:|---:|---:|
| Original example | 2 | 11 | 78.06 |
| Minimum change | 4 | 14 | 26.28 |
| Alternative with grade unchanged | 5 | 11 | 19.42 |

The search varies only the latest semester’s passes and grade. It ranks qualifying inputs by the sum of extra passes divided by enrolled units and grade gain divided by 20. The results describe hypothetical model inputs. They do not change a record or establish that a particular action prevents dropout.

### 3. Review changes and plan support

**Risk Evolution Timeline** shows saved scores, cutoffs and model versions in save order. Select a point to inspect changed inputs. Direct SHAP comparisons require the same semester and model version. Previews and unchanged saves add no points.

**Intervention Engine** uses explicit rules and available evidence to suggest academic recovery, tutoring, attendance support, counselling or financial assistance. Mentors can edit the action, set a follow-up date, start a plan and record a review. The queue shows overdue follow-ups, those due today and upcoming work. A comparable later screening can show a score change, but cannot establish the plan’s causal effect. Plans stay internal and send no external messages.

### 4. Inspect the models

| ML Analytics Lab tab | What to explore |
|---|---|
| **Performance** | Move the cutoff slider to explore the confusion matrix and precision–recall trade-off. Live alerts keep their original cutoff. |
| **Validation** | Compare gradient boosting, histogram boosting, random forest and logistic regression at a common 50/100 cutoff. Inspect five-fold F1, calibration and Brier score. |
| **Validation → Model checks** | Review subgroup metrics, data drift, verified local results and model versions. Local accuracy requires 30 eligible outcomes. |
| **Features** | Explore SHAP contribution distributions and the training-set correlation heatmap. |

<details>
<summary>View screenshots of the mentor tools</summary>

### Counterfactual AI

![Two alternative academic scenarios below a target score of 30](docs/screenshots/counterfactuals.png)

### Risk Evolution Timeline

![Example timeline with five screenings and a selected semester 1 record](docs/screenshots/timeline.png)

### Intervention Engine

![Mentor reviewing counselling and academic support suggestions for a fictional student](docs/screenshots/interventions.png)

### ML Analytics Lab

![Semester 2 performance with the threshold slider, confusion matrix, ROC and precision–recall curves](docs/screenshots/analytics.png)

</details>

## Testing and retraining

Run these commands from `TrinityEd_project/` with your virtual environment active. The application uses Django 5.2, SQLite, JavaScript, Tailwind CSS and Chart.js. Offline training uses pandas, NumPy and scikit-learn. See the [Python requirements](TrinityEd_project/requirements.txt) and [frontend dependencies](TrinityEd_project/package.json).

| File under `ml_models/` | Purpose |
|---|---|
| `dropout.json` | Portable trees, thresholds and aggregate SHAP references for both semesters |
| `optimized_results.json` | Selected training parameters and evaluation metrics |
| `analytics.json` | Curves, cutoff results, classifier comparisons and feature summaries |
| `monitoring.json` | Training distributions, fold refits and subgroup reference results |

With the model and reports present, run the application tests.

```sh
python manage.py check
python manage.py test
```

To verify or rebuild the models, download the [original UCI archive](https://archive.ics.uci.edu/static/public/697/predict+students+dropout+and+academic+success.zip) to `ml_models/uci697.zip` without extracting it. The scripts verify the archive checksum. With the archive and existing model present, run `python verify_dropout.py` to replay both semesters and check SHAP reconstruction on all 1,770 predictions.

To build missing files or intentionally replace the model and reports, run the following in order.

```sh
python manage.py train_risk
python verify_dropout.py
python manage.py test
```

Restart Django after rebuilding. On a database with existing academic snapshots, `python manage.py sync_risk_alerts` updates internal alerts and records changed evaluations using the current time. It cannot reconstruct past records that were overwritten before history tracking began.

## Configuration

Use environment variables or a local `TrinityEd_project/.env.local` file. Keep credentials, student data and database backups out of Git.

| Setting | Purpose |
|---|---|
| `DJANGO_SECRET_KEY` | Stable signing key for sessions and previews. Debug mode generates a temporary key if omitted. |
| `DJANGO_DEBUG`, `DJANGO_ALLOWED_HOSTS` | Use `0` for debug outside development and specify allowed hosts as a comma-separated list. |
| `GEMINI_API_KEY` | Optional chatbot integration. The dropout models run independently. |
| `EMAIL_HOST`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD` | Optional SMTP configuration for account email. Screening alerts appear inside TrinityEd. |

Before sharing a checkout, review any previously tracked environment files, databases, backups and uploads. Ignore rules do not remove files from Git history.

See [BACKEND.md](BACKEND.md) for CSV conventions, SHAP calculations, training commands, model checks and desktop controls.
