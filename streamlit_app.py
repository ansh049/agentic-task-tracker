"""Password-protected Streamlit task tracker backed by MongoDB."""

from __future__ import annotations

import logging
import os

import streamlit as st
from pymongo import MongoClient
from pymongo.errors import PyMongoError
from streamlit.errors import StreamlitSecretNotFoundError
from task_tracker.mongo_storage import MongoTaskStorage
from task_tracker.web_auth import verify_password

logger = logging.getLogger("task_tracker.web")


def _setting(name: str, default: str = "") -> str:
    try:
        value = st.secrets.get(name)
    except StreamlitSecretNotFoundError:
        value = None
    if value is None:
        value = os.getenv(name)
    return str(value).strip() if value is not None else default


@st.cache_resource
def _mongo_client(uri: str) -> MongoClient:
    client = MongoClient(uri)
    try:
        client.admin.command("ping")
    except (PyMongoError, ValueError):
        client.close()
        raise
    return client


def _login(expected_password: str) -> None:
    candidate = str(st.session_state.get("login_password", ""))
    st.session_state["authenticated"] = verify_password(candidate, expected_password)
    st.session_state["login_error"] = not st.session_state["authenticated"]
    st.session_state.pop("login_password", None)


def _logout() -> None:
    st.session_state["authenticated"] = False
    st.session_state["login_error"] = False


def _show_database_error(operation: str, error: Exception) -> None:
    logger.error("MongoDB task %s failed (%s).", operation, type(error).__name__)
    st.error(
        "MongoDB could not complete that operation. Check the connection string, "
        "database access, and Atlas network-access settings."
    )


def main() -> None:
    st.set_page_config(
        page_title="Task Tracker",
        page_icon="✅",
        layout="wide",
        initial_sidebar_state="collapsed",
    )
    st.markdown(
        """
        <style>
        :root {
            --ink: #17233b;
            --muted: #475569;
            --line: #e6ebf2;
            --accent: #3949c6;
            --surface: #ffffff;
        }
        [data-testid="stAppViewContainer"] {
            background: linear-gradient(180deg, #f5f7fc 0%, #fbfcfe 360px);
            color: var(--ink);
        }
        [data-testid="stMarkdownContainer"],
        [data-testid="stMarkdownContainer"] p,
        [data-testid="stMarkdownContainer"] li,
        [data-testid="stMarkdownContainer"] strong,
        [data-testid="stWidgetLabel"] p,
        [data-testid="stCaptionContainer"],
        [data-testid="stCaptionContainer"] p,
        label,
        input,
        textarea {
            color: var(--ink) !important;
        }
        [data-testid="stCaptionContainer"],
        [data-testid="stCaptionContainer"] p {
            color: var(--muted) !important;
        }
        input::placeholder,
        textarea::placeholder {
            color: #64748b !important;
            opacity: 1;
        }
        [data-testid="stMainBlockContainer"] {
            max-width: 1120px;
            padding-top: 2.5rem;
            padding-bottom: 4rem;
        }
        [data-testid="stHeader"] {
            background: transparent;
        }
        h1, h2, h3 {
            color: var(--ink);
            letter-spacing: -0.035em;
        }
        h1 {
            font-size: 2.8rem !important;
            margin-bottom: 0.15rem !important;
        }
        [data-testid="stCaptionContainer"] {
            color: var(--muted) !important;
        }
        [data-testid="stVerticalBlockBorderWrapper"] {
            background: var(--surface);
            border: 1px solid var(--line);
            border-radius: 18px;
            box-shadow: 0 8px 26px rgba(32, 48, 82, 0.045);
        }
        [data-testid="stTextInput"] [data-baseweb="input"],
        [data-testid="stTextInput"] input {
            background-color: #ffffff !important;
            border-radius: 10px;
            border-color: #dce3ee;
            min-height: 2.8rem;
            color: #17233b !important;
            -webkit-text-fill-color: #17233b !important;
            caret-color: #17233b;
        }
        [data-testid="stTextInput"] input:focus {
            border-color: var(--accent);
            box-shadow: 0 0 0 1px var(--accent);
        }
        [data-testid="stFormSubmitButton"] button {
            min-height: 2.8rem;
            border-radius: 10px;
            font-weight: 600;
        }
        [data-testid="stButton"] button {
            border-radius: 10px;
            font-weight: 600;
        }
        [data-testid="stFormSubmitButton"] button,
        [data-testid="stButton"] button[kind="primary"] {
            background-color: var(--accent) !important;
            border-color: var(--accent) !important;
            color: #ffffff !important;
        }
        [data-testid="stButton"] button:not([kind="primary"]) {
            background-color: #e8edff !important;
            border: 1px solid #c7d2fe !important;
            color: var(--ink) !important;
        }
        [data-testid="stButton"] button:not([kind="primary"]):hover {
            background-color: #dbe4ff !important;
            border-color: #a5b4fc !important;
        }
        [data-testid="stButton"] button p,
        [data-testid="stButton"] button span {
            color: inherit !important;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )

    app_password = _setting("APP_PASSWORD")
    mongo_uri = _setting("MONGODB_URI")
    database_name = _setting("MONGODB_DATABASE", "task_tracker")
    if not app_password:
        st.error("Configure APP_PASSWORD in Streamlit Secrets before using this app.")
        st.stop()
    if not mongo_uri:
        st.error("Configure MONGODB_URI in Streamlit Secrets before using this app.")
        st.stop()

    st.session_state.setdefault("authenticated", False)
    st.session_state.setdefault("login_error", False)
    if not st.session_state["authenticated"]:
        st.caption("YOUR PERSONAL WORKSPACE")
        st.title("Task Tracker")
        st.write("A calmer space to focus on what matters next.")
        with st.container(border=True):
            st.subheader("Welcome back")
            st.caption("Sign in to access your saved tasks.")
            with st.form("login_form"):
                st.text_input("App password", type="password", key="login_password")
                st.form_submit_button(
                    "Sign in",
                    type="primary",
                    use_container_width=True,
                    on_click=_login,
                    args=(app_password,),
                )
        if st.session_state["login_error"]:
            st.error("Incorrect password.")
        st.stop()

    with st.sidebar:
        st.caption("Your personal workspace")
        st.button("Log out", on_click=_logout)

    st.caption("YOUR PERSONAL WORKSPACE")
    st.title("Task Tracker")
    st.write("A calmer space to focus on what matters next.")

    try:
        client = _mongo_client(mongo_uri)
        storage = MongoTaskStorage(client[database_name]["tasks"])
    except (PyMongoError, ValueError) as error:
        _show_database_error("connection", error)
        st.stop()

    try:
        tasks = storage.list_tasks()
    except (PyMongoError, TypeError) as error:
        _show_database_error("list", error)
        st.stop()

    add_column, tasks_column = st.columns([0.85, 1.4], gap="large")
    with add_column:
        with st.container(border=True):
            st.caption("GET STARTED")
            st.subheader("Add a task")
            st.write("Capture a thought before it slips away.")
            with st.form("add_task_form", clear_on_submit=True):
                title = st.text_input(
                    "Task title",
                    max_chars=500,
                    placeholder="e.g. Plan the week",
                )
                submitted = st.form_submit_button(
                    "＋  Add task",
                    type="primary",
                    use_container_width=True,
                )
            if submitted:
                try:
                    storage.add_task(title)
                except ValueError as error:
                    st.error(str(error))
                except PyMongoError as error:
                    _show_database_error("insert", error)
                else:
                    st.rerun()

    with tasks_column:
        with st.container(border=True):
            st.caption("YOUR LIST")
            st.subheader("Tasks")
            if not tasks:
                st.info("No tasks yet. Add your first one to get started.")
            else:
                st.caption("Your saved tasks, ready when you are.")
                for task in tasks:
                    with st.container(border=True):
                        title_column, action_column = st.columns([5, 1.5], gap="medium")
                        title_column.write(f"**{task.title}**")
                        title_column.caption("Completed" if task.completed else "Up next")
                        if task.completed:
                            action_column.caption("✅ Done")
                        elif action_column.button(
                            "Complete",
                            key=f"complete_{task.id}",
                            use_container_width=True,
                        ):
                            try:
                                storage.complete_task(task.id)
                            except PyMongoError as error:
                                _show_database_error("update", error)
                            else:
                                st.rerun()


if __name__ == "__main__":
    main()
