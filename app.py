
import json
import time
from pathlib import Path
from datetime import datetime

import pandas as pd
import streamlit as st


# =====================================================
# TRUSTCELL - LIVE EV BATTERY MONITORING
# =====================================================

BASE = Path(__file__).resolve().parent
LIVE_FILE = BASE / "latest_telemetry.json"
HISTORY_FILE = BASE / "telemetry_history.csv"

st.set_page_config(
    page_title="TrustCell | Live EV Battery",
    page_icon="🔋",
    layout="wide",
    initial_sidebar_state="expanded",
)

# =====================================================
# DASHBOARD DESIGN
# =====================================================

st.markdown(
    """
    <style>
    .block-container {
        padding-top: 1.5rem;
        padding-bottom: 2rem;
    }

    div[data-testid="stMetric"] {
        background-color: rgba(120, 140, 160, 0.09);
        border: 1px solid rgba(120, 140, 160, 0.18);
        border-radius: 12px;
        padding: 16px;
    }

    div[data-testid="stMetricLabel"] {
        font-size: 15px;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

st.title("🔋 TRUSTCELL")
st.subheader("Live EV Battery Health & Safety Monitoring")

st.caption(
    "Wokwi ESP32 → MQTT → Python Receiver → "
    "Real-Time Streamlit Dashboard"
)

st.sidebar.title("🔋 TrustCell Controls")

st.sidebar.info(
    "Live monitoring uses telemetry received "
    "from the Wokwi ESP32 simulation."
)

st.sidebar.markdown("### Temperature thresholds")
st.sidebar.write("Normal: below 45°C")
st.sidebar.write("Warning: 45°C to below 55°C")
st.sidebar.write("Critical: 55°C and above")

st.sidebar.divider()

st.sidebar.caption(
    "Emergency switching will be connected "
    "after live monitoring is verified."
)


# =====================================================
# HELPERS
# =====================================================

def get_number(data, key):
    try:
        value = float(data.get(key))
        if pd.isna(value):
            return None
        return value
    except (TypeError, ValueError):
        return None


def display_number(value, digits=1, suffix=""):
    if value is None:
        return "N/A"
    return f"{value:.{digits}f}{suffix}"


def get_flag(data, key):
    value = data.get(key)

    if isinstance(value, bool):
        return value

    if isinstance(value, str):
        return value.strip().lower() == "true"

    return False


def read_telemetry():
    if not LIVE_FILE.exists():
        return None, "Telemetry file not found"

    try:
        with LIVE_FILE.open("r", encoding="utf-8") as file:
            data = json.load(file)

        if not isinstance(data, dict):
            return None, "Invalid telemetry format"

        return data, None

    except Exception as error:
        return None, str(error)


# =====================================================
# LIVE DASHBOARD - REFRESH EVERY 2 SECONDS
# =====================================================

@st.fragment(run_every="2s")
def live_dashboard():

    data, error = read_telemetry()

    if error:
        st.error(f"Cannot read live battery data: {error}")
        st.info(
            "Start the Wokwi simulation and "
            "run python receiver.py."
        )
        return

    # -------------------------------------------------
    # CONNECTION STATUS
    # -------------------------------------------------

    age = max(0, time.time() - LIVE_FILE.stat().st_mtime)
    is_live = age <= 12

    st.markdown("### 📡 Simulation Connection")

    if is_live:
        st.success(
            "🟢 LIVE — Receiving recent Wokwi battery data"
        )
    else:
        st.warning(
            f"🟠 DISCONNECTED / STALE — "
            f"Last saved data is {age:.0f} seconds old"
        )

    st.caption(
        "Latest telemetry timestamp: "
        + str(data.get("timestamp", "Not reported"))
    )

    # -------------------------------------------------
    # BATTERY DATA
    # -------------------------------------------------

    temp = get_number(data, "temperature_C")
    voltage = get_number(data, "voltage_V")
    current = get_number(data, "current_A")
    soc = get_number(data, "SoC_percent")
    soh = get_number(data, "SoH_percent")

    status = str(
        data.get("status", "UNKNOWN")
    ).upper()

    st.divider()
        # -------------------------------------------------
    # LIVE OPERATING MODE
    # -------------------------------------------------

    st.markdown("### 🚗 EV Operating Mode")

    operating_mode = str(
        data.get("operating_mode", "NOT REPORTED")
    ).upper()

    if operating_mode == "RIDING":
        st.info("🚗 RIDING MODE — EV battery is discharging")

    elif operating_mode == "CHARGING":
        st.success("⚡ CHARGING MODE — EV battery is charging")

    elif operating_mode == "EMERGENCY":
        st.error("🚨 EMERGENCY MODE — Primary battery isolated")

    else:
        st.warning(f"Operating mode: {operating_mode}") 
    st.markdown("### 🔋 Live EV Battery Readings")

    col1, col2, col3 = st.columns(3)

    col1.metric(
        "🌡️ Temperature",
        display_number(temp, 1, " °C")
    )

    col2.metric(
        "⚡ Battery Voltage",
        display_number(voltage, 1, " V")
    )

    col3.metric(
        "🔌 Battery Current",
        display_number(current, 2, " A")
    )

    col4, col5, col6 = st.columns(3)

    col4.metric(
        "🔋 State of Charge",
        display_number(soc, 2, "%")
    )

    col5.metric(
        "💚 State of Health",
        display_number(soh, 2, "%")
    )

    col6.metric(
        "🚦 Battery Status",
        status
    )

    # -------------------------------------------------
    # BATTERY CHARGE INDICATOR
    # -------------------------------------------------

    st.markdown("### 🔋 Battery Charge Level")

    if soc is not None:
        st.progress(
            max(0.0, min(1.0, soc / 100.0))
        )
        st.caption(f"Simulated battery charge: {soc:.2f}%")
    else:
        st.info("Battery charge is not reported.")

    # -------------------------------------------------
    # BATTERY HEALTH
    # -------------------------------------------------

    st.markdown("### 💚 Battery Health Detector")

    if soh is None:
        st.warning("Battery health value unavailable.")

    elif soh >= 80:
        st.success(
            f"Battery health: {soh:.2f}% — "
            "Healthy simulated battery condition"
        )

    elif soh >= 60:
        st.warning(
            f"Battery health: {soh:.2f}% — "
            "Degraded simulated battery condition"
        )

    else:
        st.error(
            f"Battery health: {soh:.2f}% — "
            "Low simulated battery health"
        )

    st.caption(
        "SoH is currently calculated by the Wokwi "
        "simulation logic, not measured from a physical EV."
    )

    # -------------------------------------------------
    # SAFETY MONITORING
    # -------------------------------------------------

    st.divider()
    st.markdown("### 🚨 Temperature & Safety Detection")

    if not is_live:
        st.warning(
            "Safety status is based on the last saved "
            "reading. Live monitoring is currently stale."
        )

    if status == "CRITICAL" or (
        temp is not None and temp >= 55
    ):
        st.error(
            "🚨 CRITICAL BATTERY CONDITION DETECTED!"
        )

        st.error(
            "Battery temperature or electrical condition "
            "has crossed the simulated critical threshold."
        )

    elif status == "WARNING" or (
        temp is not None and temp >= 45
    ):
        st.warning(
            "⚠️ WARNING — Battery temperature or "
            "electrical condition requires attention."
        )

    elif status == "NORMAL":
        st.success(
            "✅ Battery is operating within "
            "simulated normal limits."
        )

    else:
        st.info("Battery safety status unavailable.")

    # -------------------------------------------------
    # EMERGENCY PROTECTION
    # -------------------------------------------------

    st.divider()
    st.markdown("### 🛡️ Emergency Battery Protection")

    emergency_supported = (
        "emergency_active" in data
    )

    if emergency_supported:

        emergency = get_flag(
            data, "emergency_active"
        )

        isolated = get_flag(
            data, "primary_isolated"
        )

        backup = get_flag(
            data, "backup_active"
        )

        if emergency:
            st.error(
                "🚨 SIMULATED EMERGENCY PROTECTION ACTIVE"
            )
        else:
            st.success(
                "Emergency protection on standby"
            )

        e1, e2, e3 = st.columns(3)

        e1.metric(
            "Primary Battery",
            "ISOLATED" if isolated else "CONNECTED"
        )

        e2.metric(
            "Secondary Safety Battery",
            "ACTIVE" if backup else "STANDBY"
        )

        e3.metric(
            "Power Source",
            str(
                data.get(
                    "power_source", "NOT REPORTED"
                )
            )
        )

        st.write(
            "Emergency reason:",
            data.get("emergency_reason", "NONE")
        )
        
        # SECONDARY BATTERY CHARGE LEVEL

        backup_soc = get_number(
            data, "backup_SoC_percent"
        )

        st.markdown("#### 🔋 Secondary Safety Battery")

        if backup_soc is not None:
            st.metric(
                "Backup Battery Charge",
                f"{backup_soc:.2f}%"
            )

            st.progress(
                max(0.0, min(1.0, backup_soc / 100.0))
            )

            if backup_soc <= 20:
                st.error("⚠️ Backup battery charge is critically low")

        else:
            st.info("Backup battery charge not reported")
    else:
        st.info(
            "Emergency switching telemetry is not "
            "connected yet. Overheating detection is "
            "working as a monitoring feature."
        )

        st.warning(
            "Secondary battery activation has not "
            "been verified. No battery switching "
            "is being claimed."
        )

    # -------------------------------------------------
    # LIVE GRAPHS
    # -------------------------------------------------

    st.divider()
    st.markdown("### 📈 Live Battery Monitoring Graphs")

    if not HISTORY_FILE.exists():
        st.info(
            "Waiting for telemetry_history.csv"
        )
        return

    try:
        history = pd.read_csv(HISTORY_FILE)

        if history.empty:
            st.info("No telemetry history recorded yet.")
            return

        if "timestamp" in history.columns:
            history["timestamp"] = pd.to_datetime(
                history["timestamp"],
                errors="coerce",
                utc=True
            )

            history = history.dropna(
                subset=["timestamp"]
            )

            history = history.sort_values(
                "timestamp"
            )

            history = history.tail(100)

            history = history.set_index(
                "timestamp"
            )

        charts = [
            ("🌡️ Temperature Trend", "temperature_C"),
            ("⚡ Voltage Trend", "voltage_V"),
            ("🔌 Current Trend", "current_A"),
            ("🔋 Charge Trend", "SoC_percent"),
            ("💚 Health Trend", "SoH_percent")
        ]

        for title, column in charts:

            if column not in history.columns:
                continue

            st.markdown(f"#### {title}")

            values = pd.to_numeric(
                history[column],
                errors="coerce"
            )

            st.line_chart(values)

        # ---------------------------------------------
        # RECENT RECORDS
        # ---------------------------------------------

        st.markdown("### 📋 Recent Live Readings")

        st.dataframe(
            history.tail(10),
            use_container_width=True
        )

    except Exception as error:
        st.warning(
            f"Unable to display telemetry history: {error}"
        )

    st.divider()

    st.caption(
        "TrustCell live digital simulation. "
        "No physical EV battery or power-switching "
        "hardware is connected."
    )


live_dashboard()
