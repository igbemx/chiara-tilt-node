#include "webserver.h"

#include <Arduino.h>
#include <PortentaEthernet.h>

#include "chiara_scl3300.h"
#include "config.h"

namespace {

constexpr uint16_t HTTP_PORT = 80;
constexpr unsigned long kConnectTimeoutMs = 5000;
constexpr unsigned long kResponseTimeoutMs = 4000;
constexpr unsigned long kReconnectIntervalMs = 5000;

EthernetServer server(HTTP_PORT);
bool server_started = false;
unsigned long last_connect_attempt_ms = 0;
EthernetLinkStatus last_link_status = Unknown;

String ethernet_mac_address() {
    return Ethernet.macAddress();
}

int begin_static_ethernet(const NetworkConfig &network) {
    return Ethernet.begin(
        nullptr,
        network.ip,
        network.dns,
        network.gateway,
        network.subnet,
        kConnectTimeoutMs,
        kResponseTimeoutMs
    );
}

String readLine(EthernetClient &client) {
    String line;
    while (client.connected()) {
        int c = client.read();
        if (c < 0) {
            // no data yet
            delay(1);
            continue;
        }
        if (c == '\r') {
            // ignore
            continue;
        }
        if (c == '\n') {
            break;
        }
        line += (char)c;
        // avoid runaway
        if (line.length() > 200) break;
    }
    return line;
}

void handle_root(EthernetClient &client) {
    client.println("HTTP/1.1 200 OK");
    client.println("Content-Type: text/html; charset=utf-8");
    client.println("Cache-Control: no-store");
    client.println("Connection: close");
    client.println();
    client.println("<!DOCTYPE html>");
    client.println("<html><head><meta charset='utf-8'>");
    client.println("<title>CHIARA Tilt Node</title>");
    client.println("<style>");
    client.println("body{font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;"
                   "background:#101317;color:#f5f5f5;margin:0;padding:1.5rem;}");
    client.println("h1{font-size:1.6rem;margin-bottom:1rem;}");
    client.println(".sensor-grid{display:flex;flex-wrap:wrap;gap:1rem;}");
    client.println(".card{background:#181c22;border-radius:0.75rem;padding:1rem;"
                   "box-shadow:0 4px 12px rgba(0,0,0,0.4);min-width:220px;}");
    client.println(".card h2{margin:0 0 0.5rem;font-size:1.1rem;}");
    client.println(".val{font-size:0.95rem;line-height:1.4;}");
    client.println(".footer{margin-top:1.5rem;font-size:0.8rem;color:#aaa;}");
    client.println("</style></head><body>");
    client.println("<h1>CHIARA Tilt Node</h1>");
    client.println("<div class='sensor-grid'>");

    for (size_t i = 0; i < SCL_NUM_SENSORS; ++i) {
        const auto &s = scl_get_sample(i);

        client.println("<div class='card'>");
        client.print("<h2>");
        client.print(scl_get_sensor_id(i));
        client.println("</h2>");

        client.print("<div class='val'>Valid: ");
        client.print(s.valid ? "yes" : "no");
        client.println("</div>");

        client.print("<div class='val'>Angle X: ");
        client.print(s.angle_x_deg, 3);
        client.println("°</div>");

        client.print("<div class='val'>Angle Y: ");
        client.print(s.angle_y_deg, 3);
        client.println("°</div>");

        client.print("<div class='val'>Angle Z: ");
        client.print(s.angle_z_deg, 3);
        client.println("°</div>");

        client.print("<div class='val'>Accel X: ");
        client.print(s.accel_x_g, 3);
        client.println(" g</div>");

        client.print("<div class='val'>Accel Y: ");
        client.print(s.accel_y_g, 3);
        client.println(" g</div>");

        client.print("<div class='val'>Accel Z: ");
        client.print(s.accel_z_g, 3);
        client.println(" g</div>");

        client.print("<div class='val'>Temp: ");
        client.print(s.temperature_C, 2);
        client.println(" &deg;C</div>");

        client.print("<div class='val'>Last update: ");
        client.print(s.last_update_ms);
        client.println(" ms</div>");

        client.println("</div>"); // .card
    }

    client.println("</div>"); // .sensor-grid

    client.println("<div class='footer'>");
    client.print("IP: <code>");
    client.print(Ethernet.localIP());
    client.println("</code><br>");
    client.print("MAC: <code>");
    client.print(ethernet_mac_address());
    client.println("</code><br>");
    client.println("Endpoint for scripts / Tango: <code>/tilt.json</code>");
    client.println("</div>");

    client.println("</body></html>");
}

void handle_json(EthernetClient &client) {
    client.println("HTTP/1.1 200 OK");
    client.println("Content-Type: application/json; charset=utf-8");
    client.println("Access-Control-Allow-Origin: *");
    client.println("Cache-Control: no-store");
    client.println("Connection: close");
    client.println();

    // Build JSON manually to avoid dynamic allocations / ArduinoJson dependency
    client.print("{\"timestamp_ms\":");
    client.print(millis());
    client.print(",\"ip_address\":\"");
    client.print(Ethernet.localIP());
    client.print("\",\"mac_address\":\"");
    client.print(ethernet_mac_address());
    client.print("\",\"sensors\":[");
    for (size_t i = 0; i < SCL_NUM_SENSORS; ++i) {
        if (i > 0) client.print(",");
        const auto &s = scl_get_sample(i);
        client.print("{");
        client.print("\"id\":\""); client.print(scl_get_sensor_id(i)); client.print("\",");
        client.print("\"valid\":"); client.print(s.valid ? "true" : "false"); client.print(",");
        client.print("\"angle_x_deg\":"); client.print(s.angle_x_deg, 6); client.print(",");
        client.print("\"angle_y_deg\":"); client.print(s.angle_y_deg, 6); client.print(",");
        client.print("\"angle_z_deg\":"); client.print(s.angle_z_deg, 6); client.print(",");
        client.print("\"accel_x_g\":");   client.print(s.accel_x_g, 6);   client.print(",");
        client.print("\"accel_y_g\":");   client.print(s.accel_y_g, 6);   client.print(",");
        client.print("\"accel_z_g\":");   client.print(s.accel_z_g, 6);   client.print(",");
        client.print("\"temperature_C\":"); client.print(s.temperature_C, 4);
        client.print("}");
    }
    client.print("]}");
}

void handle_not_found(EthernetClient &client) {
    client.println("HTTP/1.1 404 Not Found");
    client.println("Content-Type: text/plain; charset=utf-8");
    client.println("Connection: close");
    client.println();
    client.println("Not found");
}

bool connect_ethernet() {
    const NetworkConfig &network = config_get_network();

    Serial.println("Ethernet: connecting...");
    server.end();
    server_started = false;
    Ethernet.end();

    int result = 0;
    if (network.use_dhcp) {
        result = Ethernet.begin(nullptr, kConnectTimeoutMs, kResponseTimeoutMs);
        if (result == 0 && network.fallback_to_static) {
            Serial.print("Ethernet: DHCP unavailable, falling back to static IP ");
            Serial.println(network.ip);
            Ethernet.end();
            result = begin_static_ethernet(network);
        }
    } else {
        result = begin_static_ethernet(network);
    }

    if (result == 0) {
        Serial.println("Ethernet: failed to bring up the interface.");
        if (Ethernet.hardwareStatus() == EthernetNoHardware) {
            Serial.println("Ethernet: controller not detected on the Portenta carrier.");
        } else if (network.use_dhcp && network.fallback_to_static) {
            Serial.println("Ethernet: DHCP failed and static fallback also failed.");
        } else if (network.use_dhcp) {
            Serial.println("Ethernet: DHCP did not assign an address.");
        } else {
            Serial.println("Ethernet: static IP configuration failed.");
        }
        return false;
    }

    Serial.print("Ethernet ready, IP address: ");
    Serial.println(Ethernet.localIP());
    Serial.print("Ethernet MAC address: ");
    Serial.println(ethernet_mac_address());

    server.begin();
    server_started = true;
    Serial.print("HTTP server started on port ");
    Serial.println(HTTP_PORT);

    return true;
}

void log_link_changes() {
    EthernetLinkStatus status = Ethernet.linkStatus();
    if (status == last_link_status) {
        return;
    }

    last_link_status = status;
    if (status == LinkON) {
        Serial.println("Ethernet link: up");
    } else if (status == LinkOFF) {
        Serial.println("Ethernet link: down");
    } else {
        Serial.println("Ethernet link: unknown");
    }
}

bool ensure_network_ready() {
    log_link_changes();

    if (Ethernet.linkStatus() == LinkON && server_started) {
        return true;
    }

    unsigned long now = millis();
    if ((now - last_connect_attempt_ms) < kReconnectIntervalMs) {
        return false;
    }

    last_connect_attempt_ms = now;
    return connect_ethernet();
}

}  // namespace

void webserver_init()
{
    last_connect_attempt_ms = millis() - kReconnectIntervalMs;
    ensure_network_ready();
}

void webserver_loop()
{
    if (!ensure_network_ready()) {
        return;
    }

    EthernetClient client = server.accept();
    if (!client) {
        return;
    }

    // Wait for client data (simple timeout)
    unsigned long start = millis();
    while (!client.available() && (millis() - start) < 2000) {
        delay(1);
    }
    if (!client.available()) {
        client.stop();
        return;
    }

    // Read first line: "GET /path HTTP/1.1"
    String requestLine = readLine(client);
    // Skip remaining headers
    while (true) {
        String header = readLine(client);
        if (header.length() == 0) break; // blank line = end of headers
    }

    String path = "/";
    if (requestLine.startsWith("GET ")) {
        int startPath = requestLine.indexOf(' ') + 1;
        int endPath   = requestLine.indexOf(' ', startPath);
        if (startPath > 0 && endPath > startPath) {
            path = requestLine.substring(startPath, endPath);
        }
    }

    if (path == "/" || path == "/index.html") {
        handle_root(client);
    } else if (path == "/tilt.json") {
        handle_json(client);
    } else {
        handle_not_found(client);
    }

    delay(1);
    client.stop();
}
