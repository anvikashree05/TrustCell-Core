
import json
import csv
from pathlib import Path
from datetime import datetime

import paho.mqtt.client as mqtt

# ---------------- FILE PATHS ----------------

BASE_DIR = Path(__file__).parent

OUTPUT_FILE = BASE_DIR / "latest_telemetry.json"
HISTORY_FILE = BASE_DIR / "telemetry_history.csv"

# ---------------- MQTT SETTINGS ----------------

BROKER = "broker.hivemq.com"
PORT = 1883
TOPIC = "trustcell/479288776406980609/telemetry"

# ---------------- CSV COLUMNS ----------------

CSV_FIELDS = [
    "timestamp",
    "temperature_C",
    "voltage_V",
    "current_A",
    "SoC_percent",
    "SoH_percent",
    "status",
    "source"
]


def save_latest_reading(data):
    temporary_file = OUTPUT_FILE.with_suffix(".tmp")

    temporary_file.write_text(
        json.dumps(data, indent=2),
        encoding="utf-8"
    )

    temporary_file.replace(OUTPUT_FILE)


def save_history_reading(data):
    file_exists = HISTORY_FILE.exists()

    with HISTORY_FILE.open(
        "a",
        newline="",
        encoding="utf-8"
    ) as file:

        writer = csv.DictWriter(
            file,
            fieldnames=CSV_FIELDS
        )

        if not file_exists or HISTORY_FILE.stat().st_size == 0:
            writer.writeheader()

        writer.writerow({
            field: data.get(field, "")
            for field in CSV_FIELDS
        })


# ---------------- MQTT CALLBACKS ----------------

def on_connect(client, userdata, flags, reason_code, properties):
    print("Connected to MQTT broker:", reason_code)

    if reason_code == 0:
        client.subscribe(TOPIC)
        print("Listening for TrustCell battery data...")
        print("Topic:", TOPIC)
    else:
        print("MQTT connection failed:", reason_code)


def on_message(client, userdata, message):
    try:
        battery_data = json.loads(
            message.payload.decode("utf-8")
        )

        # Add the time when Python received the reading.
        battery_data["timestamp"] = datetime.now().astimezone().isoformat(
            timespec="seconds"
        )

        # Save the newest reading.
        save_latest_reading(battery_data)

        # Save the reading permanently in CSV history.
        save_history_reading(battery_data)

        print("\n========== TRUSTCELL LIVE DATA ==========")
        print("Timestamp   :", battery_data["timestamp"])
        print("Temperature :", battery_data.get("temperature_C"), "°C")
        print("Voltage     :", battery_data.get("voltage_V"), "V")
        print("Current     :", battery_data.get("current_A"), "A")
        print("SoC         :", battery_data.get("SoC_percent"), "%")
        print("SoH         :", battery_data.get("SoH_percent"), "%")
        print("Status      :", battery_data.get("status"))
        print("Saved to    :", OUTPUT_FILE.name)
        print("History     :", HISTORY_FILE.name)
        print("=========================================")

    except Exception as error:
        print("Could not process message:", error)


# ---------------- MQTT CLIENT ----------------

client = mqtt.Client(
    callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
    client_id="TrustCellPythonReceiver"
)

client.on_connect = on_connect
client.on_message = on_message

print("Connecting to TrustCell MQTT broker...")

client.connect(BROKER, PORT, 60)

client.loop_forever()
