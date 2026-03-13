#include "chiara_scl3300.h"

#include <SPI.h>

// Portenta / STM32 core may define a CRC macro that conflicts with the library.
// Workaround: undefine CRC before including SCL3300.h.
#ifdef CRC
#undef CRC
#endif

#include <SCL3300.h>   // External library from davidarmstrong/SCL3300

// ================================
// Hardware configuration
// ================================

// Adjust these to the actual CS pins you will use on Portenta H7 + Hat.
// For now, placeholders; you can change D10/D11 to whatever GPIOs you wired CS to.
static const uint8_t SCL_CS_PINS[SCL_NUM_SENSORS] = {
    D7,   // sensor 0 → sensor_A chip select
    D5    // sensor 1 → sensor_B (pick any free GPIO you actually wire to)
};


// Logical names for JSON & Tango
static const char* SCL_IDS[SCL_NUM_SENSORS] = {
    "sensor_A",
    "sensor_B"
};

// One library instance *per sensor* (allocated after init)
static SCL3300* g_devs[SCL_NUM_SENSORS];

// Cached measurement values
static Scl3300Sample g_samples[SCL_NUM_SENSORS];
static uint32_t g_last_poll_ms[SCL_NUM_SENSORS];
static uint32_t g_last_reset_ms[SCL_NUM_SENSORS];
static uint8_t g_consecutive_failures[SCL_NUM_SENSORS];

constexpr uint32_t kSensorPollIntervalMs = 100;
constexpr uint32_t kResetCooldownMs = 250;
constexpr uint8_t kFailureResetThreshold = 3;

// ================================
// Internal helpers
// ================================

// Initialise one physical SCL3300 sensor
static void scl_init_sensor(size_t index)
{
    if (index >= SCL_NUM_SENSORS) return;
    uint8_t cs = SCL_CS_PINS[index];

    // Configure CS pin
    pinMode(cs, OUTPUT);
    digitalWrite(cs, HIGH); // CS inactive (active low)

    // Allocate and initialize the sensor driver
    g_devs[index] = new SCL3300();
    auto &dev = *g_devs[index];

    // Initialize sample struct
    g_samples[index] = {
        .angle_x_deg    = 0.0f,
        .angle_y_deg    = 0.0f,
        .angle_z_deg    = 0.0f,
        .accel_x_g      = 0.0f,
        .accel_y_g      = 0.0f,
        .accel_z_g      = 0.0f,
        .temperature_C  = 0.0f,
        .last_update_ms = 0u,
        .valid          = false
    };

    g_last_poll_ms[index] = 0u;
    g_last_reset_ms[index] = 0u;
    g_consecutive_failures[index] = 0u;

    // The current Portenta core exposes a single Arduino SPI instance for this board.
    if (!dev.begin(SPI, cs)) {
        Serial.print("SCL3300 init failed for ");
        Serial.println(SCL_IDS[index]);
    }
}

// Update one sensor by reading the chip
static void scl_update_sensor(size_t index)
{
    if (index >= SCL_NUM_SENSORS) return;
    if (!g_devs[index]) return;

    auto &dev = *g_devs[index];
    auto &s   = g_samples[index];
    uint32_t now = millis();

    // Match the library examples: polling too aggressively leads to unstable reads.
    if ((now - g_last_poll_ms[index]) < kSensorPollIntervalMs) {
        return;
    }
    g_last_poll_ms[index] = now;

    // Library pattern: available() returns false if chip is not ready or in error
    if (dev.available()) {

        // Tilt angles in degrees (library calculates them)
        s.angle_x_deg   = dev.getCalculatedAngleX();
        s.angle_y_deg   = dev.getCalculatedAngleY();
        s.angle_z_deg   = dev.getCalculatedAngleZ();

        // Accelerometer values in g
        s.accel_x_g     = dev.getCalculatedAccelerometerX();
        s.accel_y_g     = dev.getCalculatedAccelerometerY();
        s.accel_z_g     = dev.getCalculatedAccelerometerZ();

        // Temperature in °C (library returns double)
        s.temperature_C = static_cast<float>(dev.getCalculatedTemperatureCelsius());

        s.last_update_ms = now;
        s.valid          = true;
        g_consecutive_failures[index] = 0u;
    }
    else {
        ++g_consecutive_failures[index];

        if (g_consecutive_failures[index] >= kFailureResetThreshold &&
            (now - g_last_reset_ms[index]) >= kResetCooldownMs) {
            Serial.print("SCL3300 read failed for ");
            Serial.print(SCL_IDS[index]);
            Serial.print(", resetting after ");
            Serial.print(g_consecutive_failures[index]);
            Serial.println(" consecutive failures.");

            dev.reset();
            g_last_reset_ms[index] = now;
            g_consecutive_failures[index] = 0u;
            s.valid = false;
        }
    }
}

// ================================
// Public API (called from main.cpp)
// ================================

void scl_init()
{
    // Initialize SPI bus – the core maps SPI to the correct hardware pins.
    SPI.begin();

    // Create and configure each sensor
    for (size_t i = 0; i < SCL_NUM_SENSORS; ++i) {
        g_devs[i] = nullptr;
        scl_init_sensor(i);
    }

    Serial.println("SCL3300 (library-based) initialization complete.");
}

void scl_update_all()
{
    for (size_t i = 0; i < SCL_NUM_SENSORS; ++i) {
        scl_update_sensor(i);
    }
}

const Scl3300Sample& scl_get_sample(size_t index)
{
    if (index >= SCL_NUM_SENSORS)
        return g_samples[0];   // fallback to avoid undefined behaviour

    return g_samples[index];
}

const char* scl_get_sensor_id(size_t index)
{
    if (index >= SCL_NUM_SENSORS)
        return "invalid";

    return SCL_IDS[index];
}
