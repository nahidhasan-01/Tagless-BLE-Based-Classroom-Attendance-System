#include <WiFi.h>
#include <HTTPClient.h>
#include <BLEDevice.h>
#include <BLEScan.h>
#include <BLEAdvertisedDevice.h>
#include <map>
#include "secrets.h"

const int BEACON_ID = 1;
const char* ADVERTISER_NAME = "CLASSROOM-STUDENT";
const char* MOBILE_TOKEN_PREFIX = "8f34c1a2-";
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

bool submitDetection(const String& identity, const String& mac, bool isMobile, int rssi) {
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
  if (strlen(DEVICE_KEY) > 0) {
    http.addHeader("X-Device-Key", DEVICE_KEY);
  }

  String body = "{\"beacon_id\":" + String(BEACON_ID) +
                ",\"rssi\":" + String(rssi);
  if (isMobile) {
    body += ",\"student_token\":\"" + identity + "\",\"observed_mac\":\"" + mac + "\"}";
  } else {
    body += ",\"tag_id\":\"" + mac + "\"}";
  }

  int status = http.POST(body);
  Serial.printf("Detection POST -> HTTP %d\n", status);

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

    String token;
    if (device.haveServiceUUID()) {
      token = String(device.getServiceUUID().toString().c_str());
      token.toLowerCase();
    }
    const bool isMobile = token.length() == 36 && token.startsWith(MOBILE_TOKEN_PREFIX);
    if (!isMobile && (!device.haveName() || String(device.getName().c_str()) != ADVERTISER_NAME)) {
      continue;
    }

    int rssi = device.getRSSI();
    if (rssi < -127 || rssi > 0) {
      continue;
    }

    String mac = String(device.getAddress().toString().c_str());
    mac.toLowerCase();

    const String& identity = isMobile ? token : mac;
    TagState& tag = tags[identity];
    if (tag.seen) {
      continue;
    }
    tag.seen = true;
    tag.strongCycles =
      (rssi >= RSSI_THRESHOLD) ? tag.strongCycles + 1 : 0;

    Serial.printf("%s rssi=%d strong=%d/%d\n",
                  isMobile ? "UniCheck device" : mac.c_str(), rssi,
                  tag.strongCycles, CONFIRM_CYCLES);

    bool cooledDown =
      !tag.everSent ||
      (millis() - tag.lastSentMs > COOLDOWN_MS);

    if (tag.strongCycles >= CONFIRM_CYCLES && cooledDown) {
      if (submitDetection(identity, mac, isMobile, rssi)) {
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
