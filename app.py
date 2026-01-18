import streamlit as st
from ScheduleManager import Task, Schedule, LinkManager
from datetime import datetime, timedelta

# --- 1. INITIALIZE ENGINE & STATE ---
if 'engine' not in st.session_state:
    st.session_state.engine = Schedule()
if 'task_list' not in st.session_state:
    st.session_state.task_list = []
if 'selected_task_id' not in st.session_state:
    st.session_state.selected_task_id = None

engine = st.session_state.engine

st.set_page_config(layout="wide", page_title="DominoFlow")

# --- 2. CSS STYLING ---
st.markdown("""
    <style>
    .timeline-wrapper { 
        display: flex; border: 1px solid #ddd; background: white; 
        width: 100%; position: relative; border-radius: 8px;
    }
    .time-gutter { 
        width: 80px; border-right: 1px solid #ddd; background: #f8f9fa; flex-shrink: 0; 
    }
    .hour-block { 
        border-bottom: 1px solid #eee; text-align: center; color: #888; 
        font-size: 12px; line-height: 120px; box-sizing: border-box;
    }
    .task-plane { position: relative; flex-grow: 1; }
    .task-bubble { 
        position: absolute; left: 10px; right: 10px; border-radius: 6px; 
        padding: 10px; font-size: 13px; color: #1e1e1e;
        border: 1px solid rgba(0,0,0,0.1); box-shadow: 2px 2px 5px rgba(0,0,0,0.05);
        z-index: 5; transition: all 0.2s;
    }
    .conflict { background-color: #ffcdd2 !important; border-left: 5px solid #e53935 !important; z-index: 10; }
    .selected { border: 3px solid #1976d2 !important; box-shadow: 0 0 10px rgba(25,118,210,0.3); }
    </style>
""", unsafe_allow_html=True)

# --- 3. SIDEBAR (TASK ENTRY) ---
with st.sidebar:
    st.title("⚡ DominoFlow")
    d_start_t = st.time_input("Day Start", value=datetime.strptime("08:00", "%H:%M").time())
    d_end_t = st.time_input("Day End", value=datetime.strptime("22:00", "%H:%M").time())

    st.divider()
    st.header("Add New Task")
    t_name = st.text_input("Name")
    t_loc = st.selectbox("Location", ["Home", "Gym", "Uni", "Office", "Remote"])
    t_fixed = st.checkbox("Anchor (Fixed Time)")

    col_a, col_b = st.columns(2)
    with col_a:
        t_ideal = st.number_input("Ideal (m)", 15, 480, 60)
        t_prio = st.slider("Priority", 0.0, 1.0, 0.5)
    with col_b:
        t_min = st.number_input("Min (m)", 5, 480, 30)
        t_start = st.time_input("Fixed Start")

    if st.button("Add Task", use_container_width=True):
        today = datetime.now().date()
        new_task = Task(
            id=datetime.now().strftime("%Y%m%d%H%M%S%f"),
            name=t_name,
            ideal_duration=timedelta(minutes=t_ideal),
            priority=t_prio,
            min_duration=timedelta(minutes=t_min),
            location=t_loc,
            req_start_time=datetime.combine(today, t_start) if t_fixed else None
        )
        st.session_state.task_list.append(new_task)
        st.rerun()

# --- 4. MAIN DISPLAY ---
if st.session_state.task_list:
    today = datetime.now().date()
    start_dt = datetime.combine(today, d_start_t)
    end_dt = datetime.combine(today, d_end_t)

    # Simulation Control
    delay = st.slider("Inject Delay into Selected Task (mins)", 0, 120, 0)

    # Run the Engine
    schedule = engine.run_optimization(
        st.session_state.task_list,
        timedelta(minutes=delay),
        st.session_state.selected_task_id,
        start_dt
    )

    # Pixel Math: 2px per minute (120px per hour)
    px_min = 2
    total_mins = (end_dt - start_dt).total_seconds() / 60
    canvas_height = total_mins * px_min

    st.write(f"### Spatial Timeline")

    # Generate HTML Axis
    axis_html = ""
    for h in range(d_start_t.hour, d_end_t.hour + 1):
        axis_html += f'<div class="hour-block" style="height:120px;">{h:02d}:00</div>'

    # Generate HTML Task Bubbles
    task_html = ""
    for t in schedule:
        offset = (t.scheduled_start - start_dt).total_seconds() / 60
        top = offset * px_min
        height = t.true_duration.total_seconds() / 60 * px_min

        if top < 0 or top > canvas_height: continue

        status_class = "conflict" if getattr(t, 'is_conflict', False) else ""
        select_class = "selected" if t.id == st.session_state.selected_task_id else ""

        task_html += f"""
            <div class="task-bubble {status_class} {select_class}" 
                 style="top:{top}px; height:{height}px; background-color:#e3f2fd;">
                <b>{t.name}</b><br>{t.scheduled_start.strftime('%H:%M')}
            </div>
        """

    # Render Timeline
    st.markdown(f"""
        <div class="timeline-wrapper" style="height:{canvas_height}px;">
            <div class="time-gutter">{axis_html}</div>
            <div class="task-plane" style="height:{canvas_height}px;">{task_html}</div>
        </div>
    """, unsafe_allow_html=True)

    # --- 5. INTERACTIVE ACTION CENTER ---
    st.write("---")
    st.subheader("🎮 Action Center")
    st.caption("Select a task below to focus the simulation or perform a squeeze.")

    for t in schedule:
        # Check for conflict status safely
        is_conf = getattr(t, 'is_conflict', False)

        with st.container(border=True):
            # FIXED LINE BELOW: Added .columns() call
            c1, c2, c3, c4 = st.columns([2, 1, 1, 1])

            with c1:
                icon = "🎯" if t.id == st.session_state.selected_task_id else ("⚠️" if is_conf else "✅")
                st.markdown(f"**{icon} {t.name}**")
                st.caption(f"{t.scheduled_start.strftime('%H:%M')} | {t.location}")

            with c2:
                if st.button("Focus/Select", key=f"foc_{t.id}", use_container_width=True):
                    st.session_state.selected_task_id = t.id
                    st.rerun()

            with c3:
                # Squeeze button is enabled only if there is a conflict
                if st.button("Squeeze Gap", key=f"sqz_{t.id}", use_container_width=True, disabled=not is_conf):
                    # This is where the optimization math will be triggered
                    st.toast(f"Squeezing gap for {t.name}...")

            with c4:
                if st.button("Delete", key=f"del_{t.id}", use_container_width=True):
                    st.session_state.task_list = [x for x in st.session_state.task_list if x.id != t.id]
                    # Reset selection if we deleted the focused task
                    if st.session_state.selected_task_id == t.id:
                        st.session_state.selected_task_id = None
                    st.rerun()
else:
    st.info("👈 Set your boundaries and add a task to visualize your day.")