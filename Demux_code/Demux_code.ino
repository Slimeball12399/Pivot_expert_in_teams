
#include <Wire.h>
#include <Adafruit_NAU7802.h>

// -----------------------------
// SETTINGS
// -----------------------------

#define SDA_PIN 21
#define SCL_PIN 22

#define MUX_ADDRESS 0x70

#define NUMBER_OF_SENSORS 4
#define SAMPLES 10

// Create NAU7802 object
Adafruit_NAU7802 nau;

// Store the four measurements
int32_t loadCellValues[4];

// -----------------------------
// SELECT MULTIPLEXER CHANNEL
// -----------------------------

void selectChannel(int channel) {
  Wire.beginTransmission(MUX_ADDRESS);

  Wire.write(1 << channel);

  Wire.endTransmission();
}

// -----------------------------
// INITIALISE LOAD CELLS
// -----------------------------

void initialiseSensors() {
  for (int i = 0; i < NUMBER_OF_SENSORS; i++) {
    selectChannel(i);

    if (!nau.begin()) {
      Serial.print("Sensor error on channel ");
      Serial.println(i + 1);

      while (1)
        ;
    }

    nau.setLDO(NAU7802_3V3);

    nau.setGain(NAU7802_GAIN_128);

    nau.setRate(NAU7802_RATE_80SPS);

    nau.calibrate(NAU7802_CALMOD_INTERNAL);

    Serial.print("Sensor ");
    Serial.print(i + 1);
    Serial.println(" ready");
  }
}

// -----------------------------
// READ AND AVERAGE ONE SENSOR
// -----------------------------

int32_t readLoadCell(int channel) {
  selectChannel(channel);

  l ong total = 0;

  for (int i = 0; i < SAMPLES; i++) {
    // Wait for a new measurement
    while (!nau.available()) {
      delay(1);
    }

    // Read measurement and add to total
    total = total + nau.read();
  }

  // Calculate average
  return total / SAMPLES;
}

// -----------------------------
// MAIN FUNCTION
// READ ALL FOUR LOAD CELLS
// -----------------------------

void readAllLoadCells() {
  for (int i = 0; i < NUMBER_OF_SENSORS; i++) {
    loadCellValues[i] = readLoadCell(i);
  }
}

// -----------------------------
// SETUP
// -----------------------------

void setup() {
  Serial.begin(115200);

  Wire.begin(SDA_PIN, SCL_PIN);

  Wire.setClock(400000);

  initialiseSensors();

  Serial.println("All load cells ready");
}

// -----------------------------
// MAIN LOOP
// -----------------------------

void loop() {
  // Call the main measurement function
  readAllLoadCells();

  // Display results
  for (int i = 0; i < NUMBER_OF_SENSORS; i++) {
    Serial.print("Load cell ");
    Serial.print(i + 1);

    Serial.print(": ");

    Serial.println(loadCellValues[i]);
  }

  Serial.println("-------------------");
}
