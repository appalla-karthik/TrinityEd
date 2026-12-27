# TrinityEd local backend

Use Python 3.13 from PowerShell in the repository root. The checked-in VE directory is machine-specific. Use a separate environment.

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r .\TrinityEd_project\requirements.txt
Set-Location TrinityEd_project
$python = '..\.venv\Scripts\python.exe'
$env:PYTHONDONTWRITEBYTECODE = '1'
& $python manage.py migrate
& $python manage.py check
& $python manage.py test
& $python manage.py runserver 127.0.0.1:8000
```

For this workspace the environment and model already exist. Use this root command to start the server.

```powershell
.\.venv\Scripts\python.exe -B .\TrinityEd_project\manage.py runserver 127.0.0.1:8000
```

## Semester screening

The integrated artifact is TrinityEd_project/ml_models/dropout.json. Django reads it directly without loading a pickle. Run migrations before starting the app. The screening panel uses the existing AcademicSnapshot table.

Open **Mentor Dashboard → Screen student → Try example** for a preview that cannot be saved. Select a student for a real assessment. Editing complete inputs updates the prediction and SHAP explanation. **Save record & update alerts** is the only write in this panel. A preview expires after 15 minutes. Reopen the student if someone else changed the record. The Django admin Student form also supports manual entry.

For a batch, choose **Import CSV → Download CSV template**. Keep every header. Use the numeric student ID shown under Individual, one row per student, and Yes/No, True/False or 1/0 for the three financial flags. Use UTF-8, up to 500 rows and 1 MB. Preview checks the whole file. Save rechecks the data, model and previous records and applies the batch in one transaction. Include existing semester two values when updating a two-semester record.

* Enter admission and prior qualification grades on a 0–200 scale. Select tuition status, debt and scholarship from the enrollment snapshot. Never use later payment information.
* For semester one enter units credited, enrolled, evaluated (number of evaluations), approved, mean grade (0–20) and units without evaluations. Supply all six semester two fields to switch to the second model. Zero means an observed zero. A missing semester two must be entirely blank.
* Profiles without a snapshot remain unscored. The student attendance percentage, 0–10 GPA, fee ledger and manual is_at_risk flag do not substitute for these inputs. No historical student labels are overwritten.
* Saving the snapshot refreshes the internal alert. Deleting a snapshot closes it. Read status is shared by staff. The overview shows external UCI results and semester two split importance.

### Reading and verifying SHAP

The individual view shows the biggest positive and negative contributions, a waterfall, all factors and a comparison with a saved record from the same semester. The baseline is the mean raw model output across the 3,539 training examples. Add the signed contributions to it and apply the sigmoid to recover the model score on a 0–1 scale. The UI multiplies by 100 and rounds for display. Contributions are in log-odds, not percentage points. They explain the model's associations and cannot establish what would cause a student to stay or leave.

The exporter stores counts for subsets of each tree path, including repeated splits on the same variable. The runtime uses these counts to compute exact empirical interventional SHAP without loading training rows. Global SHAP ranks mean absolute contributions across 885 UCI test records per semester. This is distinct from the overview chart of split importance.

With the original archive available, run `..\.venv\Scripts\python.exe -B verify_dropout.py` from TrinityEd_project to check the reference counts, predictions, SHAP reconstruction and global means for both semesters. The training command below regenerates the SHAP data with the models. Restart Django after replacing the artifact.

To retrain, first download the archive using the command below. Run these commands from TrinityEd_project. The second updates internal alerts after bulk edits or retraining. No external notifications are sent.

```powershell
..\.venv\Scripts\python.exe -B manage.py train_risk
..\.venv\Scripts\python.exe -B manage.py sync_risk_alerts
```

## Configuration

Use TrinityEd_project/.env.local or process environment variables. Keep secrets outside Git. Set DJANGO_SECRET_KEY for stable sessions. Without it debug mode creates a temporary key. Set DJANGO_DEBUG=0 and DJANGO_ALLOWED_HOSTS for deployment. Configure GEMINI_API_KEY and EMAIL_HOST_USER / EMAIL_HOST_PASSWORD separately if needed. Without credentials the app skips welcome emails and chatbot requests return 503. Student signup creates a student immediately. Mentor signup creates an inactive application. Only administrators can approve mentors or allocate students.

Earlier commits include an environment file, a database and backups. These files are excluded from the current checkout. Rotate previously committed credentials and review historical data and uploads before sharing or deploying. Untracking files does not erase older commits.

### Render demo

Use `TrinityEd_project` as the service root so Gunicorn loads `gunicorn.conf.py`. Run `pip install -r requirements.txt && python manage.py collectstatic --noinput` during the build. Start the service with `gunicorn TrinityEd_project.wsgi:application --bind 0.0.0.0:$PORT --timeout 60`.

On Render, Gunicorn runs `python manage.py migrate --noinput` before starting workers. A failed migration stops startup. Debug mode defaults to off. Set a stable `DJANGO_SECRET_KEY` in Render to keep signatures valid across restarts. Otherwise the workers share a temporary key for that Gunicorn process.

The free service uses ephemeral SQLite storage. Restarts, spin-downs and deploys can erase accounts and uploads. Migrations recreate the schema only. Use persistent storage before collecting real student data.

## UCI dropout benchmark

Source [Predict Students' Dropout and Academic Success](https://doi.org/10.24432/C5MC89), UCI Machine Learning Repository, CC BY 4.0. Download the original archive from the repository root if absent, then run the separate benchmark.

```powershell
Invoke-WebRequest -Uri 'https://archive.ics.uci.edu/static/public/697/predict+students+dropout+and+academic+success.zip' -OutFile 'TrinityEd_project/ml_models/uci697.zip'
.\.venv\Scripts\python.exe -B TrinityEd_project/benchmark_dropout.py
```

The script checks the archive hash and evaluates two observation windows on the same 885 held-out students. The split preserves the original three labels. Dropout is positive. Graduate and still enrolled at the normal course duration are negative. This does not predict eventual graduation. Each model uses prior grades and academic unit counts and grades available by its semester. The dataset has no exit dates to exclude students who had already left by then. Scores may therefore overstate prospective early-warning performance.

Five-fold F1 on the 3,539 training records selected histogram gradient boosting over logistic regression and random forest in both windows. The default 0.5 cutoff gave 82.15% accuracy and 62.32% dropout recall after semester one, and 83.95% accuracy and 65.14% recall after semester two. Always predicting no dropout scores 67.91% accuracy. See TrinityEd_project/ml_models/uci697_results.json for features and counts. The baseline joblib files are offline references only.

## Optimized models

The integrated models add tuition, debtor and scholarship flags to the baseline features. optimize_dropout.py compares three gradient boosting configurations and thresholds from 0.25 through 0.55 on five-fold out-of-fold predictions. It maximizes recall subject to improving baseline recall and keeping accuracy at least as high as the baseline and within 0.7 percentage points of the best candidate. Test metrics in ml_models/optimized_results.json use the same previously examined split. They measure the combined change in features, algorithm and cutoff. They are not an independent deployment estimate.

| Semester | Review cutoff | Accuracy | Recall | Precision | False alarms | Missed |
|---|---|---|---|---|---|---|
| 1 | 0.36 | 83.05% | 75.35% | 72.79% | 80 | 70 |
| 2 | 0.37 | 85.65% | 77.46% | 77.74% | 63 | 64 |

Use scores for human review only. Confirm financial data was available at the prediction time. Validate calibration, recall, false alarms and subgroup disparities on a later local cohort before acting on scores.

## Counterfactual AI

In **Mentor Dashboard → Screen student**, load a saved record or a preview, then open **Counterfactual AI** below the score. The target defaults to that semester's review cutoff. Choose a whole score from 1 to 99. The search uses the unrounded model score and requires it to be strictly below the target. It never saves a snapshot or changes an alert.

Only passes and mean grade in the last observed semester can increase. Either can be locked. Additional passes cannot exceed enrollment minus unevaluated units or the count of evaluations. The engine considers the current grade and higher half-point grades on the 10–20 scale, with at least one pass. Pass counts within the same tree-split interval yield identical predictions, so only the cheapest integer in that interval needs scoring for each grade.

Minimum change means the smallest sum of extra passes divided by enrolled units and grade increase divided by 20, with ties broken by fewer changes and then lower score. The defaults are modeling choices. Confirm grade rules and feasibility locally. The tool describes alternate inputs to the current model. It cannot establish that a specific action would prevent dropout or that a completed semester can be changed.

## ML Analytics Lab

Open **Mentor Dashboard → ML Analytics Lab**. The benchmark charts use the same UCI split as the deployed models. Validation > Model checks also shows local screening and outcome metrics separately.

* Performance displays the deployed classifier at the selected threshold. The slider explores 99 cutoffs without altering screening. A dash for precision means no positive predictions. ROC AUC and average precision use the full ranking.
* Validation compares four classifiers using the same features and a 0.50 cutoff. Each has five stratified training folds, then a full training fit for the test metrics. The selected gradient boosting parameters were already tuned on this training set. Treat these comparisons as descriptive. Calibration uses nonempty bins of width 0.1 on the held-out set. The Brier score measures mean squared probability error.
* Features shows SHAP contribution quantiles and mean absolute contributions on the test set. The Pearson heatmap uses only training inputs.

From TrinityEd_project, run `..\.venv\Scripts\python.exe -B build_lab.py` to rebuild ml_models/analytics.json from the original archive, dropout.json and optimized_results.json. The model checksum must match for Django to serve the report. The `train_risk` command also rebuilds it. Reopen the dashboard after rebuilding. Run `..\.venv\Scripts\python.exe -B manage.py test` to check both tools.

## Timeline and Intervention Engine

Run `manage.py migrate` before opening the new tools. The first saved screening creates an event. A changed record or model version creates another event. Unchanged saves, previews and counterfactuals do not add points. Run `manage.py sync_risk_alerts` to capture pre-existing snapshots or rescore after retraining. This records the current evaluation time and cannot recover prior overwritten scores. Deleting a snapshot removes its history and verified outcome. Intervention plans remain with the student until student deletion.

The **Risk Evolution Timeline** shows scores in save order. Select a record to see its input changes, model version and review cutoff. SHAP differences appear only within the same semester and model version. The example is illustrative and never saved.

The **Intervention Engine** offers editable internal plans. It uses explicit rules, with positive SHAP evidence from the last saved screening when available. Rules include unpassed units, mean grade below 12/20, missing evaluations, debt or tuition flags at enrollment, unfamiliar model inputs and inconsistent refits. Other triggers include a counselling request, two absences in the last ten register entries or a mark below 60% in the last five tests. Confirm the need with the student. A check-in is available even without a screening. Thresholds and follow-up intervals are adjustable design choices, not validated intervention policies.

Creating a plan assigns the current staff member. Only its owner or an administrator can update it. Follow-ups use calendar dates in UTC. The dashboard queue shows open plans, including overdue follow-ups. No email or appointment is sent or created. Starting a plan captures the latest screening as its baseline. Review freezes the latest available score and mentor assessment. A change is shown only if the follow-up is later than plan start and comparable to baseline by semester and model version. Observed changes do not measure causal effectiveness.

### Model checks inside ML Analytics Lab

Open **Validation → Model checks** for the selected semester. Build monitoring.json with `..\.venv\Scripts\python.exe -B build_monitoring.py` from TrinityEd_project. The train_risk command also rebuilds the reference. Per-record checks show the range and flag disagreement across five training-fold refits. This measures training sensitivity. Unfamiliar inputs are outside a training feature range or beyond the 99th percentile of standardized nearest-centroid distances for 24 training clusters.

Fairness uses UCI test groups and the deployed cutoff, with raw gender codes preserved. Local metrics are separate. Local drift uses one latest save per student, semester and active version within the date range. PSI uses training bins and a half-count adjustment. PSI and local accuracy require at least 30 eligible observations. Enter confirmed outcomes at normal course duration in the timeline. Only prior-day or earlier predictions qualify. The scholarship breakdown requires 30 outcomes per group. Small cohorts and selective labels limit inference. The deployment history displays version IDs for recorded scores.

## Signed-in windows

The shared title bar uses templates/window_titlebar.html and static/desktop/window.{css,js}. To rebuild the local Tailwind utilities and vendor assets after changing utility classes, run `npm ci --ignore-scripts` then `npm run build` from TrinityEd_project. The compiled files are checked in so running Django needs no frontend build.

Click the window title or hover on green for layout options. Double-click the title bar to toggle zoom. Drag to the top or sides to snap. Alt+Up, Alt+Down and Alt+M maximize, restore and minimize. Click a dock app to launch or focus its window. The filled dot indicates the active app, dim dots indicate other open windows and hollow dots indicate minimized windows. The dock hides on maximize and returns at the bottom edge. Escape restores the last hidden window when none are open.

The first page renders normally. The desktop opens additional Django views in same-origin frames so their forms, scroll positions and chart instances survive switching. The shell manages position, stacking and dock state in memory. Reloading the top-level page or logging out ends that desktop session. Only app views opt into SAMEORIGIN framing. The app shell and dock are in static/desktop/workspace.js and dock.js.

### Mentor registration and assignment

1. Apply through `/accounts/signup/mentor/`. Supply your institution, department and work email. Signing in with the correct credentials displays pending or declined status. There is no automatic email verification.
2. As an app admin or Django superuser, open **Manage mentors** on the dashboard or go to `/accounts/mentoring/`. Verify the applicant independently, then approve or decline. The application records the reviewer and decision time. Approval enables sign-in.
3. In **Student assignments**, search by name or ID. Choose an active mentor and save. New and existing students start unassigned. One mentor can supervise many students. Choosing another mentor transfers access. Choose **Unassigned** to remove access.
4. **My Students** and individual screening, alerts, reporting and support tools follow the current assignment. An admin can still see all students. Previously booked sessions keep their original mentor. New bookings use the assigned mentor. Existing intervention plans keep their owner and can also be managed by the administrator.

For local administration run `python manage.py createsuperuser`. For a fresh Render demo, the optional `TRINITY_REVIEWER_HASH` variable accepts a Django password hash. On startup, `bootstrap_reviewer` creates an app-only admin named `trinity_reviewer` if missing. It does not grant Django staff permissions or replace an existing password. Keep the credential outside Git. Free SQLite storage can lose applications and assignments on restart.
