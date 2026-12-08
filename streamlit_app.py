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
    st.set_page_config(page_title="Task Tracker", page_icon="✅")
    st.title("Task Tracker")
    st.caption("Your tasks are stored in MongoDB and persist across app restarts.")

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
        st.subheader("Sign in")
        with st.form("login_form"):
            st.text_input("App password", type="password", key="login_password")
            st.form_submit_button(
                "Sign in",
                on_click=_login,
                args=(app_password,),
            )
        if st.session_state["login_error"]:
            st.error("Incorrect password.")
        st.stop()

    with st.sidebar:
        st.caption("Single-owner task list")
        st.button("Log out", on_click=_logout)

    try:
        client = _mongo_client(mongo_uri)
        storage = MongoTaskStorage(client[database_name]["tasks"])
    except (PyMongoError, ValueError) as error:
        _show_database_error("connection", error)
        st.stop()

    st.subheader("Add a task")
    with st.form("add_task_form", clear_on_submit=True):
        title = st.text_input("Task title", max_chars=500)
        submitted = st.form_submit_button("Add task")
    if submitted:
        try:
            storage.add_task(title)
        except ValueError as error:
            st.error(str(error))
        except PyMongoError as error:
            _show_database_error("insert", error)
        else:
            st.rerun()

    st.subheader("Your tasks")
    try:
        tasks = storage.list_tasks()
    except (PyMongoError, TypeError) as error:
        _show_database_error("list", error)
        st.stop()

    if not tasks:
        st.info("No tasks yet. Add one above.")
        return

    for task in tasks:
        title_column, action_column = st.columns([5, 1])
        title_column.write(f"{'✅' if task.completed else '⬜'} {task.title}")
        if task.completed:
            action_column.caption("Done")
        elif action_column.button("Complete", key=f"complete_{task.id}"):
            try:
                storage.complete_task(task.id)
            except PyMongoError as error:
                _show_database_error("update", error)
            else:
                st.rerun()


if __name__ == "__main__":
    main()
