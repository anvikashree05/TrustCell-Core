"""TrustCell MQTT receiver with live independent virtual battery models and OLED state publishing."""
import json
import csv
from pathlib import Path
from datetime import datetime
import paho.mqtt.client as mqtt
from trustcell_dual_battery import DualBattery

BASE_DIR = Path(__file__).resolve().parent
OUTPUT_FILE = BASE_DIR / 'latest_telemetry.json'
BROKER = 'broker.hivemq.com'
PORT = 1883
TOPIC = 'trustcell/483299613273694209/telemetry'
BATTERY_STATE_TOPIC = 'trustcell/483299613273694209/battery_state'
CSV_FIELDS = [
    'timestamp', 'temperature_C', 'voltage_V', 'current_A',
    'SoC_percent', 'SoH_percent', 'status', 'source',
    'emergency_active', 'primary_isolated', 'backup_active',
    'reset_eligible', 'power_source', 'operating_mode',
    'model_primary_SoC_percent', 'model_backup_SoC_percent',
    'model_active_source', 'model_auxiliary_current_A',
]
model = DualBattery()

def save_latest_reading(data):
    temporary_file = OUTPUT_FILE.with_suffix('.tmp')
    temporary_file.write_text(json.dumps(data, indent=2), encoding='utf-8')
    temporary_file.replace(OUTPUT_FILE)

def save_history_reading(data):
    file_path = BASE_DIR / 'live_dual_battery_history.csv'
    exists = file_path.exists()
    with file_path.open('a', newline='', encoding='utf-8') as file:
        writer = csv.DictWriter(file, fieldnames=CSV_FIELDS)
        if not exists or file_path.stat().st_size == 0:
            writer.writeheader()
        writer.writerow({field: data.get(field, '') for field in CSV_FIELDS})

def on_connect(client, userdata, flags, reason_code, properties):
    print('Connected to MQTT broker:', reason_code)
    if reason_code == 0:
        client.subscribe(TOPIC)
        print('Listening for LIVE TrustCell telemetry:', TOPIC)
        print('Publishing model battery state to:', BATTERY_STATE_TOPIC)

def on_message(client, userdata, message):
    if message.topic != TOPIC:
        return
    try:
        data = json.loads(message.payload.decode('utf-8'))
        if not isinstance(data, dict):
            raise ValueError('MQTT payload is not a JSON object')
        data['timestamp'] = datetime.now().astimezone().isoformat(timespec='seconds')
        data.update(model.update(data))
        save_latest_reading(data)
        save_history_reading(data)

        battery_state = {
            'primary_soc': round(float(data['model_primary_SoC_percent']), 2),
            'backup_soc': round(float(data['model_backup_SoC_percent']), 2),
            'active_source': str(data['model_active_source']),
        }
        payload = json.dumps(battery_state, separators=(',', ':'))
        result = client.publish(BATTERY_STATE_TOPIC, payload, qos=0, retain=False)
        if result.rc != mqtt.MQTT_ERR_SUCCESS:
            print('Battery state publish failed:', result.rc)

        print(f"{data.get('temperature_C')}°C | "
              f"Wokwi emergency={data.get('emergency_active')} | "
              f"Model source={data['model_active_source']} | "
              f"Primary={data['model_primary_SoC_percent']:.2f}% | "
              f"Backup={data['model_backup_SoC_percent']:.2f}% | "
              f"MQTT state publish={result.rc == mqtt.MQTT_ERR_SUCCESS}")
    except Exception as error:
        print('Could not process message:', error)

client = mqtt.Client(
    callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
    client_id='TrustCellCloudBatteryReceiver'
)
client.on_connect = on_connect
client.on_message = on_message
print('Connecting to TrustCell MQTT broker...')
client.connect(BROKER, PORT, 60)
client.loop_forever()
