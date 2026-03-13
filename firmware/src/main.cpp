#include <Arduino.h>
#include "chiara_scl3300.h"
#include "webserver.h"
#include "config.h"

static unsigned long last_print = 0;

void setup() {
    Serial.begin(115200);
    delay(1000);

    Serial.println("CHIARA Tilt Node – starting…");

    scl_init();
    config_init();
    webserver_init();
}

void loop() {
    scl_update_all();
    webserver_loop();

    unsigned long now = millis();
    if (now - last_print > 500) {
        last_print = now;

        for (size_t i = 0; i < SCL_NUM_SENSORS; ++i) {
            const auto &s = scl_get_sample(i);
            Serial.print(scl_get_sensor_id(i));
            Serial.print(" valid=");
            Serial.print(s.valid);
            Serial.print("  X=");
            Serial.print(s.angle_x_deg);
            Serial.print("  Y=");
            Serial.print(s.angle_y_deg);
            Serial.print("  Z=");
            Serial.print(s.angle_z_deg);
            Serial.print("  T=");
            Serial.print(s.temperature_C);
            Serial.println(" °C");
        }
    }
}
