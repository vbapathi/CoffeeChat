import streamlit as st
import random
import csv
import io
import zipfile
import hashlib
import os
from datetime import datetime, date, time, timedelta
from itertools import combinations
from typing import List, Dict, Tuple, Set
import pandas as pd

st.set_page_config(page_title="Coffee Chat", page_icon="☕", layout="wide")

APP_TITLE = "☕ Coffee Chat"
HISTORY_FILE = "coffee_chat_history.csv"


def normalize_email(value: str) -> str:
    return (value or "").strip().lower()


def guess_column(df: pd.DataFrame, candidates: List[str]) -> str:
    lower_cols = {c.lower(): c for c in df.columns}
    for cand in candidates:
        if cand.lower() in lower_cols:
            return lower_cols[cand.lower()]
    return ""


def read_participants_from_csv(file) -> List[Dict[str, str]]:
    try:
        df = pd.read_csv(file)
    except Exception:
        file.seek(0)
        df = pd.read_csv(file, sep=";")
    name_col = guess_column(df, ["name", "full name", "participant", "person"])
    email_col = guess_column(df, ["email", "mail", "e-mail", "e mail"])
    if not name_col or not email_col:
        return []
    participants: List[Dict[str, str]] = []
    for _, row in df.iterrows():
        name = str(row[name_col]).strip()
        email = normalize_email(str(row[email_col]))
        if name and email:
            participants.append({"name": name, "email": email})
    return participants


def sanitize_filename(value: str) -> str:
    safe = "".join(ch if ch.isalnum() or ch in ("-", "_") else "_" for ch in value)
    return safe.strip("_") or "file"


def format_ics_dt(dt_utc: datetime) -> str:
    return dt_utc.strftime("%Y%m%dT%H%M%SZ")


def build_ics_for_group(
    group: List[Dict[str, str]],
    start_local: datetime,
    duration_minutes: int,
    utc_offset_hours: float,
    title: str,
    description: str,
    location: str,
) -> str:
    offset = timedelta(minutes=int(utc_offset_hours * 60))
    start_utc = start_local - offset
    end_utc = start_utc + timedelta(minutes=duration_minutes)
    dtstamp = datetime.utcnow()
    uid_seed = f"{title}|{start_utc.isoformat()}|" + "|".join(sorted([p['email'] for p in group]))
    uid = hashlib.sha1(uid_seed.encode("utf-8")).hexdigest() + "@coffeechat"
    lines = []
    lines.append("BEGIN:VCALENDAR")
    lines.append("VERSION:2.0")
    lines.append("PRODID:-//CoffeeChat//EN")
    lines.append("METHOD:REQUEST")
    lines.append("BEGIN:VEVENT")
    lines.append(f"UID:{uid}")
    lines.append(f"DTSTAMP:{format_ics_dt(dtstamp)}")
    lines.append(f"DTSTART:{format_ics_dt(start_utc)}")
    lines.append(f"DTEND:{format_ics_dt(end_utc)}")
    lines.append(f"SUMMARY:{title}")
    if description:
        # Fold long DESCRIPTION per RFC by simple replacement of newlines
        safe_desc = description.replace("\r", "").replace("\n", "\\n")
        lines.append(f"DESCRIPTION:{safe_desc}")
    if location:
        lines.append(f"LOCATION:{location}")
    for person in group:
        cn = person["name"].replace(",", "")
        email = person["email"]
        lines.append(f"ATTENDEE;CN={cn};ROLE=REQ-PARTICIPANT:MAILTO:{email}")
    # Organizer is optional; omit to avoid leaking an address
    lines.append("END:VEVENT")
    lines.append("END:VCALENDAR")
    return "\r\n".join(lines) + "\r\n"


def list_pair_edges(group: List[Dict[str, str]]) -> Set[Tuple[str, str]]:
    emails = [normalize_email(p["email"]) for p in group]
    edges = set()
    for a, b in combinations(sorted(set(emails)), 2):
        edges.add((a, b))
    return edges


def load_recent_avoid_pairs(history_path: str, sessions_back: int) -> Set[Tuple[str, str]]:
    if not os.path.exists(history_path):
        return set()
    try:
        df = pd.read_csv(history_path)
    except Exception:
        return set()
    if df.empty:
        return set()
    if "session_id" not in df.columns or "pair" not in df.columns:
        return set()
    # Keep only last N sessions
    last_sessions = list(df["session_id"].dropna().unique())[-sessions_back:]
    recent = df[df["session_id"].isin(last_sessions)]
    avoid: Set[Tuple[str, str]] = set()
    for entry in recent["pair"].dropna().tolist():
        items = [normalize_email(x) for x in str(entry).split("|") if x]
        if len(items) == 2:
            a, b = sorted(items)
            avoid.add((a, b))
    return avoid


def create_groups_with_avoidance(
    participants: List[Dict[str, str]],
    group_size: int,
    avoid_pairs: Set[Tuple[str, str]],
    max_attempts: int = 1500,
) -> List[List[Dict[str, str]]]:
    if len(participants) < 2:
        return [participants[:]]
    best_groups: List[List[Dict[str, str]]] = []
    best_conflicts = None
    for _ in range(max_attempts):
        shuffled = participants[:]
        random.shuffle(shuffled)
        groups: List[List[Dict[str, str]]] = []
        idx = 0
        while idx < len(shuffled):
            remaining = len(shuffled) - idx
            if remaining == 1 and groups:
                groups[-1].append(shuffled[idx])
                idx += 1
            else:
                size = group_size if remaining >= group_size else remaining
                groups.append(shuffled[idx : idx + size])
                idx += size
        # Compute conflicts
        conflicts = 0
        for g in groups:
            for edge in list_pair_edges(g):
                if edge in avoid_pairs:
                    conflicts += 1
        if best_conflicts is None or conflicts < best_conflicts:
            best_conflicts = conflicts
            best_groups = groups
            if best_conflicts == 0:
                break
    return best_groups


def write_history(groups: List[List[Dict[str, str]]], session_id: str, history_path: str) -> None:
    rows = []
    ts = datetime.utcnow().isoformat()
    for idx, g in enumerate(groups, start=1):
        edges = list_pair_edges(g)
        for a, b in sorted(edges):
            rows.append({"timestamp_utc": ts, "session_id": session_id, "group_index": idx, "pair": f"{a}|{b}"})
    df = pd.DataFrame(rows)
    if os.path.exists(history_path):
        try:
            existing = pd.read_csv(history_path)
            df = pd.concat([existing, df], ignore_index=True)
        except Exception:
            pass
    df.to_csv(history_path, index=False)


def build_zip_for_groups(
    groups: List[List[Dict[str, str]]],
    start_local: datetime,
    duration_minutes: int,
    utc_offset_hours: float,
    title: str,
    description: str,
    location: str,
) -> bytes:
    mem = io.BytesIO()
    with zipfile.ZipFile(mem, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        for idx, group in enumerate(groups, start=1):
            ics = build_ics_for_group(group, start_local, duration_minutes, utc_offset_hours, title, description, location)
            names = "_".join([sanitize_filename(p["name"]) for p in group])[:60] or f"group_{idx}"
            fname = f"group_{idx}_{names}.ics"
            zf.writestr(fname, ics)
    mem.seek(0)
    return mem.read()


if "participants" not in st.session_state:
    st.session_state.participants: List[Dict[str, str]] = []

st.title(APP_TITLE)
st.caption("Create fair, randomized coffee chat groups, export CSV, and generate calendar invites.")

with st.sidebar:
    st.subheader("Participants")
    uploaded = st.file_uploader("Upload CSV (Name, Email)", type=["csv"])
    if uploaded is not None:
        new_people = read_participants_from_csv(uploaded)
        if new_people:
            # Merge, dedupe by email
            merged = {normalize_email(p["email"]): {"name": p["name"], "email": normalize_email(p["email"])} for p in st.session_state.participants}
            for p in new_people:
                merged[normalize_email(p["email"])] = {"name": p["name"], "email": normalize_email(p["email"])}
            st.session_state.participants = list(merged.values())
            st.success(f"Loaded {len(new_people)} participants from CSV.")
        else:
            st.warning("Could not detect columns. Include 'Name' and 'Email'.")
    with st.form("manual_add"):
        c1, c2 = st.columns(2)
        name_inp = c1.text_input("Name")
        email_inp = c2.text_input("Email")
        add_clicked = st.form_submit_button("Add participant")
        if add_clicked:
            name_inp = (name_inp or "").strip()
            email_inp = normalize_email(email_inp or "")
            if not name_inp or not email_inp or "@" not in email_inp:
                st.error("Provide a valid name and email.")
            else:
                # Dedupe by email
                existing = {normalize_email(p["email"]) for p in st.session_state.participants}
                if email_inp in existing:
                    st.info("Email already exists; updated the name.")
                    st.session_state.participants = [
                        {"name": name_inp if normalize_email(p["email"]) == email_inp else p["name"], "email": p["email"]}
                        for p in st.session_state.participants
                    ]
                else:
                    st.session_state.participants.append({"name": name_inp, "email": email_inp})
    if st.button("Clear all"):
        st.session_state.participants = []
        st.info("Cleared participants.")

st.write(f"Current participants: {len(st.session_state.participants)}")
if st.session_state.participants:
    st.dataframe(pd.DataFrame(st.session_state.participants), use_container_width=True, hide_index=True)
else:
    st.info("Add participants via CSV upload or manually in the sidebar.")

st.markdown("---")
st.subheader("Settings")
c1, c2, c3, c4 = st.columns([1, 1, 1, 1])
group_size = int(c1.slider("Group size", min_value=2, max_value=4, value=2, step=1))
meeting_date = c2.date_input("Date", value=date.today())
meeting_time = c3.time_input("Start time", value=time(10, 0))
utc_offset = c4.number_input("UTC offset (hours)", min_value=-12.0, max_value=14.0, value=0.0, step=0.5, help="Local time = UTC + offset")

c5, c6, c7 = st.columns([1, 1, 2])
duration = int(c5.number_input("Duration (minutes)", min_value=10, max_value=180, value=30, step=5))
title = c6.text_input("Event title", value="Coffee Chat")
location = c7.text_input("Location or video link", value="")
description = st.text_area("Invite description (optional)", value="Grab a coffee and connect!")

c8, c9 = st.columns([1, 1])
avoid_repeats = c8.checkbox("Avoid recent repeats (uses history)", value=True)
sessions_back = int(c9.number_input("Protect last N sessions", min_value=1, max_value=12, value=4, step=1))

st.markdown("---")
generate = st.button("Generate groups")

if generate:
    people = st.session_state.participants[:]
    if len(people) < 2:
        st.error("Add at least 2 participants.")
    else:
        start_local = datetime.combine(meeting_date, meeting_time)
        avoid_pairs: Set[Tuple[str, str]] = set()
        if avoid_repeats:
            avoid_pairs = load_recent_avoid_pairs(HISTORY_FILE, sessions_back=sessions_back)
        groups = create_groups_with_avoidance(people, group_size, avoid_pairs)

        st.success(f"Created {len(groups)} group(s).")
        # Show groups
        for idx, g in enumerate(groups, start=1):
            st.markdown(f"**Group {idx}**")
            st.write(", ".join([f"{p['name']} <{p['email']}>" for p in g]))

        # Export CSV
        rows = []
        for idx, g in enumerate(groups, start=1):
            for person in g:
                rows.append({"group": idx, "name": person["name"], "email": person["email"]})
        df = pd.DataFrame(rows)
        st.download_button(
            "Download groups as CSV",
            df.to_csv(index=False),
            file_name=f"coffee_chat_groups_{date.today().isoformat()}.csv",
            mime="text/csv",
        )

        # ICS ZIP
        zip_bytes = build_zip_for_groups(groups, start_local, duration, utc_offset, title, description, location)
        st.download_button(
            "Download calendar invites (ZIP of .ics)",
            data=zip_bytes,
            file_name=f"coffee_chat_invites_{date.today().isoformat()}.zip",
            mime="application/zip",
        )

        # Write pairing history
        session_id = hashlib.sha1(f"{datetime.utcnow().isoformat()}|{len(groups)}".encode("utf-8")).hexdigest()[:12]
        try:
            write_history(groups, session_id=session_id, history_path=HISTORY_FILE)
            st.caption(f"History updated in `{HISTORY_FILE}`. Repeats avoided across last {sessions_back} sessions.")
        except Exception:
            st.warning("Could not write history file. Repeat-avoidance may be less effective next time.")

st.markdown("---")
with st.expander("How to use"):
    st.write(
        "1) Upload a CSV with columns 'Name' and 'Email', or add people manually in the sidebar.\n"
        "2) Choose group size, date/time, and other details.\n"
        "3) Click 'Generate groups' to create pairings.\n"
        "4) Download a CSV summary and a ZIP of calendar invites (.ics)."
    )
st.caption("Built with Streamlit — run locally or deploy to Streamlit Community Cloud to share with your broader group.")