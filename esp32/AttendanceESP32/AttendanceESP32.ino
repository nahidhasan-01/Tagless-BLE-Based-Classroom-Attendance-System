#include <WiFi.h>
#include <HTTPClient.h>
#include <BLEDevice.h>
#include <BLEScan.h>
#include <BLEAdvertisedDevice.h>
#include <map>
#include "secrets.h"

#ifndef DEVICE_KEY
#define DEVICE_KEY ""
#endif

const int BEACON_ID = 1;
const char* ADVERTISER_NAME = "CLASSROOM-STUDENT";
const char* MOBILE_TOKEN_PREFIX = "8f34c1a2-";
const int ENTRY_RSSI_THRESHOLD = -63;
const int EXIT_RSSI_THRESHOLD = -68;
const int ENTRY_CYCLES = 2;
const int EXIT_CYCLES = 3;
const unsigned long PRESENCE_REFRESH_MS = 60000;

struct TagState {
  int strongCycles = 0;
  int weakCycles = 0;
  bool seen = false;
  bool inside = false;
  bool isMobile = false;
  int lastRssi = -127;
  String mac;
  unsigned long lastEntryMs = 0;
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

bool submitDetection(const String& identity, const TagState& tag, const char* movement) {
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
                ",\"rssi\":" + String(tag.lastRssi) + ",\"movement\":\"" + movement + "\"";
  if (tag.isMobile) {
    body += ",\"student_token\":\"" + identity + "\",\"observed_mac\":\"" + tag.mac + "\"}";
  } else {
    body += ",\"tag_id\":\"" + tag.mac + "\"}";
  }

  int status = http.POST(body);
  String response;
  Serial.printf("%s POST -> HTTP %d\n", movement, status);

  if (status > 0) {
    response = http.getString();
    Serial.println(response);
  } else {
    Serial.printf("HTTP error: %s\n", http.errorToString(status).c_str());
  }

  http.end();
  return status >= 200 && status < 300 &&
         response.indexOf("\"validation_result\":\"ACCEPTED\"") >= 0;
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
    tag.isMobile = isMobile;
    tag.mac = mac;
    tag.lastRssi = rssi;
  }

  for (auto& kv : tags) {
    TagState& tag = kv.second;
    const bool strong = tag.seen && tag.lastRssi >= ENTRY_RSSI_THRESHOLD;
    const bool weak = !tag.seen || tag.lastRssi <= EXIT_RSSI_THRESHOLD;
    tag.strongCycles = strong ? min(tag.strongCycles + 1, ENTRY_CYCLES) : 0;
    tag.weakCycles = tag.inside && weak ? min(tag.weakCycles + 1, EXIT_CYCLES) : 0;

    if (tag.seen || tag.inside) {
      Serial.printf("%s rssi=%d seen=%d strong=%d/%d weak=%d/%d\n",
                    tag.isMobile ? "UniCheck device" : tag.mac.c_str(),
                    tag.lastRssi, tag.seen, tag.strongCycles, ENTRY_CYCLES,
                    tag.weakCycles, EXIT_CYCLES);
    }
    if (tag.inside && tag.weakCycles == EXIT_CYCLES) {
      if (submitDetection(kv.first, tag, "EXIT")) {
        tag.inside = false;
        tag.weakCycles = 0;
      }
    } else if (tag.strongCycles == ENTRY_CYCLES &&
               (!tag.inside || millis() - tag.lastEntryMs >= PRESENCE_REFRESH_MS)) {
      if (submitDetection(kv.first, tag, "ENTRY")) {
        tag.inside = true;
        tag.lastEntryMs = millis();
      }
    }
  }

  bleScan->clearResults();
  delay(1000);
}
