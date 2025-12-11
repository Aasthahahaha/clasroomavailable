# classroom_streamlit_app.py
# Streamlit web app — Final: Free buttons beside each ongoing booking (big table removed)
# Run:
#   pip install streamlit pandas
#   streamlit run classroom_streamlit_app.py

import streamlit as st
import streamlit.components.v1 as components
from datetime import datetime, timedelta
import pandas as pd
import hashlib
import json
import os
import copy

# -----------------------
# Helpers
# -----------------------
def safe_rerun(target_page="dashboard"):
    """Try to call st.experimental_rerun else do a soft reload."""
    try:
        st.experimental_rerun()
    except Exception:
        st.session_state.current_page = target_page
        components.html("<script>window.location.reload();</script>", height=1)
    return

def hash_pwd(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()

def check_pwd(raw: str, hashed: str) -> bool:
    return hash_pwd(raw) == hashed

def now_iso():
    return datetime.utcnow().isoformat()

def pretty(iso):
    if not iso:
        return "N/A"
    try:
        return datetime.fromisoformat(iso).strftime("%Y-%m-%d %H:%M")
    except Exception:
        return str(iso)

def to_local_str(iso_utc):
    """Convert ISO UTC timestamp string to local time representation (naive)."""
    if not iso_utc:
        return "N/A"
    try:
        dt = datetime.fromisoformat(iso_utc)
        offset = datetime.now() - datetime.utcnow()
        local = dt + offset
        return local.strftime("%Y-%m-%d %H:%M")
    except Exception:
        return iso_utc

def round_up_minutes(dt=None, minute_step=15):
    dt = dt or datetime.now()
    minute = (dt.minute // minute_step + (1 if dt.minute % minute_step else 0)) * minute_step
    if minute >= 60:
        dt = dt.replace(hour=(dt.hour + 1) % 24, minute=0, second=0, microsecond=0)
    else:
        dt = dt.replace(minute=minute, second=0, microsecond=0)
    return dt

def local_to_utc_naive(dt_local):
    offset = datetime.now() - datetime.utcnow()
    return dt_local - offset

def intervals_overlap(s1, e1, s2, e2):
    return (s1 < e2) and (s2 < e1)

# -----------------------
# Room numbering pool (100-115,200-215,300-315)
# -----------------------
ROOM_POOL = [str(100 + i) for i in range(16)] + [str(200 + i) for i in range(16)] + [str(300 + i) for i in range(16)]

# -----------------------
# Persistence for users
# -----------------------
USERS_FILE = "users.json"
def load_users():
    if os.path.exists(USERS_FILE):
        try:
            with open(USERS_FILE, "r") as f:
                return json.load(f)
        except Exception:
            return {}
    # demo defaults
    return {
        "student1": {"password": hash_pwd("studpass"), "role": "student"},
        "faculty1": {"password": hash_pwd("facpass"), "role": "faculty"}
    }

def save_users(users_dict):
    try:
        with open(USERS_FILE, "w") as f:
            json.dump(users_dict, f)
    except Exception as e:
        st.error(f"Unable to save users file: {e}")

# -----------------------
# Data & initial branches
# -----------------------
BASE_SUBJECTS = {
    "1st Year": ["Mathematics I", "Physics I", "Intro to Programming"],
    "2nd Year": ["DBMS", "Data Structures"],
    "3rd Year": ["Operating Systems", "Computer Networks", "Compiler Design"]
}

def make_rec(room, smart=False, updated_by=None, start=None, end=None, subject_label=None):
    return {
        "room": room,
        "smart": smart,
        "status": "Free" if not start else "Occupied",
        "updated_by": updated_by,
        "last_updated": now_iso() if updated_by else None,
        "start": start,
        "end": end,
        "label": subject_label,
        "feedback": {},       # dict username -> rating (1-5) for current session
        "last_session": None  # dict with preserved last session including feedback
    }

def build_initial_branches():
    branches = {}
    branches_list = ["ECS", "EXTC", "Computer", "IT", "AIDS"]
    pool_idx = 0
    for br in branches_list:
        branches[br] = {}
        for year, subjects in BASE_SUBJECTS.items():
            divisions = ["A"] if br == "ECS" else ["A", "B", "C"]
            branches[br][year] = {}
            for div in divisions:
                branches[br][year][div] = {}
                for subj in subjects:
                    room_no = ROOM_POOL[pool_idx % len(ROOM_POOL)]
                    pool_idx += 1
                    # mark some as currently occupied for demo
                    if subj in ("Physics I", "Intro to Programming"):
                        start = now_iso()
                        end = (datetime.utcnow() + timedelta(hours=1)).isoformat()
                        rec = make_rec(room_no, smart=True, updated_by="Prof. A", start=start, end=end, subject_label=subj)
                    else:
                        rec = make_rec(room_no, smart=(subj in ("DBMS","Data Structures","Operating Systems")), subject_label=subj)
                    branches[br][year][div][subj] = rec
    return branches

INITIAL_BRANCHES = build_initial_branches()

# -----------------------
# Session state
# -----------------------
if "BRANCHES" not in st.session_state:
    st.session_state.BRANCHES = copy.deepcopy(INITIAL_BRANCHES)
if "USERS" not in st.session_state:
    st.session_state.USERS = load_users()
if "current_user" not in st.session_state:
    st.session_state.current_user = None
if "current_page" not in st.session_state:
    st.session_state.current_page = "auth"   # auth, dashboard, feedback
if "_available_list" not in st.session_state:
    st.session_state._available_list = []
if "feedback_target" not in st.session_state:
    st.session_state.feedback_target = None  # tuple (br, year, div, subj, which)
if "selected_room_from_table" not in st.session_state:
    st.session_state.selected_room_from_table = None

ADMIN_CREATE_CODE = "admin123"

# -----------------------
# Traversal helpers
# -----------------------
def all_rooms_list():
    out = []
    for br, yrs in st.session_state.BRANCHES.items():
        for yr, divs in yrs.items():
            for div, subs in divs.items():
                for subj, rec in subs.items():
                    out.append((br, yr, div, subj, rec))
    return out

def is_currently_occupied(rec, at_time=None):
    at = at_time or datetime.utcnow()
    rs = rec.get("start"); re = rec.get("end")
    if rs and re:
        try:
            rs_dt = datetime.fromisoformat(rs); re_dt = datetime.fromisoformat(re)
            return rs_dt <= at < re_dt
        except Exception:
            return False
    return rec.get("status") == "Occupied"

def find_available_rooms(start_dt_local, end_dt_local, smart_only=False, branch=None, year=None, div=None):
    start_dt = local_to_utc_naive(start_dt_local)
    end_dt = local_to_utc_naive(end_dt_local)
    available = []
    for br, yr, d, subj, rec in all_rooms_list():
        if branch and br != branch: continue
        if year and yr != year: continue
        if div and d != div: continue
        rs = rec.get("start"); re = rec.get("end")
        occupied = False
        if rs and re:
            try:
                rs_dt = datetime.fromisoformat(rs); re_dt = datetime.fromisoformat(re)
                if intervals_overlap(rs_dt, re_dt, start_dt, end_dt):
                    occupied = True
            except Exception:
                pass
        elif rec.get("status") == "Occupied":
            occupied = True
        if not occupied:
            if smart_only and not rec.get("smart"):
                continue
            available.append((br, yr, d, subj, rec))
    return available

def room_has_booking_in_range(room_no, slot_start, slot_end):
    for br, yr, d, subj, rec in all_rooms_list():
        if rec.get("room") != room_no: continue
        rs = rec.get("start"); re = rec.get("end")
        if rs and re:
            try:
                rs_dt = datetime.fromisoformat(rs); re_dt = datetime.fromisoformat(re)
                if intervals_overlap(rs_dt, re_dt, slot_start, slot_end):
                    return True
            except Exception:
                pass
        elif rec.get("status") == "Occupied":
            return True
    return False

# -----------------------
# Styling & compact-scrollable table helper
# -----------------------
st.set_page_config(page_title="Classroom Availability", layout="wide")
st.markdown("""
<style>
/* theme colors, card style */
.reportview-container, .main { background: #f9fcff; font-family: Inter, Roboto, sans-serif; color:#102027; }
h1,h2,h3 { color:#072f5f; }
/* card */
.card { background: linear-gradient(180deg,#ffffff,#fffdfa); border-radius:12px; padding:12px; box-shadow:0 8px 30px rgba(10,30,60,0.06); margin-bottom:12px; }
/* buttons */
div.stButton > button { background: linear-gradient(90deg,#0b63d6,#2aa7ff); color:white; border:none; padding:8px 14px; border-radius:10px; font-weight:700; }
/* yellow feedback button */
.feedback-btn { background: linear-gradient(90deg,#ffd24a,#ffb347); color:#072f5f; padding:6px 10px; border-radius:8px; font-weight:700; border:none; }
/* badges */
.badge-free { background:#e6fff0; color:#006633; padding:6px 8px; border-radius:8px; font-weight:700; display:inline-block; }
.badge-booked { background:#fff1f0; color:#a12b2b; padding:6px 8px; border-radius:8px; font-weight:700; display:inline-block; }

/* compact table + scroll */
.table-wrapper { overflow-x:auto; -webkit-overflow-scrolling:touch; margin-bottom:16px; }
table.compact { border-collapse:collapse; font-size:13px; width:100%; min-width:720px; }
table.compact thead th { background:#eaf6ff; color:#072f5f; font-weight:700; padding:8px 10px; text-align:left; border-bottom:1px solid #e6eef6; }
table.compact tbody td { padding:8px 10px; border-bottom:1px solid #f1f5f8; color:#22333b; }
table.compact tbody tr:hover { background:#fbfdff; }
.free-small { background:#0b63d6; color:white; padding:6px 10px; border-radius:8px; font-weight:700; border:none; }
</style>
""", unsafe_allow_html=True)

def render_compact_table(df: pd.DataFrame, index=False):
    """Render df as compact HTML table inside a scrollable wrapper."""
    if df is None or df.empty:
        st.info("No data to show.")
        return
    html = df.to_html(index=index, classes="compact", escape=False)
    wrapper = f'<div class="table-wrapper">{html}</div>'
    st.markdown(wrapper, unsafe_allow_html=True)

# -----------------------
# Auth page
# -----------------------
def render_auth_page():
    st.title("🔐 Classroom Availability — Login / Register")
    st.markdown("<div class='card'>Use the forms to login or register. Students can self-register; faculty require an admin code.</div>", unsafe_allow_html=True)
    left, right = st.columns(2)
    with left:
        st.subheader("Login")
        login_user = st.text_input("Username", key="login_user")
        login_pwd = st.text_input("Password", type="password", key="login_pwd")
        if st.button("Login", key="login_btn"):
            users = st.session_state.USERS
            u = login_user.strip()
            if u in users and check_pwd(login_pwd, users[u]["password"]):
                st.session_state.current_user = {"username": u, "role": users[u]["role"]}
                st.session_state.current_page = "dashboard"
                safe_rerun("dashboard")
            else:
                st.error("Invalid credentials")
    with right:
        st.subheader("Register")
        reg_user = st.text_input("New username", key="reg_user")
        reg_pwd = st.text_input("New password", type="password", key="reg_pwd")
        reg_role = st.selectbox("Register as", ["student", "faculty"], index=0, key="reg_role")
        reg_admin = st.text_input("Admin code (faculty only)", type="password", key="reg_admin")
        if st.button("Register", key="reg_btn"):
            users = st.session_state.USERS
            u = reg_user.strip()
            if not u or not reg_pwd:
                st.error("Provide username and password")
            elif u in users:
                st.error("User already exists")
            else:
                if reg_role == "faculty":
                    if reg_admin != ADMIN_CREATE_CODE:
                        st.error("Invalid admin code for faculty registration")
                    else:
                        users[u] = {"password": hash_pwd(reg_pwd), "role": "faculty"}
                        save_users(users)
                        st.success("Faculty account created. Ask user to login.")
                else:
                    users[u] = {"password": hash_pwd(reg_pwd), "role": "student"}
                    save_users(users)
                    st.session_state.current_user = {"username": u, "role": "student"}
                    st.session_state.current_page = "dashboard"
                    safe_rerun("dashboard")

# -----------------------
# Feedback page
# -----------------------
def render_feedback_page():
    """Dedicated feedback page — shows previous feedbacks and allows signed-in student to add one."""
    cur = st.session_state.current_user
    if not cur:
        st.warning("You must be signed in to give feedback.")
        st.session_state.current_page = "auth"
        safe_rerun("auth")
        return

    target = st.session_state.feedback_target
    if not target:
        st.info("No lecture selected for feedback. Returning to dashboard.")
        st.session_state.current_page = "dashboard"
        safe_rerun("dashboard")
        return

    br, yr, div, subj, which = target
    st.header("Give Feedback")
    st.markdown(f"<div class='card'><strong>{br} • {yr} • {div} • {subj}</strong> — session: {which}</div>", unsafe_allow_html=True)

    rec = st.session_state.BRANCHES[br][yr][div][subj]
    # choose either current feedback dict or preserved last_session feedback
    if which == "current":
        feedback_dict = rec.setdefault("feedback", {})
        session_info = (rec.get("start"), rec.get("end"), rec.get("label"), rec.get("updated_by"))
    else:
        ls = rec.setdefault("last_session", {})
        feedback_dict = ls.setdefault("feedback", {})
        session_info = (ls.get("start"), ls.get("end"), ls.get("label"), ls.get("updated_by"))

    st.write(f"Session timing (UTC): **{session_info[0]} → {session_info[1]}**")
    st.write("Previous ratings for this session:")
    if feedback_dict:
        # show as a compact table user -> rating
        df_fb = pd.DataFrame([{"User": u, "Rating": r} for u, r in feedback_dict.items()])
        render_compact_table(df_fb, index=False)
    else:
        st.info("No feedback given yet for this session.")

    # allow current student to submit rating
    user = cur["username"]
    st.write("---")
    st.subheader("Submit your rating (1-5 stars)")
    star_labels = [("★☆☆☆☆",1),("★★☆☆☆",2),("★★★☆☆",3),("★★★★☆",4),("★★★★★",5)]
    options = [lab for lab,_ in star_labels]
    existing = feedback_dict.get(user)
    default_idx = (existing - 1) if existing else 2
    choice = st.radio("Select rating", options, index=default_idx, key=f"fb_radio_{br}_{yr}_{div}_{subj}_{which}_{user}")
    if st.button("Submit rating", key=f"fb_submit_{br}_{yr}_{div}_{subj}_{which}_{user}"):
        val = dict(star_labels)[choice]
        feedback_dict[user] = val
        st.success(f"Thanks — you rated this session {val} ★")
        # after submit go back to dashboard
        st.session_state.feedback_target = None
        st.session_state.current_page = "dashboard"
        safe_rerun("dashboard")

    if st.button("Back to dashboard"):
        st.session_state.current_page = "dashboard"
        st.session_state.feedback_target = None
        safe_rerun("dashboard")

# -----------------------
# Dashboard (student & faculty)
# -----------------------
def render_dashboard():
    cur = st.session_state.current_user
    if not cur:
        st.session_state.current_page = "auth"
        safe_rerun("auth")
        return

    st.markdown(f"<div class='card'>Signed in as <strong>{cur['username']}</strong> — role: <strong>{cur['role']}</strong></div>", unsafe_allow_html=True)

    role = cur["role"]

    # STUDENT view
    if role == "student":
        st.header("Student — View allotted lectures & give feedback")
        cols = st.columns(3)
        with cols[0]:
            branch_list = [""] + list(st.session_state.BRANCHES.keys())
            s_branch = st.selectbox("Select Branch", branch_list, key="stu_branch")
        with cols[1]:
            years = [""]
            if s_branch:
                years = [""] + list(st.session_state.BRANCHES[s_branch].keys())
            else:
                ys = set()
                for br in st.session_state.BRANCHES.values():
                    ys.update(br.keys())
                years = [""] + sorted(ys)
            s_year = st.selectbox("Select Year", years, key="stu_year")
        with cols[2]:
            divs = [""]
            if s_branch and s_year:
                divs = [""] + list(st.session_state.BRANCHES[s_branch][s_year].keys())
            s_div = st.selectbox("Select Division", divs, key="stu_div")

        if s_branch and s_year and s_div:
            subs = st.session_state.BRANCHES[s_branch][s_year][s_div]
            # build rows only for subjects that have current booking OR last_session preserved
            display_rows = []
            for subj, rec in subs.items():
                if rec.get("start") and rec.get("end"):
                    display_rows.append(("current", subj, rec))
                elif rec.get("last_session"):
                    display_rows.append(("last", subj, rec))
            if not display_rows:
                st.info("No subjects currently assigned a slot (no ongoing or preserved sessions).")
            else:
                # Render a proper table header (compact)
                header = st.columns([3,1,2,2,1,1])
                header[0].markdown("**Subject**"); header[1].markdown("**Room**")
                header[2].markdown("**Start (UTC / Local)**"); header[3].markdown("**End (UTC / Local)**")
                header[4].markdown("**Teacher**"); header[5].markdown("**Feedback**")

                # render each row with a yellow button that navigates to feedback page
                for i, (which, subj, rec) in enumerate(display_rows):
                    row_cols = st.columns([3,1,2,2,1,1])
                    row_cols[0].write(subj)
                    row_cols[1].write(rec.get("room"))
                    if which == "current":
                        start_text = f"{pretty(rec.get('start'))} / {to_local_str(rec.get('start'))}"
                        end_text = f"{pretty(rec.get('end'))} / {to_local_str(rec.get('end'))}"
                        teacher = rec.get("updated_by") or "-"
                    else:
                        ls = rec.get("last_session")
                        start_text = pretty(ls.get("start")) if ls and ls.get("start") else "N/A"
                        end_text = pretty(ls.get("end")) if ls and ls.get("end") else "N/A"
                        teacher = ls.get("updated_by") if ls and ls.get("updated_by") else "-"
                    row_cols[2].write(start_text)
                    row_cols[3].write(end_text)
                    row_cols[4].write(teacher)
                    # feedback button: set target and go to feedback page
                    btn_key = f"fb_btn_{s_branch}_{s_year}_{s_div}_{subj}_{which}"
                    if row_cols[5].button("Give feedback", key=btn_key):
                        st.session_state.feedback_target = (s_branch, s_year, s_div, subj, which)
                        st.session_state.current_page = "feedback"
                        safe_rerun("feedback")

        else:
            st.info("Choose Branch, Year and Division to view subjects and their allotted timings.")

        st.write("---")
        st.subheader("Rooms free right now (to sit in)")
        now = datetime.utcnow()
        free_rows = []
        for br, yr, div, subj, rec in all_rooms_list():
            if is_currently_occupied(rec, at_time=now):
                continue
            # find next booking for that room (if any)
            next_start = None
            for _br, _yr, _div, _subj, _rec in all_rooms_list():
                if _rec.get("room") == rec.get("room") and _rec.get("start"):
                    try:
                        sdt = datetime.fromisoformat(_rec.get("start"))
                        if sdt > now and (not next_start or sdt < next_start):
                            next_start = sdt
                    except Exception:
                        pass
            free_until = pretty(next_start.isoformat()) if next_start else "End of day"
            free_rows.append({"Room": rec.get("room"), "Free From (UTC)": pretty(now_iso()), "Free Until (UTC)": free_until})
        if free_rows:
            df_free = pd.DataFrame(free_rows)
            render_compact_table(df_free, index=False)   # scrollable compact
        else:
            st.info("No free rooms right now.")

    # FACULTY view
    elif role == "faculty":
        st.header("Faculty — Bookings & Room Management")
        c_branch, c_year, c_div = st.columns(3)
        with c_branch:
            b_list = [""] + list(st.session_state.BRANCHES.keys())
            pick_branch = st.selectbox("Branch", b_list, key="fac_branch")
        with c_year:
            y_list = [""]
            if pick_branch:
                y_list = [""] + list(st.session_state.BRANCHES[pick_branch].keys())
            pick_year = st.selectbox("Year", y_list, key="fac_year")
        with c_div:
            d_list = [""]
            if pick_branch and pick_year:
                d_list = [""] + list(st.session_state.BRANCHES[pick_branch][pick_year].keys())
            pick_div = st.selectbox("Division", d_list, key="fac_div")

        mode = st.radio("Booking Type", ["Regular Lecture","Guest Lecture"], index=0, horizontal=True, key="fac_mode")

        c1, c2 = st.columns(2)
        with c1:
            default_start = round_up_minutes(datetime.now())
            start_date = st.date_input("Start date", default_start.date(), key="fac_start_date")
            start_time = st.time_input("Start time", default_start.time().replace(second=0, microsecond=0), key="fac_start_time")
        with c2:
            default_end = default_start + timedelta(hours=1)
            end_date = st.date_input("End date", default_end.date(), key='fac_end_date')
            end_time = st.time_input("End time", default_end.time().replace(second=0, microsecond=0), key='fac_end_time')

        fac_smart = st.checkbox("Smartboard only (optional)", key="fac_smart")

        try:
            start_local = datetime.combine(start_date, start_time)
            end_local = datetime.combine(end_date, end_time)
        except Exception:
            st.error("Invalid start/end inputs")
            start_local = end_local = None

        if start_local and end_local and end_local <= start_local:
            st.error("End time must be after start time.")

        selected_subject = None
        if pick_branch and pick_year and pick_div:
            subjects = list(st.session_state.BRANCHES[pick_branch][pick_year][pick_div].keys())
            selected_subject = st.selectbox("Subject (for Regular Lecture)", [""] + subjects, key='fac_subject')
        else:
            if mode == "Regular Lecture":
                st.info("Choose Branch, Year and Division to select a subject for regular lectures.")

        guest_title = guest_speaker = None
        if mode == "Guest Lecture":
            guest_title = st.text_input("Session Title / Topic", key='guest_title')
            guest_speaker = st.text_input("Guest Speaker Name", key='guest_speaker')

        if st.button("Find available rooms", key='find_btn') and start_local and end_local and end_local > start_local:
            avail = find_available_rooms(start_local, end_local, smart_only=fac_smart, branch=pick_branch, year=pick_year, div=pick_div)
            st.session_state._available_list = avail
            if not avail:
                st.info("No rooms available for this slot")
            else:
                st.success(f"{len(avail)} room(s) available")

        # show available rooms as hourly grid and allow clicking room button to choose
        if st.session_state._available_list:
            rooms = sorted({ rec.get("room") for br,yr,div,subj,rec in st.session_state._available_list })
            window_start = start_local.replace(minute=0, second=0, microsecond=0)
            window_end = end_local.replace(minute=0, second=0, microsecond=0)
            if window_end <= window_start:
                window_end = window_start + timedelta(hours=1)
            hours = []
            cur = window_start
            while cur < window_end:
                nxt = cur + timedelta(hours=1)
                hours.append((cur, nxt))
                cur = nxt

            st.subheader("Hourly availability (click room to select)")
            header_cols = st.columns([1] + [1 for _ in hours])
            header_cols[0].markdown("**Room**")
            for i, (hs, he) in enumerate(hours, start=1):
                header_cols[i].markdown(f"**{hs.strftime('%H:%M')}-{he.strftime('%H:%M')}**")

            for room in rooms:
                row_cols = st.columns([1] + [1 for _ in hours])
                btn_key = f"select_room_{room}_{start_local.isoformat()}_{end_local.isoformat()}"
                if row_cols[0].button(room, key=btn_key):
                    st.session_state.selected_room_from_table = room
                    safe_rerun("dashboard")
                for idx, (hs, he) in enumerate(hours, start=1):
                    booked = room_has_booking_in_range(room, hs, he)
                    if booked:
                        row_cols[idx].markdown("<div class='badge-booked' style='text-align:center'>Booked</div>", unsafe_allow_html=True)
                    else:
                        row_cols[idx].markdown("<div class='badge-free' style='text-align:center'>Free</div>", unsafe_allow_html=True)

            sel_room = st.session_state.get("selected_room_from_table")
            if sel_room:
                st.markdown(f"<div class='card'>Selected room: <strong>{sel_room}</strong></div>", unsafe_allow_html=True)
                if st.button("Proceed to book selected room", key="proceed_book"):
                    found = None
                    if pick_branch and pick_year and pick_div:
                        for subj_key, rec_obj in st.session_state.BRANCHES[pick_branch][pick_year][pick_div].items():
                            if rec_obj.get("room") == sel_room:
                                found = (pick_branch, pick_year, pick_div, subj_key, rec_obj)
                                break
                    if not found:
                        for br0, yr0, div0, subj0, rec0 in all_rooms_list():
                            if rec0.get("room") == sel_room:
                                found = (br0, yr0, div0, subj0, rec0)
                                break

                    if not found:
                        st.error("Could not locate record for selected room.")
                    else:
                        br_sel, yr_sel, div_sel, subj_key, rec_obj = found
                        start_utc = local_to_utc_naive(start_local)
                        end_utc = local_to_utc_naive(end_local)

                        if mode == "Regular Lecture":
                            if not selected_subject:
                                st.error("Select a subject first (regular lecture).")
                            else:
                                try:
                                    rec_to_book = st.session_state.BRANCHES[br_sel][yr_sel][div_sel][selected_subject]
                                except Exception:
                                    st.error("Selected subject not found.")
                                    rec_to_book = None
                                if rec_to_book:
                                    rec_to_book["feedback"] = {}
                                    rec_to_book["status"] = "Occupied"
                                    rec_to_book["start"] = start_utc.isoformat()
                                    rec_to_book["end"] = end_utc.isoformat()
                                    rec_to_book["updated_by"] = st.session_state.current_user["username"]
                                    rec_to_book["last_updated"] = now_iso()
                                    st.success(f"Regular lecture booked: {selected_subject} in Room {rec_to_book.get('room')}")
                                    st.session_state._available_list = []
                                    st.session_state.selected_room_from_table = None
                                    safe_rerun("dashboard")
                        else:
                            if not guest_title or not guest_speaker:
                                st.error("Provide guest title and speaker name.")
                            else:
                                rec_obj["feedback"] = {}
                                rec_obj["status"] = "Occupied"
                                rec_obj["start"] = start_utc.isoformat()
                                rec_obj["end"] = end_utc.isoformat()
                                rec_obj["label"] = guest_title
                                rec_obj["updated_by"] = guest_speaker
                                rec_obj["last_updated"] = now_iso()
                                st.success(f"Guest lecture '{guest_title}' by {guest_speaker} booked in Room {rec_obj.get('room')}")
                                st.session_state._available_list = []
                                st.session_state.selected_room_from_table = None
                                safe_rerun("dashboard")
            else:
                st.info("Click a room number to select it for booking.")
        else:
            st.info("No available rooms currently — try different time/settings.")

        # -----------------------
        # Free individual bookings (big table removed; show individual rows + Free button)
        # -----------------------
        st.write("---")
        st.subheader("Free individual bookings (click the Free button beside the lecture):")

        now = datetime.utcnow()
        ongoing_rows = []

        # collect currently occupied lectures
        for br, yr, div, subj, rec in all_rooms_list():
            if is_currently_occupied(rec, at_time=now):
                ongoing_rows.append({
                    "Branch": br,
                    "Year": yr,
                    "Division": div,
                    "Subject": rec.get("label") or subj,
                    "Room": rec.get("room"),
                    "Start (UTC)": pretty(rec.get("start")),
                    "End (UTC)": pretty(rec.get("end")),
                    "_record": rec
                })

        if not ongoing_rows:
            st.info("No ongoing bookings at the moment.")
        else:
            # display only the clean row-by-row list with Free button
            for i, row in enumerate(ongoing_rows):
                cols = st.columns([1, 1, 1, 2, 1, 1, 0.6])
                cols[0].write(row["Branch"])
                cols[1].write(row["Year"])
                cols[2].write(row["Division"])
                cols[3].write(row["Subject"])
                cols[4].write(row["Room"])
                cols[5].write(f"{row['Start (UTC)']} → {row['End (UTC)']}")

                btn_key = f"free_btn_{i}"
                if cols[6].button("Free", key=btn_key):
                    rec_obj = row["_record"]

                    # store last session details before clearing
                    try:
                        rec_obj["last_session"] = {
                            "start": rec_obj.get("start"),
                            "end": rec_obj.get("end"),
                            "label": rec_obj.get("label"),
                            "updated_by": rec_obj.get("updated_by"),
                            "feedback": copy.deepcopy(rec_obj.get("feedback") or {})
                        }
                    except Exception:
                        rec_obj["last_session"] = None

                    # free the lecture
                    rec_obj["status"] = "Free"
                    rec_obj["start"] = None
                    rec_obj["end"] = None
                    rec_obj["updated_by"] = None
                    rec_obj["feedback"] = {}
                    rec_obj["last_updated"] = now_iso()

                    st.success(f"Lecture in Room {row['Room']} has been freed!")
                    safe_rerun("dashboard")

        # upcoming bookings (next 24h)
        st.write("---")
        st.subheader("Upcoming bookings (next 24 hours)")
        upcoming = []
        horizon = datetime.utcnow() + timedelta(days=1)
        for br, yr, div, subj, rec in all_rooms_list():
            if rec.get("start") and rec.get("end"):
                try:
                    rs = datetime.fromisoformat(rec["start"]); re = datetime.fromisoformat(rec["end"])
                    if rs <= horizon and re >= datetime.utcnow():
                        upcoming.append({
                            "Branch": br, "Year": yr, "Division": div,
                            "Subject": rec.get("label") or subj, "Room": rec.get("room"),
                            "Start (UTC)": pretty(rec.get("start")), "End (UTC)": pretty(rec.get("end")),
                            "Updated By": rec.get("updated_by") or "-"
                        })
                except Exception:
                    pass
        if upcoming:
            render_compact_table(pd.DataFrame(upcoming), index=False)
        else:
            st.info("No bookings in the next 24 hours.")

    else:
        st.warning("Unknown role — contact admin.")

# -----------------------
# Top controls & routing
# -----------------------
col1, col2, col3 = st.columns([1,6,1])
with col1:
    if st.session_state.current_page == "dashboard":
        if st.button("Back to Auth"):
            st.session_state.current_page = "auth"
            safe_rerun("auth")
with col3:
    if st.session_state.current_page == "dashboard":
        if st.button("Logout"):
            st.session_state.current_user = None
            st.session_state.current_page = "auth"
            safe_rerun("auth")

# Router
if st.session_state.current_page == "auth":
    render_auth_page()
elif st.session_state.current_page == "dashboard":
    render_dashboard()
elif st.session_state.current_page == "feedback":
    render_feedback_page()
else:
    st.session_state.current_page = "auth"
    render_auth_page()

st.caption("Notes: Users persist to users.json. Bookings & feedback live in session-state BRANCHES (in-memory). To persist across restarts, serialize BRANCHES to file.")
