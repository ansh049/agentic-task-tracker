# Task Tracker

A small Python task tracker with a command-line interface and a password-protected Streamlit web app. The hosted app uses MongoDB so tasks persist across restarts.

## Features
- Add tasks with a valid non-empty title and automatic incremental IDs.
- List all tasks showing their current status (pending/completed) and unique ID.
- Mark existing tasks as complete by ID.
- Robust input validation and JSON file persistence for the CLI.
- MongoDB-backed storage for the hosted web app.
- Password-protected single-owner web access.

## Usage

Add a task:
```bash
python -m task_tracker.cli add "Buy groceries"
```

List tasks:
```bash
python -m task_tracker.cli list
```

Complete a task:
```bash
python -m task_tracker.cli complete 1
```

## Run the web app locally

Use Python 3.11 or newer. From the project root in PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
New-Item -ItemType Directory -Force .streamlit
Copy-Item .streamlit\secrets.example.toml .streamlit\secrets.toml
notepad .streamlit\secrets.toml
python -m streamlit run streamlit_app.py
```

In `.streamlit\secrets.toml`, replace the example password and MongoDB URI with your own values. Never commit that file. The `.gitignore` excludes it.

## Deploy on Streamlit Community Cloud

1. Create a MongoDB Atlas cluster and a database user with read/write access only to the `task_tracker` database.
2. Copy the Atlas connection string. Replace its username/password placeholders and URL-encode special characters in credentials.
3. Configure Atlas Network Access to allow the Streamlit app to connect. Streamlit Cloud egress addresses can change; if you use Atlas's `0.0.0.0/0` allowlist, protect it with a strong database password and least-privilege database user. Do not use an administrative database account.
4. Open [Streamlit Community Cloud](https://share.streamlit.io/), create an app from `ansh049/agentic-task-tracker`, branch `main`, entry point `streamlit_app.py`.
5. In the app's **Settings → Secrets**, add:

   ```toml
   APP_PASSWORD = "your-long-random-app-password"
   MONGODB_URI = "mongodb+srv://..."
   MONGODB_DATABASE = "task_tracker"
   ```

6. Save the settings and deploy/reboot the app. Open its Streamlit URL and sign in with `APP_PASSWORD`.

The app uses one shared password and one task list; anyone who has the password can see and modify those tasks. Do not use it for confidential data or multiple independent users. Keep `MONGODB_URI` and `APP_PASSWORD` in Streamlit Secrets (or local ignored secrets), not in GitHub, source code, or chat. The app reuses one cached MongoDB client with the driver's default pool settings; no workload-specific pool tuning is applied.

## Running Tests
```bash
python -m pytest -q
```
