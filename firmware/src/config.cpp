#include "config.h"

namespace {

const NetworkConfig kNetworkConfig = {
    true,                         // use DHCP by default
    IPAddress(192, 168, 1, 177),  // used only if DHCP is disabled
    IPAddress(192, 168, 1, 1),
    IPAddress(192, 168, 1, 1),
    IPAddress(255, 255, 255, 0)
};

}  // namespace

void config_init()
{
    Serial.print("Network config: ");
    if (kNetworkConfig.use_dhcp) {
        Serial.println("DHCP");
    } else {
        Serial.print("static IP ");
        Serial.println(kNetworkConfig.ip);
    }
}

const NetworkConfig& config_get_network()
{
    return kNetworkConfig;
}
