
#include <DHTesp.h>
#include <Wire.h>
#include <LiquidCrystal_I2C.h>
#include <math.h>
#include <WiFi.h>
#include <HTTPClient.h>
#include <WiFiClientSecure.h>

const char* WIFI_NAME = "Wokwi-GUEST";
const char* WIFI_PASSWORD = "";

const char* SERVER_URL =
  "https://numeral-carried-flick.ngrok-free.dev";

const int DHT_PIN = 15;
DHTesp dht;
LiquidCrystal_I2C lcd(0x27, 16, 2);

float soc = 82.0;
float soh = 96.0;
float voltage = 350.0;
float currentA = 42.0;
int modeStep = 0;

void setup() {
  Serial.begin(115200);

  dht.setup(DHT_PIN, DHTesp::DHT22);
  Wire.begin(21, 22);

  lcd.init();
  lcd.backlight();
  lcd.setCursor(0, 0);
  lcd.print("EV Battery Twin");
  lcd.setCursor(0, 1);
  lcd.print("Connecting WiFi");

  WiFi.begin(WIFI_NAME, WIFI_PASSWORD);

  while (WiFi.status() != WL_CONNECTED) {
    delay(300);
    Serial.print(".");
  }

  Serial.println("\nWiFi connected!");

  lcd.clear();
  lcd.print("WiFi Connected");
  delay(1000);
  lcd.clear();

  Serial.println("EV Battery Monitoring Prototype");
  Serial.println("Simulated battery values; virtual DHT22 temperature.");
}

void loop() {
  TempAndHumidity data = dht.getTempAndHumidity();
  float tempC = isnan(data.temperature) ? 32.0 : data.temperature;
  modeStep++;
  currentA = 35.0 + 18.0 * sin(modeStep * 0.18);
  voltage = 350.0 + (soc - 80.0) * 0.65
            + 2.0 * sin(modeStep * 0.10);

  soc -= 0.025;
  if (soc < 20.0) soc = 82.0;

  if (tempC > 40.0) soh -= 0.002;
  if (soh < 80.0) soh = 96.0;

  String status = "NORMAL";
  if (tempC >= 55.0) status = "CRITICAL";
  else if (tempC >= 45.0) status = "WARNING";

  lcd.clear();

  if (modeStep % 2 == 0) {
    lcd.setCursor(0, 0);
    lcd.print("SOC:");
    lcd.print((int)soc);
    lcd.print("% SOH:");
    lcd.print((int)soh);
    lcd.print("%");

    lcd.setCursor(0, 1);
    lcd.print("V:");
    lcd.print((int)voltage);
    lcd.print(" I:");
    lcd.print((int)currentA);
    lcd.print("A");
  } else {
    lcd.setCursor(0, 0);
    lcd.print("Temp:");
    lcd.print(tempC, 1);
    lcd.print((char)223);
    lcd.print("C");

    lcd.setCursor(0, 1);
    lcd.print("Status:");
    lcd.print(status);
  }

  Serial.print("Temp_C=");
  Serial.print(tempC, 1);
  Serial.print(", SoC_pct=");
  Serial.print(soc, 1);
  Serial.print(", SoH_pct=");
  Serial.print(soh, 1);
  Serial.print(", Voltage_V=");
  Serial.print(voltage, 1);
  Serial.print(", Current_A=");
  Serial.print(currentA, 1);
  Serial.print(", Status=");
  Serial.println(status);

  // Send simulated readings to TrustCell Python receiver
  if (WiFi.status() == WL_CONNECTED) {
    WiFiClientSecure client;
    client.setInsecure(); // Prototype tunnel only; not production security.

    HTTPClient http;

    if (http.begin(client, SERVER_URL)) {
      http.addHeader("Content-Type", "application/json");

      String payload = "{";
      payload += "\"temperature_C\":" + String(tempC, 1) + ",";
      payload += "\"SoC_percent\":" + String(soc, 1) + ",";
      payload += "\"SoH_percent\":" + String(soh, 1) + ",";
      payload += "\"voltage_V\":" + String(voltage, 1) + ",";
      payload += "\"current_A\":" + String(currentA, 1) + ",";
      payload += "\"status\":\"" + status + "\",";
      payload += "\"source\":\"Wokwi digital simulation\"";
      payload += "}";

      int responseCode = http.POST(payload);

      Serial.print("TrustCell server response: ");
      Serial.println(responseCode);

      http.end();
    }
  }

  delay(1000);
}
