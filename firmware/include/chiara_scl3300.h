#pragma once

#include <Arduino.h>

// Number of SCL3300 sensors on this node
constexpr size_t SCL_NUM_SENSORS = 2;

// Simple struct for one sensor's latest sample
struct Scl3300Sample {
    float    angle_x_deg;     // tilt angle in degrees (X axis)
    float    angle_y_deg;     // tilt angle in degrees (Y axis)
    float    angle_z_deg;     // tilt angle in degrees (Z axis)
    float    accel_x_g;       // acceleration in g (X axis)
    float    accel_y_g;       // acceleration in g (Y axis)
    float    accel_z_g;       // acceleration in g (Z axis)
    float    temperature_C;   // temperature in Celsius
    uint32_t last_update_ms;  // millis() timestamp of last update
    bool     valid;           // true if last read succeeded
};

// Initialise SPI + both SCL3300 devices
void scl_init();

// Poll/update all sensors; call regularly from loop()
void scl_update_all();

// Access latest sample for a given sensor index [0 .. SCL_NUM_SENSORS-1]
const Scl3300Sample& scl_get_sample(size_t index);

// Human-readable ID string for each sensor ("sensor_A", "sensor_B")
const char* scl_get_sensor_id(size_t index);
