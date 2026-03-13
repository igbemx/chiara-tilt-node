#pragma once

#include <Arduino.h>

struct NetworkConfig {
    bool use_dhcp;
    IPAddress ip;
    IPAddress dns;
    IPAddress gateway;
    IPAddress subnet;
};

// Later this will handle calibration, stored settings, etc.
void config_init();
const NetworkConfig& config_get_network();
