
#include <DHTesp.h>
#include <Wire.h>
#include <LiquidCrystal_I2C.h>
#include <math.h>
#include <WiFi.h>
#include <PubSubClient.h>
#include <Adafruit_GFX.h>
#include <Adafruit_SSD1306.h>

// ===================================================
// TRUSTCELL - EV BATTERY SAFETY CONTROLLER
// CLOUD DEPLOYMENT EDITION
// Physical RESET + Remote Dashboard RESET
// ===================================================

const char* WIFI_NAME = "Wokwi-GUEST";
const char* WIFI_PASSWORD = "";

const char* MQTT_SERVER = "broker.hivemq.com";
const int MQTT_PORT = 1883;

const char* MQTT_TOPIC =
  "trustcell/483299613273694209/telemetry";

const char* BATTERY_STATE_TOPIC =
  "trustcell/483299613273694209/battery_state";

const char* RESET_COMMAND_TOPIC =
  "trustcell/483299613273694209/reset_command";

const char* RESET_RESULT_TOPIC =
  "trustcell/483299613273694209/reset_result";

WiFiClient wifiClient;
PubSubClient mqtt(wifiClient);

// Hardware pins
const int DHT_PIN = 15;
const int PRIMARY_LED = 25;
const int BACKUP_LED = 26;
const int RESET_BUTTON = 27;
const int RELAY_PIN = 32;

DHTesp dht;
LiquidCrystal_I2C lcd(0x27, 16, 2);
Adafruit_SSD1306 oled(128, 64, &Wire, -1);

bool oledReady = false;

// Python virtual battery values
float modelPrimarySOC = 0.0f;
float modelBackupSOC = 0.0f;
String modelSource = "UNKNOWN";
bool modelDataReceived = false;
unsigned long lastModelUpdate = 0;

// Local simulation values
float soc = 82.0f;
float soh = 96.0f;
float voltage = 350.0f;
float currentA = 0.0f;
float backupSOC = 100.0f;

String operatingMode = "RIDING";
String powerSource = "PRIMARY";
String emergencyReason = "NONE";

bool emergencyActive = false;
bool primaryIsolated = false;
bool backupActive = false;

const float WARNING_TEMP = 45.0f;
const float CRITICAL_TEMP = 55.0f;
const float RESET_TEMP = 40.0f;
const float LOW_VOLTAGE = 330.0f;

const unsigned long RECOVERY_WAIT_MS = 30000UL;
unsigned long recoveryStart = 0;
bool resetEligible = false;

unsigned long lastPublish = 0;
unsigned long lastWiFiAttempt = 0;
unsigned long lastMQTTAttempt = 0;
unsigned long lastModeChange = 0;

const unsigned long PUBLISH_INTERVAL = 2000UL;
const unsigned long MODE_INTERVAL = 30000UL;
const unsigned long RETRY_INTERVAL = 5000UL;

unsigned long stepCount = 0;

// Remote reset request state
bool remoteResetPending = false;
String pendingResetId = "";
const size_t RESET_ID_MAX = 48;

// ===================================================
// WIFI
// ===================================================

void connectWiFi() {
  Serial.println("Connecting to Wokwi WiFi...");

  WiFi.mode(WIFI_STA);
  WiFi.begin(WIFI_NAME, WIFI_PASSWORD, 6);

  lastWiFiAttempt = millis();
  unsigned long start = millis();

  while (
    WiFi.status() != WL_CONNECTED &&
    millis() - start < 15000UL
  ) {
    delay(500);
    Serial.print(".");
  }

  if (WiFi.status() == WL_CONNECTED) {
    Serial.println("\nWiFi connected!");
    Serial.println(WiFi.localIP());
  } else {
    Serial.println("\nWiFi connection failed");
  }
}

// ===================================================
// MQTT JSON HELPERS
// ===================================================

bool readJsonNumber(
  const char* json,
  const char* key,
  float& result
) {
  const char* found = strstr(json, key);
  if (!found) return false;

  const char* colon = strchr(found, ':');
  if (!colon) return false;

  result = atof(colon + 1);
  return isfinite(result);
}

bool readJsonString(
  const char* json,
  const char* key,
  String& result
) {
  const char* found = strstr(json, key);
  if (!found) return false;

  const char* colon = strchr(found, ':');
  if (!colon) return false;

  const char* first = strchr(colon + 1, '"');
  if (!first) return false;

  const char* last = strchr(first + 1, '"');
  if (!last) return false;

  result = "";

  for (const char* p = first + 1; p < last; p++) {
    result += *p;
  }

  return true;
}

// ===================================================
// MQTT RESET RESPONSE
// ===================================================

void publishResetResult(
  const String& requestId,
  bool accepted,
  const char* reason
) {
  char payload[256];

  snprintf(
    payload,
    sizeof(payload),
    "{\"request_id\":\"%s\","
    "\"accepted\":%s,"
    "\"reason\":\"%s\","
    "\"emergency_active\":%s,"
    "\"power_source\":\"%s\"}",
    requestId.c_str(),
    accepted ? "true" : "false",
    reason,
    emergencyActive ? "true" : "false",
    powerSource.c_str()
  );

  bool sent = mqtt.publish(
    RESET_RESULT_TOPIC,
    payload,
    false
  );

  Serial.print("REMOTE RESET RESULT: ");
  Serial.println(payload);
  Serial.print("Result publish: ");
  Serial.println(sent ? "SUCCESS" : "FAILED");
}

// ===================================================
// MQTT CALLBACK
// ===================================================

void mqttCallback(
  char* topic,
  byte* payload,
  unsigned int length
) {
  char buffer[512];

  if (length == 0 || length >= sizeof(buffer)) {
    return;
  }

  memcpy(buffer, payload, length);
  buffer[length] = '\0';

  // Python model -> OLED
  if (strcmp(topic, BATTERY_STATE_TOPIC) == 0) {

    float p, b;
    String source;

    if (!readJsonNumber(
      buffer, "\"primary_soc\"", p
    )) return;

    if (!readJsonNumber(
      buffer, "\"backup_soc\"", b
    )) return;

    if (!readJsonString(
      buffer, "\"active_source\"", source
    )) return;

    if (
      p < 0 || p > 100 ||
      b < 0 || b > 100
    ) return;

    if (
      source != "PRIMARY" &&
      source != "BACKUP" &&
      source != "NONE"
    ) return;

    modelPrimarySOC = p;
    modelBackupSOC = b;
    modelSource = source;

    lastModelUpdate = millis();
    modelDataReceived = true;

    Serial.printf(
      "PYTHON BATTERIES: "
      "Primary=%.2f%% Backup=%.2f%% Source=%s\n",
      p, b, modelSource.c_str()
    );

    return;
  }

  // Dashboard -> remote reset request
  if (strcmp(topic, RESET_COMMAND_TOPIC) == 0) {

    String command;
    String requestId;

    if (!readJsonString(
      buffer, "\"command\"", command
    )) return;

    if (!readJsonString(
      buffer, "\"request_id\"", requestId
    )) return;

    if (command != "RESET") return;

    if (
      requestId.length() == 0 ||
      requestId.length() > RESET_ID_MAX
    ) return;

    for (unsigned int i = 0; i < requestId.length(); i++) {
      char c = requestId[i];

      if (!isalnum((unsigned char)c) && c != '-') {
        return;
      }
    }

    if (remoteResetPending) {
      publishResetResult(
        requestId,
        false,
        "CONTROLLER_BUSY"
      );
      return;
    }

    pendingResetId = requestId;
    remoteResetPending = true;

    Serial.println(
      "Dashboard RESET request received"
    );
  }
}

// ===================================================
// MQTT CONNECTION - CLOUD DEPLOYMENT
// ===================================================

void connectMQTT() {
  if (WiFi.status() != WL_CONNECTED) return;

  String clientId =
    "TrustCellCloud-" +
    String((uint32_t)ESP.getEfuseMac(), HEX);

  Serial.print("Connecting to MQTT...");

  if (mqtt.connect(clientId.c_str())) {
    Serial.println("Connected!");

    mqtt.subscribe(BATTERY_STATE_TOPIC);
    mqtt.subscribe(RESET_COMMAND_TOPIC);

    Serial.println(
      "Subscribed to Python battery state"
    );

    Serial.println(
      "Subscribed to dashboard RESET commands"
    );

  } else {
    Serial.print("Failed, state: ");
    Serial.println(mqtt.state());
  }
}

// ===================================================
// EMERGENCY ACTIVATION
// ===================================================

void activateEmergency(String reason) {
  if (emergencyActive) return;

  emergencyActive = true;
  primaryIsolated = true;
  backupActive = true;

  emergencyReason = reason;
  powerSource = "BACKUP";
  operatingMode = "EMERGENCY";

  resetEligible = false;
  recoveryStart = 0;
  currentA = 0.0f;

  digitalWrite(PRIMARY_LED, LOW);
  digitalWrite(BACKUP_LED, HIGH);
  digitalWrite(RELAY_PIN, LOW);

  Serial.println("\n!!! TRUSTCELL EMERGENCY !!!");
  Serial.println("Primary battery ISOLATED");
  Serial.println("Backup battery ACTIVE");
  Serial.print("Reason: ");
  Serial.println(reason);
}

// ===================================================
// RECOVERY VERIFICATION
// ===================================================

void updateRecovery(
  float temperature,
  bool sensorValid
) {
  if (!emergencyActive) {
    recoveryStart = 0;
    resetEligible = false;
    return;
  }

  bool safeForRecovery =
    sensorValid &&
    temperature < RESET_TEMP &&
    voltage >= LOW_VOLTAGE;

  if (!safeForRecovery) {
    recoveryStart = 0;
    resetEligible = false;
    return;
  }

  if (recoveryStart == 0) {
    recoveryStart = millis();
  }

  if (
    millis() - recoveryStart >= RECOVERY_WAIT_MS
  ) {
    resetEligible = true;
  }
}

// ===================================================
// COMMON RESET SAFETY LOGIC
// ===================================================

bool resetEmergency(
  float temperature,
  bool sensorValid
) {
  if (!emergencyActive) {
    Serial.println("RESET DENIED: No emergency");
    return false;
  }

  if (
    !resetEligible ||
    !sensorValid ||
    temperature >= RESET_TEMP ||
    voltage < LOW_VOLTAGE
  ) {
    Serial.println(
      "RESET DENIED: Recovery checks not passed"
    );
    return false;
  }

  emergencyActive = false;
  primaryIsolated = false;
  backupActive = false;

  emergencyReason = "NONE";
  resetEligible = false;
  recoveryStart = 0;

  powerSource = "PRIMARY";
  operatingMode = "RIDING";
  currentA = 0.0f;
  lastModeChange = millis();

  digitalWrite(PRIMARY_LED, HIGH);
  digitalWrite(BACKUP_LED, LOW);
  digitalWrite(RELAY_PIN, HIGH);

  Serial.println("EMERGENCY RESET SUCCESSFUL");
  Serial.println("Primary logically reconnected");
  Serial.println("Backup returned to standby");

  return true;
}

// ===================================================
// OLED BATTERY DISPLAY
// ===================================================

void drawBatteryBar(
  int x,
  int y,
  float percent
) {
  percent = constrain(percent, 0.0f, 100.0f);

  oled.drawRect(
    x, y, 70, 10, SSD1306_WHITE
  );

  oled.fillRect(
    x + 70, y + 3, 3, 4, SSD1306_WHITE
  );

  int fillWidth =
    (int)((percent / 100.0f) * 66.0f);

  if (fillWidth > 0) {
    oled.fillRect(
      x + 2, y + 2,
      fillWidth, 6,
      SSD1306_WHITE
    );
  }
}

void updateOLED() {
  if (!oledReady) return;

  bool freshModel =
    modelDataReceived &&
    millis() - lastModelUpdate < 10000UL;

  float shownPrimary =
    freshModel ? modelPrimarySOC : soc;

  float shownBackup =
    freshModel ? modelBackupSOC : backupSOC;

  String shownSource =
    freshModel ? modelSource : powerSource;

  oled.clearDisplay();
  oled.setTextColor(SSD1306_WHITE);
  oled.setTextSize(1);

  oled.setCursor(0, 0);

  oled.print(
    freshModel
      ? "TRUSTCELL PYTHON LIVE"
      : "TRUSTCELL LOCAL DATA"
  );

  oled.drawLine(
    0, 10, 127, 10, SSD1306_WHITE
  );

  oled.setCursor(0, 15);
  oled.print("PRI");
  drawBatteryBar(26, 14, shownPrimary);

  oled.setCursor(103, 15);
  oled.print((int)round(shownPrimary));
  oled.print("%");

  oled.setCursor(0, 30);
  oled.print("BAK");
  drawBatteryBar(26, 29, shownBackup);

  oled.setCursor(103, 30);
  oled.print((int)round(shownBackup));
  oled.print("%");

  oled.setCursor(0, 44);
  oled.print("SOURCE: ");
  oled.print(shownSource);

  oled.setCursor(0, 55);

  if (resetEligible) {
    oled.print("READY: PRESS RESET");
  } else if (emergencyActive) {
    oled.print("EMERGENCY ACTIVE");
  } else {
    oled.print("MODE: " + operatingMode);
  }

  oled.display();
}

// ===================================================
// SETUP
// ===================================================

void setup() {
  Serial.begin(115200);

  pinMode(PRIMARY_LED, OUTPUT);
  pinMode(BACKUP_LED, OUTPUT);
  pinMode(RESET_BUTTON, INPUT_PULLUP);
  pinMode(RELAY_PIN, OUTPUT);

  digitalWrite(RELAY_PIN, HIGH);
  digitalWrite(PRIMARY_LED, HIGH);
  digitalWrite(BACKUP_LED, LOW);

  dht.setup(DHT_PIN, DHTesp::DHT22);
  Wire.begin(21, 22);

  lcd.init();
  lcd.backlight();

  lcd.setCursor(0, 0);
  lcd.print("TrustCell");

  lcd.setCursor(0, 1);
  lcd.print("Starting...");

  oledReady = oled.begin(
    SSD1306_SWITCHCAPVCC,
    0x3C
  );

  if (!oledReady) {
    Serial.println(
      "OLED not detected at 0x3C"
    );
  } else {
    updateOLED();
  }

  connectWiFi();

  mqtt.setServer(
    MQTT_SERVER,
    MQTT_PORT
  );

  mqtt.setCallback(mqttCallback);
  mqtt.setBufferSize(1024);
  mqtt.setKeepAlive(30);
  mqtt.setSocketTimeout(5);

  connectMQTT();

  lastModeChange = millis();

  lcd.clear();
  lcd.print("TrustCell Ready");

  Serial.println(
    "TRUSTCELL SIMULATION READY"
  );

  Serial.println(
    "Physical + Dashboard RESET supported"
  );
}

// ===================================================
// MAIN LOOP
// ===================================================

void loop() {

  // Keep the local safety controller running
  // even if WiFi or MQTT is temporarily offline.

  if (WiFi.status() != WL_CONNECTED) {
    if (
      millis() - lastWiFiAttempt >= RETRY_INTERVAL
    ) {
      lastWiFiAttempt = millis();
      WiFi.reconnect();
    }
  }

  if (
    WiFi.status() == WL_CONNECTED &&
    !mqtt.connected()
  ) {
    if (
      millis() - lastMQTTAttempt >= RETRY_INTERVAL
    ) {
      lastMQTTAttempt = millis();
      connectMQTT();
    }
  }

  if (mqtt.connected()) {
    mqtt.loop();
  }

  // Read sensor
  TempAndHumidity sensor =
    dht.getTempAndHumidity();

  bool sensorValid =
    !isnan(sensor.temperature);

  float tempC =
    sensorValid
      ? sensor.temperature
      : -999.0f;

  // Emergency checks
  if (!sensorValid) {
    activateEmergency("SENSOR_FAILURE");
  } else if (tempC >= CRITICAL_TEMP) {
    activateEmergency("OVERHEATING");
  } else if (voltage < LOW_VOLTAGE) {
    activateEmergency("LOW_VOLTAGE");
  }

  updateRecovery(tempC, sensorValid);

  // Physical RESET
  static bool previousButtonState = HIGH;
  static unsigned long lastButtonPress = 0;

  bool buttonState =
    digitalRead(RESET_BUTTON);

  if (
    previousButtonState == HIGH &&
    buttonState == LOW &&
    millis() - lastButtonPress > 300UL
  ) {
    lastButtonPress = millis();
    resetEmergency(tempC, sensorValid);
  }

  previousButtonState = buttonState;

  // Remote RESET
  if (remoteResetPending) {

    remoteResetPending = false;

    String requestId = pendingResetId;
    pendingResetId = "";

    bool wasEmergency = emergencyActive;

    bool accepted =
      resetEmergency(tempC, sensorValid);

    const char* reason;

    if (accepted) {
      reason = "RESET_SUCCESSFUL";
    } else if (!wasEmergency) {
      reason = "NO_ACTIVE_EMERGENCY";
    } else {
      reason = "RECOVERY_CHECKS_NOT_PASSED";
    }

    if (mqtt.connected()) {
      publishResetResult(
        requestId,
        accepted,
        reason
      );
    }
  }

  // Regular telemetry
  if (
    millis() - lastPublish < PUBLISH_INTERVAL
  ) {
    delay(10);
    return;
  }

  lastPublish = millis();
  stepCount++;

  // Virtual operating modes
  if (!emergencyActive) {

    if (
      millis() - lastModeChange >= MODE_INTERVAL
    ) {
      lastModeChange = millis();

      if (operatingMode == "RIDING") {
        operatingMode = "CHARGING";
      } else {
        operatingMode = "RIDING";
      }

      Serial.print("MODE CHANGED: ");
      Serial.println(operatingMode);
    }

    if (operatingMode == "RIDING") {

      currentA =
        35.0f +
        18.0f * sin(stepCount * 0.18f);

      soc -= 0.08f;
      if (soc < 0) soc = 0;

    } else if (operatingMode == "CHARGING") {

      currentA = -22.0f;

      soc += 0.12f;
      if (soc > 100) soc = 100;
    }

    if (sensorValid && tempC > 40.0f) {
      soh -= 0.002f;
    }

    if (soh < 0) soh = 0;

  } else {

    currentA = 0.0f;

    if (backupSOC > 0) {
      backupSOC -= 0.02f;
    }

    if (backupSOC < 0) {
      backupSOC = 0;
    }

    if (backupSOC <= 0) {
      backupActive = false;
      powerSource = "NONE";
    }
  }

  digitalWrite(
    PRIMARY_LED,
    primaryIsolated ? LOW : HIGH
  );

  digitalWrite(
    BACKUP_LED,
    backupActive ? HIGH : LOW
  );

  String status = "NORMAL";

  if (emergencyActive) {
    status = "CRITICAL";
  } else if (
    (sensorValid && tempC >= WARNING_TEMP) ||
    voltage < 340.0f
  ) {
    status = "WARNING";
  }

  // LCD
  lcd.clear();

  if (emergencyActive) {

    if (resetEligible) {

      lcd.setCursor(0, 0);
      lcd.print("CHECKS PASSED");

      lcd.setCursor(0, 1);
      lcd.print("PRESS RESET");

    } else if (recoveryStart != 0) {

      unsigned long secondsPassed =
        (millis() - recoveryStart) / 1000UL;

      lcd.setCursor(0, 0);
      lcd.print("RECOVERY CHECK");

      lcd.setCursor(0, 1);
      lcd.print("WAIT ");
      lcd.print(secondsPassed);
      lcd.print("/30 SEC");

    } else {

      lcd.setCursor(0, 0);
      lcd.print("!! EMERGENCY !!");

      lcd.setCursor(0, 1);

      lcd.print(
        backupActive
          ? "BACKUP ACTIVE"
          : "BACKUP EMPTY"

      );
    }

  } else {

    lcd.setCursor(0, 0);
    lcd.print(operatingMode);

    lcd.setCursor(0, 1);
    lcd.print("SOC:");
    lcd.print(soc, 1);
    lcd.print("%");

    if (sensorValid) {
      lcd.print(" T:");
      lcd.print((int)tempC);
    }
  }

  updateOLED();

  // MQTT telemetry JSON
  char payload[768];

  snprintf(
    payload,
    sizeof(payload),
    "{"
    "\"temperature_C\":%.2f,"
    "\"SoC_percent\":%.2f,"
    "\"SoH_percent\":%.2f,"
    "\"voltage_V\":%.2f,"
    "\"current_A\":%.2f,"
    "\"status\":\"%s\","
    "\"source\":\"Wokwi digital simulation\","
    "\"operating_mode\":\"%s\","
    "\"emergency_active\":%s,"
    "\"emergency_reason\":\"%s\","
    "\"primary_isolated\":%s,"
    "\"backup_active\":%s,"
    "\"backup_SoC_percent\":%.2f,"
    "\"power_source\":\"%s\","
    "\"sensor_valid\":%s,"
    "\"reset_eligible\":%s,"
    "\"recovery_seconds\":%lu"
    "}",
    tempC,
    soc,
    soh,
    voltage,
    currentA,
    status.c_str(),
    operatingMode.c_str(),
    emergencyActive ? "true" : "false",
    emergencyReason.c_str(),
    primaryIsolated ? "true" : "false",
    backupActive ? "true" : "false",
    backupSOC,
    powerSource.c_str(),
    sensorValid ? "true" : "false",
    resetEligible ? "true" : "false",
    recoveryStart == 0
      ? 0UL
      : (unsigned long)(
          (millis() - recoveryStart) / 1000UL
        )
  );

  if (mqtt.connected()) {
    bool sent = mqtt.publish(
      MQTT_TOPIC,
      payload
    );

    Serial.print("MQTT publish: ");
    Serial.println(
      sent ? "SUCCESS" : "FAILED"
    );
  }

  Serial.println("\n========== TRUSTCELL ==========");
  Serial.println(payload);
}
