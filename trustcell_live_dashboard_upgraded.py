
import json
import time
import html
import uuid
import threading
from pathlib import Path

import pandas as pd
import streamlit as st
import paho.mqtt.client as mqtt


# ============================================================
# TRUSTCELL — LUXURY EV BATTERY CONTROL CENTER
# LIVE DUAL BATTERY + WORKING MQTT RESET
# ============================================================

ROOT = Path(__file__).resolve().parent

LIVE_FILE = ROOT / "latest_telemetry.json"
DUAL_HISTORY = ROOT / "live_dual_battery_history.csv"
OLD_HISTORY = ROOT / "telemetry_history.csv"

MQTT_BROKER = "broker.hivemq.com"
MQTT_PORT = 1883

RESET_COMMAND_TOPIC = (
    "trustcell/479288776406980609/reset_command"
)

RESET_RESULT_TOPIC = (
    "trustcell/479288776406980609/reset_result"
)

MOCHA = "#6F4E37"
SILVER = "#E5E4E2"
LAVENDER = "#E6E0F0"
LEMON = "#F5E66B"

st.set_page_config(
    page_title="TrustCell | EV Battery Control Center",
    page_icon="⚡",
    layout="wide",
    initial_sidebar_state="expanded",
)


# ============================================================
# DATA HELPERS
# ============================================================

def number(data, key):
    try:
        value = float(data.get(key))
        return value if pd.notna(value) else None
    except (TypeError, ValueError):
        return None


def flag(data, key):
    value = data.get(key, False)
    return value is True or str(value).lower() == "true"


def fmt(value, suffix="", digits=1):
    if value is None:
        return "N/A"
    return f"{value:.{digits}f}{suffix}"


def esc(value):
    return html.escape(str(value))


def read_live():
    if not LIVE_FILE.exists():
        return None, None

    try:
        data = json.loads(
            LIVE_FILE.read_text(encoding="utf-8")
        )

        if not isinstance(data, dict):
            return None, None

        age = max(
            0,
            time.time() - LIVE_FILE.stat().st_mtime
        )

        return data, age

    except (OSError, ValueError):
        return None, None


def read_history():
    path = (
        DUAL_HISTORY
        if DUAL_HISTORY.exists()
        else OLD_HISTORY
    )

    if not path.exists():
        return pd.DataFrame()

    try:
        df = pd.read_csv(path)

        if "timestamp" in df.columns:
            df["timestamp"] = pd.to_datetime(
                df["timestamp"],
                utc=True,
                errors="coerce",
            )

            df = df.dropna(subset=["timestamp"])
            df = df.sort_values("timestamp")

        return df.tail(250)

    except Exception:
        return pd.DataFrame()


# ============================================================
# MQTT REMOTE RESET
# ============================================================

def send_dashboard_reset():
    """
    Publish a non-retained RESET request.

    Wait for a matching response from the ESP32.
    A successful MQTT publish alone is NOT treated
    as a successful battery reset.
    """

    request_id = uuid.uuid4().hex

    response = {}
    connected = threading.Event()
    subscribed = threading.Event()
    received = threading.Event()

    client = mqtt.Client(
        callback_api_version=(
            mqtt.CallbackAPIVersion.VERSION2
        ),
        client_id=(
            "TrustCellDashboard-" + request_id[:12]
        ),
    )

    def on_connect(
        client,
        userdata,
        flags,
        reason_code,
        properties,
    ):
        if reason_code == 0:
            connected.set()
            client.subscribe(
                RESET_RESULT_TOPIC,
                qos=0,
            )

    def on_subscribe(
        client,
        userdata,
        mid,
        reason_codes,
        properties,
    ):
        subscribed.set()

    def on_message(client, userdata, message):
        try:
            data = json.loads(
                message.payload.decode("utf-8")
            )

            if data.get("request_id") == request_id:
                response.update(data)
                received.set()

        except (ValueError, UnicodeDecodeError):
            pass

    client.on_connect = on_connect
    client.on_subscribe = on_subscribe
    client.on_message = on_message

    try:
        client.connect(
            MQTT_BROKER,
            MQTT_PORT,
            keepalive=30,
        )

        client.loop_start()

        if not connected.wait(timeout=5):
            return (
                False,
                "Could not connect to MQTT broker.",
            )

        if not subscribed.wait(timeout=5):
            return (
                False,
                "Could not subscribe to ESP32 responses.",
            )

        command = json.dumps({
            "command": "RESET",
            "request_id": request_id,
        })

        result = client.publish(
            RESET_COMMAND_TOPIC,
            payload=command,
            qos=0,
            retain=False,
        )

        result.wait_for_publish(timeout=3)

        if not result.is_published():
            return (
                False,
                "MQTT RESET request was not published.",
            )

        if not received.wait(timeout=8):
            return (
                False,
                "No confirmation from ESP32. "
                "Check Wokwi Serial Monitor.",
            )

        if response.get("accepted") is True:
            return (
                True,
                "ESP32 confirmed: Emergency reset successful.",
            )

        reason = response.get(
            "reason",
            "UNKNOWN",
        )

        return (
            False,
            f"ESP32 rejected RESET: {reason}",
        )

    except Exception as error:
        return (
            False,
            f"MQTT error: {error}",
        )

    finally:
        try:
            client.disconnect()
            client.loop_stop()
        except Exception:
            pass


# ============================================================
# DASHBOARD THEME
# ============================================================

st.markdown(
    """
    <style>
    @import url(
      'https://fonts.googleapis.com/css2?family=Manrope:wght@400;500;600;700;800&display=swap'
    );

    html, body, .stApp {
        font-family: 'Manrope', sans-serif;
    }

    .stApp {
        color: #E5E4E2;
        background:
          radial-gradient(
            ellipse at 75% 0%,
            rgba(230,224,240,.17),
            transparent 45%
          ),
          radial-gradient(
            ellipse at 95% 90%,
            rgba(111,78,55,.38),
            transparent 45%
          ),
          linear-gradient(
            135deg,
            #201916,
            #36251f 55%,
            #211916
          );
    }

    .block-container {
        max-width: 1700px;
        padding-top: 1.5rem;
    }

    header[data-testid="stHeader"] {
        background: transparent;
    }

    section[data-testid="stSidebar"] {
        background:
          linear-gradient(
            170deg,
            #33251f,
            #4b342a 65%,
            #33241f
          );
        border-right:
          1px solid rgba(230,224,240,.25);
    }

    h1, h2, h3, h4 {
        color: #F5F1F0 !important;
        letter-spacing: -.035em;
    }

    div[data-testid="stMetric"] {
        background:
          linear-gradient(
            145deg,
            rgba(230,224,240,.12),
            rgba(111,78,55,.17)
          );
        border:
          1px solid rgba(230,224,240,.23);
        border-radius: 18px;
        padding: 16px;
    }

    div[data-testid="stMetricValue"] {
        color: #E5E4E2;
    }

    div[data-testid="stVerticalBlockBorderWrapper"] {
        border-radius: 22px !important;
        border:
          1px solid rgba(230,224,240,.25) !important;
        background: rgba(255,255,255,.025);
    }

    .stButton button {
        background:
          linear-gradient(
            110deg,
            #E6E0F0,
            #c6b6d6
          );
        color: #251b19;
        border: 0;
        border-radius: 14px;
        font-weight: 800;
        min-height: 48px;
    }

    .stButton button:disabled {
        background: #554640;
        color: #a99b94;
    }

    .tc-hero {
        padding: 25px;
        border-radius: 25px;
        border:
          1px solid rgba(230,224,240,.4);
        background:
          radial-gradient(
            ellipse at 30% 85%,
            rgba(230,224,240,.13),
            transparent 55%
          ),
          linear-gradient(
            120deg,
            #4b352d,
            #2d211e
          );
        box-shadow:
          0 15px 40px rgba(0,0,0,.22);
        margin-bottom: 20px;
    }

    .tc-hero-grid {
        display: grid;
        grid-template-columns:
          1.5fr .8fr .9fr;
        align-items: center;
        gap: 25px;
    }

    .tc-kicker {
        color: #dacde7;
        font-size: 11px;
        font-weight: 800;
        letter-spacing: .2em;
    }

    .tc-heading {
        font-size: 36px;
        font-weight: 800;
        color: #F5F1F0;
        letter-spacing: -.05em;
        margin: 6px 0;
    }

    .tc-sub {
        color: #d5c6c2;
        font-size: 13px;
    }

    .tc-status {
        text-align: center;
        padding: 18px;
        border-right:
          1px solid rgba(230,224,240,.2);
    }

    .tc-ring {
        width: 125px;
        height: 125px;
        border-radius: 50%;
        border: 11px solid #cbb9df;
        border-left-color: #826c9a;
        box-shadow:
          0 0 24px rgba(230,224,240,.22);
        display: flex;
        align-items: center;
        justify-content: center;
        margin: auto;
        font-size: 28px;
        font-weight: 800;
        color: #F5F1F0;
    }

    .tc-row {
        display: flex;
        justify-content: space-between;
        padding: 13px 0;
        border-bottom:
          1px solid rgba(230,224,240,.17);
        gap: 12px;
    }

    .tc-row span {
        color: #d8ced2;
        font-size: 12px;
    }

    .tc-row strong {
        color: #F5F1F0;
        font-size: 17px;
    }

    .tc-card {
        border:
          1px solid rgba(230,224,240,.4);
        border-radius: 23px;
        background:
          linear-gradient(
            140deg,
            rgba(230,224,240,.12),
            rgba(111,78,55,.23)
          ),
          #3d2b25;
        padding: 23px;
        min-height: 265px;
    }

    .tc-card-title {
        font-size: 18px;
        font-weight: 800;
        color: #f4f0ef;
    }

    .tc-muted {
        font-size: 11px;
        color: #d5c6c7;
        margin-top: 6px;
    }

    .tc-battery {
        height: 75px;
        border: 3px solid #dcd7dc;
        border-radius: 13px;
        padding: 7px;
        margin: 25px 14px 16px 0;
        background: rgba(18,14,15,.32);
        position: relative;
    }

    .tc-battery:after {
        content: "";
        position: absolute;
        right: -12px;
        top: 23px;
        width: 9px;
        height: 25px;
        background: #e5e4e2;
        border-radius: 0 4px 4px 0;
    }

    .tc-fill {
        height: 100%;
        border-radius: 7px;
    }

    .tc-number {
        font-size: 31px;
        font-weight: 800;
        color: #f2edef;
    }

    .tc-chip {
        display: inline-block;
        background: rgba(230,224,240,.2);
        border:
          1px solid rgba(230,224,240,.22);
        color: #f0eaf2;
        padding: 8px 13px;
        border-radius: 30px;
        font-size: 11px;
        font-weight: 800;
        margin-top: 10px;
    }

    .tc-car svg {
        width: 100%;
        height: auto;
        filter:
          drop-shadow(
            0 14px 18px rgba(0,0,0,.4)
          );
    }

    @media(max-width:1100px) {
        .tc-hero-grid {
            grid-template-columns: 1fr;
        }

        .tc-status {
            border-right: 0;
        }
    }
    </style>
    """,
    unsafe_allow_html=True,
)


# ============================================================
# CAR ILLUSTRATION
# ============================================================

CAR_SVG = """
<svg viewBox="0 0 660 265"
xmlns="http://www.w3.org/2000/svg">
<defs>
<linearGradient id="metal" x1="0" y1="0" x2="1" y2="1">
<stop offset="0" stop-color="#89848a"/>
<stop offset=".27" stop-color="#f6f3f3"/>
<stop offset=".6" stop-color="#b9b3bd"/>
<stop offset="1" stop-color="#6f6971"/>
</linearGradient>
<linearGradient id="window" x1="0" x2="1">
<stop offset="0" stop-color="#19171b"/>
<stop offset="1" stop-color="#61596c"/>
</linearGradient>
</defs>
<ellipse cx="330" cy="224" rx="275" ry="22"
fill="none" stroke="#e6e0f0"
stroke-width="3" opacity=".75"/>
<path d="M55 161 Q90 137 150 132
L220 77 Q253 48 362 51
Q431 52 483 116 L570 139
Q606 148 612 173 L601 204
L62 204 Q43 191 55 161Z"
fill="url(#metal)" stroke="#f5f0f2"
stroke-width="3"/>
<path d="M167 130 L230 83
Q260 64 358 65
Q419 66 460 125Z"
fill="url(#window)" stroke="#d8d0df"
stroke-width="2.5"/>
<path d="M327 66 L328 128"
stroke="#e5e4e2" stroke-width="4"/>
<path d="M92 160 Q285 145 567 163"
fill="none" stroke="#f5f1f5"
stroke-width="3"/>
<path d="M65 172 L117 163"
stroke="#f5e66b" stroke-width="7"
stroke-linecap="round"/>
<path d="M558 161 L604 171"
stroke="#f5e66b" stroke-width="5"
stroke-linecap="round"/>
<circle cx="174" cy="199" r="43"
fill="#161517" stroke="#bdb7c0"
stroke-width="8"/>
<circle cx="174" cy="199" r="23"
fill="#77717c" stroke="#e5e4e2"
stroke-width="6"/>
<circle cx="489" cy="199" r="43"
fill="#161517" stroke="#bdb7c0"
stroke-width="8"/>
<circle cx="489" cy="199" r="23"
fill="#77717c" stroke="#e5e4e2"
stroke-width="6"/>
</svg>
"""


# ============================================================
# HTML DISPLAY
# ============================================================

def render_html(markup):
    # No Markdown indentation problems
    cleaned = "\n".join(
        line.lstrip()
        for line in markup.strip().splitlines()
    )

    st.markdown(
        cleaned,
        unsafe_allow_html=True,
    )


def battery_card(
    title,
    value,
    active,
    capacity,
    accent,
):
    percentage = (
        0
        if value is None
        else max(0, min(100, value))
    )

    state = (
        "ACTIVE · SUPPLYING"
        if active
        else "STANDBY / ISOLATED"
    )

    render_html(
        f"""
        <div class="tc-card">
          <div class="tc-card-title">{esc(title)}</div>
          <div class="tc-muted">
            INDEPENDENT VIRTUAL BATTERY
          </div>
          <div class="tc-battery">
            <div class="tc-fill"
              style="width:{percentage:.2f}%;
              background:linear-gradient(
                90deg,{accent},#f1ecf2
              );">
            </div>
          </div>
          <div class="tc-number">
            {fmt(value, "%")}
          </div>
          <span class="tc-chip">
            {esc(state)}
          </span>
          <div class="tc-muted"
            style="margin-top:15px">
            MODELED CAPACITY · {esc(capacity)} Ah
          </div>
        </div>
        """
    )


def show_graph(history, columns, height=280):
    if history.empty:
        st.info("Waiting for telemetry history.")
        return

    available = [
        col
        for col in columns
        if col in history.columns
    ]

    if not available:
        st.info("No matching telemetry fields.")
        return

    chart = history[available].copy()

    for col in available:
        chart[col] = pd.to_numeric(
            chart[col],
            errors="coerce",
        )

    if "timestamp" in history.columns:
        chart.index = history["timestamp"]

    chart = chart.dropna(how="all")

    if chart.empty:
        st.info("Waiting for valid readings.")
        return

    colors = (
        [LAVENDER, LEMON]
        if len(available) == 2
        else [LAVENDER]
    )

    st.line_chart(
        chart,
        color=colors,
        height=height,
        use_container_width=True,
    )



# ============================================================
# LIVE POWER FLOW — READ-ONLY VIEW OF ESP32 TELEMETRY
# ============================================================

def live_power_flow(data, live):
    controller = str(data.get("power_source", "UNKNOWN")).upper()
    modeled = str(data.get("model_active_source", "UNKNOWN")).upper()
    emergency = flag(data, "emergency_active")
    isolated = flag(data, "primary_isolated")
    backup_on = flag(data, "backup_active")
    mode = str(data.get("operating_mode", "UNKNOWN")).upper()

    if not live:
        st.warning("Telemetry is stale. Power-flow status cannot be confirmed.")
        return

    if emergency:
        st.error("EMERGENCY PROTECTION ACTIVE — the primary battery is isolated when the controller confirms isolation.")
    elif mode == "CHARGING":
        st.info("CHARGING MODE — battery levels are updated by the simulation.")
    elif mode == "RIDING":
        st.success("DRIVING MODE — simulated vehicle is consuming battery energy.")
    else:
        st.info(f"Controller operating mode: {mode}")

    if controller == "BACKUP":
        left, middle, right = st.columns([1, 0.7, 1])
        left.metric("Primary battery", "ISOLATED" if isolated else "NOT CONFIRMED")
        middle.markdown("### →")
        right.metric("Backup power", "ACTIVE" if backup_on else "NOT CONFIRMED")
        st.markdown("**Energy path:** Backup battery → simulated auxiliary load")
    elif controller == "PRIMARY":
        left, middle, right = st.columns([1, 0.7, 1])
        left.metric("Primary battery", "ACTIVE")
        middle.markdown("### →")
        right.metric("Simulated load", "POWERED")
        st.markdown("**Energy path:** Primary battery → simulated auxiliary load; backup on standby")
    else:
        st.warning("Controller has not reported a recognized power source.")

    if modeled not in ("UNKNOWN", controller):
        st.warning(f"Controller reports {controller}, but software battery model reports {modeled}. Check synchronization.")
    st.caption("Live digital-twin telemetry, not a physical high-voltage power-flow measurement.")

# ============================================================
# CONNECTED RESET BUTTON
# ============================================================

def reset_button(live, emergency, eligible, key):

    ready = live and emergency and eligible

    if not live:
        st.warning(
            "Connection lost. Waiting for live battery data."
        )

    elif not emergency:
        st.success(
            "Vehicle is operating normally. "
            "No emergency reset is needed."
        )

    elif not eligible:
        st.warning(
            "Safety lock active. The battery must "
            "cool below 40°C and pass its recovery checks "
            "before it can be reset."
        )

    else:
        st.success(
            "Recovery checks passed. "
            "The system is ready for a safe reset."
        )

    if st.button(
        "↻ RESET EMERGENCY",
        key=key,
        disabled=not ready,
        use_container_width=True,
        type="primary",
        help=(
            "Requests the ESP32 to restore normal "
            "battery operation after safety checks."
        ),
    ):

        with st.status(
            "Contacting the battery controller...",
            expanded=True,
        ) as progress:

            st.write(
                "Sending a reset request through MQTT."
            )

            success, message = send_dashboard_reset()

            if success:
                progress.update(
                    label="Reset confirmed by ESP32",
                    state="complete",
                    expanded=False,
                )
            else:
                progress.update(
                    label="Reset could not be confirmed",
                    state="error",
                    expanded=True,
                )

        st.session_state["last_reset_result"] = {
            "success": success,
            "message": message,
            "time": time.strftime("%H:%M:%S"),
        }

    result = st.session_state.get(
        "last_reset_result"
    )

    if result:
        message = (
            f"{result['message']} "
            f"— {result['time']}"
        )

        if result["success"]:
            st.success(message)
        else:
            st.error(message)

    with st.expander(
        "What does RESET EMERGENCY do?"
    ):
        st.write(
            "During an overheating emergency, "
            "TrustCell isolates the primary battery "
            "and activates the simulated backup."
        )

        st.write(
            "Once the temperature is safe and the "
            "recovery checks pass, RESET asks the "
            "ESP32 controller to restore normal operation."
        )

        st.info(
            "This is a simulated battery control "
            "system, not a physical vehicle controller."
        )



# ============================================================
# SIDEBAR
# ============================================================

st.sidebar.markdown("## ⚡ TrustCell")
st.sidebar.caption("EV BATTERY INTELLIGENCE")
st.sidebar.divider()

page = st.sidebar.radio(
    "Navigation",
    [
        "Overview",
        "Batteries",
        "Safety & Control",
        "Analytics",
        "Logs",
    ],
    label_visibility="collapsed",
)

st.sidebar.divider()

st.sidebar.markdown("##### SYSTEM PROTECTION")
st.sidebar.caption("Warning threshold: 45°C")
st.sidebar.caption("Critical threshold: 55°C")
st.sidebar.caption("Recovery threshold: below 40°C")
st.sidebar.caption("Recovery hold: 30 seconds")

st.sidebar.divider()
st.sidebar.caption("WOKWI · MQTT · PYTHON")
st.sidebar.caption("DIGITAL TWIN PROTOTYPE")


# ============================================================
# LIVE DASHBOARD
# ============================================================

@st.fragment(run_every="2s")
def dashboard():

    data, age = read_live()

    if data is None:
        st.error(
            "No telemetry found. "
            "Start Wokwi and the Python MQTT receiver."
        )
        return

    live = age is not None and age <= 12

    temp = number(data, "temperature_C")
    voltage = number(data, "voltage_V")
    current = number(data, "current_A")

    primary = number(
        data,
        "model_primary_SoC_percent",
    )

    backup = number(
        data,
        "model_backup_SoC_percent",
    )

    if primary is None:
        primary = number(data, "SoC_percent")

    if backup is None:
        backup = number(
            data,
            "backup_SoC_percent",
        )

    source = str(
        data.get("model_active_source")
        or data.get("power_source", "UNKNOWN")
    ).upper()

    controller_source = str(
        data.get("power_source", "UNKNOWN")
    ).upper()

    mode = str(
        data.get("operating_mode", "UNKNOWN")
    ).upper()

    status = str(
        data.get("status", "UNKNOWN")
    ).upper()

    emergency = flag(
        data,
        "emergency_active",
    )

    eligible = flag(
        data,
        "reset_eligible",
    )

    isolated = flag(
        data,
        "primary_isolated",
    )

    backup_active = flag(
        data,
        "backup_active",
    )

    recovery = number(
        data,
        "recovery_seconds",
    )

    reason = str(
        data.get("emergency_reason", "NONE")
    )

    primary_capacity = data.get(
        "model_primary_capacity_Ah",
        5.0,
    )

    backup_capacity = data.get(
        "model_backup_capacity_Ah",
        3.0,
    )

    history = read_history()

    if not live:
        st.warning(
            f"Telemetry stale: {age:.0f} seconds old."
        )

    display_status = (
        "EMERGENCY"
        if emergency
        else "WARNING"
        if status == "WARNING"
        else "NORMAL"
        if status == "NORMAL"
        else status
    )

    # ========================================================
    # OVERVIEW
    # ========================================================

    if page == "Overview":

        left, right = st.columns([4, 1])

        with left:
            st.caption(
                "TRUSTCELL / EV INTELLIGENCE"
            )
            st.title(
                "EV Battery Control Center"
            )
            st.caption(
                "Live Monitoring · Dual Battery System · "
                "Emergency Protection"
            )

        with right:
            if live:
                st.success("● LIVE CONNECTED")
            else:
                st.error("● OFFLINE")

        active_soc = (
            backup
            if source == "BACKUP"
            else primary
            if source == "PRIMARY"
            else None
        )

        render_html(
            f"""
            <div class="tc-hero">
              <div class="tc-hero-grid">
                <div class="tc-car">
                  {CAR_SVG}
                  <div class="tc-sub">
                    TRUSTCELL EV DIGITAL TWIN
                    · MODE: {esc(mode)}
                  </div>
                </div>

                <div class="tc-status">
                  <div class="tc-ring">
                    ⚡
                  </div>
                  <div class="tc-sub"
                    style="margin-top:15px">
                    SYSTEM STATUS
                  </div>
                  <h2>{esc(display_status)}</h2>
                  <div class="tc-sub">
                    {esc(controller_source)}
                    POWER SOURCE
                  </div>
                </div>

                <div>
                  <div class="tc-row">
                    <span>🌡 Temperature</span>
                    <strong>{fmt(temp, "°C")}</strong>
                  </div>
                  <div class="tc-row">
                    <span>⚡ Voltage</span>
                    <strong>{fmt(voltage, " V")}</strong>
                  </div>
                  <div class="tc-row">
                    <span>〰 Current</span>
                    <strong>{fmt(current, " A", 2)}</strong>
                  </div>
                  <div class="tc-row">
                    <span>Active Battery SoC</span>
                    <strong>{fmt(active_soc, "%")}</strong>
                  </div>
                </div>
              </div>
            </div>
            """
        )

        a, b, c = st.columns(
            [1, 1, 1.12],
            gap="medium",
        )

        with a:
            battery_card(
                "Primary Battery",
                primary,
                source == "PRIMARY",
                primary_capacity,
                LAVENDER,
            )

        with b:
            battery_card(
                "Backup Battery",
                backup,
                source == "BACKUP",
                backup_capacity,
                SILVER,
            )

        with c:
            with st.container(border=True):

                st.markdown(
                    "#### 🛡 Safety & Emergency Control"
                )

                st.write(
                    "Primary:",
                    "ISOLATED"
                    if isolated
                    else "CONNECTED",
                )

                st.write(
                    "Backup:",
                    "ACTIVE"
                    if backup_active
                    else "STANDBY",
                )

                st.write(
                    "Recovery:",
                    "CHECKS PASSED"
                    if eligible
                    else f"{int(recovery or 0)} / 30 sec",
                )

                reset_button(
                    live,
                    emergency,
                    eligible,
                    "overview_reset",
                )

        left, right = st.columns(
            [1.6, 1],
            gap="medium",
        )

        with left:
            with st.container(border=True):

                st.markdown(
                    "#### 〰 Live Battery Discharge"
                )

                show_graph(
                    history,
                    [
                        "model_primary_SoC_percent",
                        "model_backup_SoC_percent",
                    ],
                    280,
                )

                st.caption(
                    "Lavender: Primary · Lemon: Backup"
                )

        with right:
            with st.container(border=True):

                st.markdown(
                    "#### 📋 System Activity"
                )

                st.write(
                    "Status:",
                    display_status,
                )

                st.write(
                    "Power source:",
                    controller_source,
                )

                st.write(
                    "Emergency reason:",
                    reason,
                )

                st.write(
                    "Last reading:",
                    data.get("timestamp", "N/A"),
                )

                if emergency:
                    st.error(
                        "Emergency protection engaged"
                    )
                elif live:
                    st.success(
                        "Monitoring active"
                    )

    # ========================================================
    # BATTERIES
    # ========================================================

    elif page == "Batteries":

        st.title(
            "🔋 Dual Battery Intelligence"
        )

        st.caption(
            "Independent live software battery models"
        )

        a, b = st.columns(2)

        with a:
            battery_card(
                "Primary Battery",
                primary,
                source == "PRIMARY",
                primary_capacity,
                LAVENDER,
            )

        with b:
            battery_card(
                "Backup Battery",
                backup,
                source == "BACKUP",
                backup_capacity,
                SILVER,
            )

        with st.container(border=True):
            st.subheader("⚡ Live Battery Power Flow")
            live_power_flow(data, live)
            st.metric(
                "Modeled auxiliary current",
                fmt(number(data, "model_auxiliary_current_A"), " A", 2),
            )

        with st.container(border=True):

            st.subheader(
                "Battery Charge Trends"
            )

            show_graph(
                history,
                [
                    "model_primary_SoC_percent",
                    "model_backup_SoC_percent",
                ],
            )

    # ========================================================
    # SAFETY & CONTROL
    # ========================================================

    elif page == "Safety & Control":

        st.title(
            "🛡 Safety & Emergency Control"
        )

        if emergency:
            st.error(
                "EMERGENCY PROTECTION ACTIVE"
            )

        elif live:
            st.success(
                "Emergency protection on standby"
            )

        else:
            st.warning(
                "Controller connection stale"
            )

        a, b, c = st.columns(3)

        a.metric(
            "Temperature",
            fmt(temp, "°C"),
        )

        b.metric(
            "Primary Battery",
            "ISOLATED"
            if isolated
            else "CONNECTED",
        )

        c.metric(
            "Backup Battery",
            "ACTIVE"
            if backup_active
            else "STANDBY",
        )

        with st.container(border=True):

            st.subheader(
                "Recovery Verification"
            )

            st.write(
                "Emergency reason:",
                reason,
            )

            st.write(
                "Temperature safe:",
                "YES"
                if temp is not None and temp < 40
                else "NO",
            )

            st.write(
                "Recovery timer:",
                f"{int(recovery or 0)} / 30 seconds",
            )

            st.write(
                "Controller eligibility:",
                "PASSED"
                if eligible
                else "NOT READY",
            )

            reset_button(
                live,
                emergency,
                eligible,
                "safety_reset",
            )

    # ========================================================
    # ANALYTICS
    # ========================================================

    elif page == "Analytics":

        st.title(
            "📈 Battery Analytics"
        )

        st.caption(
            "Live telemetry from MQTT receiver"
        )

        with st.container(border=True):

            st.subheader(
                "Primary / Backup Battery Charge"
            )

            show_graph(
                history,
                [
                    "model_primary_SoC_percent",
                    "model_backup_SoC_percent",
                ],
            )

        with st.container(border=True):

            st.subheader(
                "Temperature Trend"
            )

            show_graph(
                history,
                ["temperature_C"],
            )

        a, b = st.columns(2)

        with a:
            with st.container(border=True):

                st.subheader(
                    "Voltage Trend"
                )

                show_graph(
                    history,
                    ["voltage_V"],
                    230,
                )

        with b:
            with st.container(border=True):

                st.subheader(
                    "Current Trend"
                )

                show_graph(
                    history,
                    ["current_A"],
                    230,
                )

    # ========================================================
    # LOGS
    # ========================================================

    elif page == "Logs":

        st.title(
            "📋 Telemetry & Event History"
        )

        st.write(
            "Connection:",
            "LIVE" if live else "STALE",
        )

        st.write(
            "Last update:",
            data.get("timestamp", "N/A"),
        )

        if history.empty:
            st.info(
                "Waiting for telemetry history."
            )

        else:
            st.dataframe(
                history.tail(60).iloc[::-1],
                use_container_width=True,
                hide_index=True,
            )

            st.download_button(
                "Export Telemetry CSV",
                history.to_csv(index=False),
                file_name="trustcell_history.csv",
                mime="text/csv",
            )

    st.divider()

    st.caption(
        "TRUSTCELL · Wokwi + MQTT + Python digital twin. "
        "No physical EV batteries or validated electrical "
        "power-transfer hardware are connected."
    )



# ============================================================
# TRUSTCELL DASHBOARD 2.0
# ACCESSIBILITY + PREMIUM UI + USER GUIDANCE
# ============================================================

st.markdown("""
<style>

/* MAIN TEXT: HIGH CONTRAST */

.stApp {
    color: #FFFFFF !important;
}

.stApp p,
.stApp li,
.stApp label,
.stApp span,
.stApp small,
.stApp div[data-testid="stMarkdownContainer"] {
    color: #F5F1F7;
}

.stApp h1,
.stApp h2,
.stApp h3,
.stApp h4 {
    color: #FFFFFF !important;
    font-weight: 800 !important;
}

/* CAPTIONS: LIGHTER AND READABLE */

.stApp [data-testid="stCaptionContainer"],
.stApp [data-testid="stCaptionContainer"] p {
    color: #E4DCEB !important;
    font-size: 0.92rem !important;
    line-height: 1.6;
}

/* SIDEBAR */

section[data-testid="stSidebar"] {
    background: linear-gradient(
        180deg,
        #34251F 0%,
        #241B23 100%
    ) !important;
}

section[data-testid="stSidebar"] * {
    color: #F8F4FA !important;
}

section[data-testid="stSidebar"]
div[role="radiogroup"] label {
    border-radius: 12px;
    transition: background 0.2s ease;
}

section[data-testid="stSidebar"]
div[role="radiogroup"] label:hover {
    background: rgba(230,224,240,0.18);
}

/* METRIC CARDS */

div[data-testid="stMetric"] {
    background: linear-gradient(
        135deg,
        #49352E,
        #34272F
    ) !important;

    border: 1px solid #A997BA !important;
    border-radius: 18px !important;
    padding: 20px !important;
    box-shadow: 0 8px 25px rgba(0,0,0,.18);
}

div[data-testid="stMetricLabel"] *,
div[data-testid="stMetricValue"] *,
div[data-testid="stMetricDelta"] * {
    color: #FFFFFF !important;
}

div[data-testid="stMetricValue"] {
    font-weight: 800;
}

/* ALL CONTAINERS */

div[data-testid="stVerticalBlockBorderWrapper"] {
    border: 1px solid rgba(
        230,224,240,0.4
    ) !important;
    border-radius: 20px !important;
}

/* BUTTONS */

.stButton button {
    background: linear-gradient(
        110deg,
        #E6E0F0,
        #CBB9E3
    ) !important;

    color: #241A2C !important;
    font-weight: 800 !important;
    font-size: 15px !important;

    border: 2px solid #F2EAF9 !important;
    border-radius: 14px !important;

    min-height: 52px !important;

    transition:
        transform 0.15s ease,
        box-shadow 0.15s ease;
}

.stButton button p,
.stButton button span {
    color: #241A2C !important;
    font-weight: 800 !important;
}

.stButton button:hover:not(:disabled) {
    transform: translateY(-2px);
    box-shadow: 0 6px 20px
        rgba(230,224,240,0.35);
}

.stButton button:disabled {
    background: #6C5D65 !important;
    color: #F2EDF2 !important;
    border: 1px solid #A69AA5 !important;
    opacity: 1 !important;
}

.stButton button:disabled p,
.stButton button:disabled span {
    color: #F2EDF2 !important;
}

/* BATTERY CARDS */

.tc-card {
    background: linear-gradient(
        145deg,
        #4A3533,
        #30262F
    ) !important;

    border: 1px solid #B8A5C8 !important;
    box-shadow: 0 10px 28px
        rgba(0,0,0,.25);
}

.tc-card-title,
.tc-battery-number,
.tc-number {
    color: #FFFFFF !important;
}

.tc-muted,
.tc-sub,
.tc-description,
.tc-status-sub,
.tc-status-label {
    color: #E9E0ED !important;
}

.tc-chip {
    color: #FFFFFF !important;
    border: 1px solid #CBB9E3 !important;
}

/* HERO */

.tc-hero {
    border: 1px solid #C5B4D9 !important;
    background: linear-gradient(
        125deg,
        #49342F,
        #2C2330
    ) !important;
}

.tc-heading,
.tc-status-main {
    color: #FFFFFF !important;
}

.tc-telemetry-row span,
.tc-row span {
    color: #E9E0ED !important;
}

.tc-telemetry-row strong,
.tc-row strong {
    color: #FFFFFF !important;
}

/* ALERT MESSAGES */

div[data-testid="stAlert"] {
    border-radius: 14px !important;
    border-width: 1px !important;
}

div[data-testid="stAlert"] p,
div[data-testid="stAlert"] span {
    font-weight: 600;
}

/* TABLES */

div[data-testid="stDataFrame"] {
    border-radius: 14px;
    overflow: hidden;
}

/* FOCUS ACCESSIBILITY */

button:focus-visible {
    outline: 3px solid #F5E66B !important;
    outline-offset: 3px;
}

/* SMALL SCREENS */

@media(max-width: 768px) {
    .block-container {
        padding: 1rem !important;
    }

    .tc-heading {
        font-size: 27px !important;
    }

    .tc-card {
        min-height: 220px !important;
    }
}

</style>
""", unsafe_allow_html=True)

# Start live dashboard after both theme stylesheets are registered.
dashboard()
