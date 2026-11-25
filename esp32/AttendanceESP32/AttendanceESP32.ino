#include <WiFi.h>
#include <HTTPClient.h>
#include <BLEDevice.h>
#include <BLEScan.h>
#include <BLEAdvertisedDevice.h>
#include <map>
#include "secrets.h"

const int BEACON_ID = 1;
const char* ADVERTISER_NAME = "CLASSROOM-STUDENT";
const int RSSI_THRESHOLD = -63;
const int CONFIRM_CYCLES = 2;
const unsigned long COOLDOWN_MS = 60000;

struct TagState {
  int strongCycles = 0;
  bool seen = false;
  bool everSent = false;
  unsigned long lastSentMs = 0;
};

std::map<String, TagState> tags;
BLEScan* bleScan;

void connectWifi() {
  WiFi.mode(WIFI_STA);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);

  Serial.print("Connecting to WiFi");
  unsigned long start = millis();

  while (WiFi.status() != WL_CONNECTED && millis() - start < 20000) {
    delay(500);
    Serial.print(".");
  }

  if (WiFi.status() == WL_CONNECTED) {
    Serial.printf("\nESP32 IP: %s\n", WiFi.localIP().toString().c_str());
  } else {
    Serial.println("\nWiFi failed, will retry");
  }
}

bool submitDetection(const String& tagId, int rssi) {
  if (WiFi.status() != WL_CONNECTED) {
    connectWifi();
    if (WiFi.status() != WL_CONNECTED) {
      return false;
    }
  }

  HTTPClient http;
  http.setTimeout(4000);
  http.begin(SERVER_URL);
  http.addHeader("Content-Type", "application/json");

  String body = "{\"beacon_id\":" + String(BEACON_ID) +
                ",\"rssi\":" + String(rssi) +
                ",\"tag_id\":\"" + tagId + "\"}";

  int status = http.POST(body);
  Serial.printf("POST %s -> HTTP %d\n", tagId.c_str(), status);

  if (status > 0) {
    Serial.println(http.getString());
  } else {
    Serial.printf("HTTP error: %s\n", http.errorToString(status).c_str());
  }

  http.end();
  return status >= 200 && status < 300;
}

void setup() {
  Serial.begin(115200);
  connectWifi();

  BLEDevice::init("");
  bleScan = BLEDevice::getScan();
  bleScan->setActiveScan(true);
  bleScan->setInterval(100);
  bleScan->setWindow(99);
  Serial.printf("Backend URL: %s\n", SERVER_URL);
}

void loop() {
  BLEScanResults* results = bleScan->start(3, false);
  if (!results) {
    delay(1000);
    return;
  }

  for (auto& kv : tags) {
    kv.second.seen = false;
  }

  for (int i = 0; i < results->getCount(); i++) {
    BLEAdvertisedDevice device = results->getDevice(i);

    if (!device.haveName()) {
      continue;
    }

    if (String(device.getName().c_str()) != ADVERTISER_NAME) {
      continue;
    }

    int rssi = device.getRSSI();
    if (rssi < -127 || rssi > 0) {
      continue;
    }

    String mac = String(device.getAddress().toString().c_str());
    mac.toLowerCase();

    TagState& tag = tags[mac];
    tag.seen = true;
    tag.strongCycles =
      (rssi >= RSSI_THRESHOLD) ? tag.strongCycles + 1 : 0;

    Serial.printf("%s rssi=%d strong=%d/%d\n",
                  mac.c_str(), rssi,
                  tag.strongCycles, CONFIRM_CYCLES);

    bool cooledDown =
      !tag.everSent ||
      (millis() - tag.lastSentMs > COOLDOWN_MS);

    if (tag.strongCycles >= CONFIRM_CYCLES && cooledDown) {
      if (submitDetection(mac, rssi)) {
        tag.everSent = true;
        tag.lastSentMs = millis();
      }
    }
  }

  for (auto& kv : tags) {
    if (!kv.second.seen) {
      kv.second.strongCycles = 0;
    }
  }

  bleScan->clearResults();
  delay(1000);
}
