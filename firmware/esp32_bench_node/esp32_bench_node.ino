// DivyaNetra sensor node: R307 fingerprint sensor (UART2) and DHT11 (GPIO4).
// One JSON line per event over USB serial at 115200.
// Commands: S status | N enroll into a free slot | D:<slot> delete | WIPE erase all
// Fingerprint templates stay inside the sensor; only slot numbers leave it.
#include <Arduino.h>
#include <Adafruit_Fingerprint.h>
#include <DHT.h>

#define FP_RX_PIN 16
#define FP_TX_PIN 17
#define DHT_PIN   4
#define DHT_TYPE  DHT11

HardwareSerial fpSerial(2);
Adafruit_Fingerprint finger(&fpSerial);
DHT dht(DHT_PIN, DHT_TYPE);

bool sensorOk = false;
bool fingerDown = false;
bool present = false;   // finger on the sensor right now
uint8_t misses = 0;     // readings in a row without an image
unsigned long lastDhtMs = 0;

void emit(const String& line) { Serial.println(line); }

void reportStatus() {
  sensorOk = finger.verifyPassword();
  if (sensorOk) finger.getTemplateCount();
  emit("{\"type\":\"status\",\"sensor\":\"r307\",\"ok\":" + String(sensorOk ? "true" : "false") +
       ",\"templates\":" + String(sensorOk ? finger.templateCount : 0) + "}");
}

void enrollStage(const char* stage) {
  emit("{\"type\":\"enroll\",\"stage\":\"" + String(stage) + "\"}");
}

void enrollFail(const char* reason) {
  fingerDown = present;  // do not scan a finger that is still there
  emit("{\"type\":\"enroll\",\"status\":\"failed\",\"reason\":\"" + String(reason) + "\"}");
}

void reportPresence() {
  emit("{\"type\":\"finger\",\"present\":" + String(present ? "true" : "false") + "}");
}

// Every image request goes through here. Only a good image counts as a finger.
// Three other replies in a row (no finger, or a failed image) count as lifted.
uint8_t scanImage() {
  uint8_t p = finger.getImage();
  if (p == FINGERPRINT_PACKETRECIEVEERR) return p;
  if (p == FINGERPRINT_OK) {
    misses = 0;
    if (!present) { present = true; reportPresence(); }
  } else if (present && ++misses >= 3) {
    present = false;
    reportPresence();
  }
  return p;
}

// Keep trying for 15 s until one scan is clear enough to use.
bool capture(uint8_t buffer) {
  unsigned long start = millis();
  while (millis() - start < 15000) {
    if (scanImage() == FINGERPRINT_OK && finger.image2Tz(buffer) == FINGERPRINT_OK) return true;
    delay(100);
  }
  return false;
}

// Wait up to 15 s for the finger to be lifted.
bool waitLift() {
  unsigned long start = millis();
  while (millis() - start < 15000) {
    scanImage();
    if (!present) return true;
    delay(100);
  }
  return false;
}

int freeSlot() {
  int capacity = 127;
  if (finger.getParameters() == FINGERPRINT_OK && finger.capacity > 0) capacity = finger.capacity;
  for (int slot = 1; slot < capacity; slot++) {
    uint8_t rc = finger.loadModel(slot);
    if (rc == FINGERPRINT_PACKETRECIEVEERR) return -1;
    if (rc != FINGERPRINT_OK) return slot;
  }
  return -1;
}

void enroll() {
  int slot = freeSlot();
  if (slot < 0) return enrollFail("no free slot");
  enrollStage("place_finger");
  if (!capture(1)) return enrollFail("no clear finger");
  if (finger.fingerFastSearch() == FINGERPRINT_OK) {
    emit("{\"type\":\"enroll\",\"status\":\"exists\",\"id\":" + String(finger.fingerID) + "}");
    fingerDown = true;
    return;
  }
  enrollStage("remove_finger");
  if (!waitLift()) return enrollFail("the sensor still sees a finger, wipe the glass and try again");
  enrollStage("place_again");
  delay(300);
  if (!capture(2)) return enrollFail("no clear finger");
  if (finger.createModel() != FINGERPRINT_OK) return enrollFail("the two scans did not match");
  if (finger.storeModel(slot) != FINGERPRINT_OK) return enrollFail("could not store");
  emit("{\"type\":\"enroll\",\"status\":\"ok\",\"id\":" + String(slot) + "}");
  fingerDown = true;
}

void checkFingerprint() {
  uint8_t p = scanImage();
  if (!present) fingerDown = false;
  if (p != FINGERPRINT_OK || fingerDown) return;  // one result per touch
  if (finger.image2Tz() != FINGERPRINT_OK) return;
  fingerDown = true;
  if (finger.fingerFastSearch() == FINGERPRINT_OK) {
    emit("{\"type\":\"auth\",\"status\":\"matched\",\"id\":" + String(finger.fingerID) +
         ",\"confidence\":" + String(finger.confidence) + "}");
  } else {
    emit("{\"type\":\"auth\",\"status\":\"no_match\"}");
  }
}

void handleCommand() {
  if (!Serial.available()) return;
  String cmd = Serial.readStringUntil('\n');
  cmd.trim();
  if (cmd == "S") {
    reportStatus();
    reportPresence();
  } else if (!sensorOk) {
    return;
  } else if (cmd == "N") {
    enroll();
  } else if (cmd.startsWith("D:")) {
    int slot = cmd.substring(2).toInt();
    if (slot > 0) {
      uint8_t rc = finger.deleteModel(slot);
      emit("{\"type\":\"delete\",\"id\":" + String(slot) + ",\"rc\":" + String(rc) + "}");
    }
  } else if (cmd == "WIPE") {
    finger.emptyDatabase();
    reportStatus();
  }
}

void setup() {
  Serial.begin(115200);
  dht.begin();
  fpSerial.begin(57600, SERIAL_8N1, FP_RX_PIN, FP_TX_PIN);
  finger.begin(57600);
  reportStatus();
}

void loop() {
  handleCommand();
  if (sensorOk) checkFingerprint();

  if (millis() - lastDhtMs >= 2500) {
    lastDhtMs = millis();
    float h = dht.readHumidity();
    float t = dht.readTemperature();
    if (isnan(h) || isnan(t)) {
      emit("{\"type\":\"telemetry\",\"error\":\"dht11 not responding\"}");
    } else {
      emit("{\"type\":\"telemetry\",\"temp_c\":" + String(t, 1) +
           ",\"humidity_pct\":" + String(h, 1) + "}");
    }
  }
  delay(20);
}
