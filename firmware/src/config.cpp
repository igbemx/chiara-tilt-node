#include "config.h"

namespace {

const NetworkConfig kNetworkConfig = {
    true,                          // try DHCP first
    true,                          // fall back to static IP if DHCP is unavailable
    IPAddress(192, 168, 10, 2),    // used if DHCP is disabled or fallback kicks in
    IPAddress(192, 168, 10, 1),
    IPAddress(192, 168, 10, 1),
    IPAddress(255, 255, 255, 0)
};

}  // namespace

void config_init()
{
    Serial.print("Network config: ");
    if (kNetworkConfig.use_dhcp) {
        Serial.print("DHCP");
        if (kNetworkConfig.fallback_to_static) {
            Serial.print(" with static fallback ");
            Serial.println(kNetworkConfig.ip);
        } else {
            Serial.println();
        }
    } else {
        Serial.print("static IP ");
        Serial.println(kNetworkConfig.ip);
    }
}

const NetworkConfig& config_get_network()
{
    return kNetworkConfig;
}
