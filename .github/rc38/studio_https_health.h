#pragma once
#include <cstring>
#include <WiFi.h>
#pragma push_macro("HTTP_ANY")
#undef HTTP_ANY
#include <esp_https_server.h>
#pragma pop_macro("HTTP_ANY")
#include <esp_idf_version.h>
#include <lwip/sockets.h>

extern const uint8_t studioRc38Config[1024];
namespace studio_health {
constexpr uint16_t kPort = 8443;
constexpr uint32_t kCheckEveryMs = 15000;
inline const uint8_t* cfg() {
  const uint8_t *p = studioRc38Config;
  __asm__ __volatile__("" : "+r"(p)); // Read the provisioned bytes even with LTO.
  return p;
}
inline const char* origin() { return reinterpret_cast<const char*>(cfg()+16); }
inline const char* body() { return reinterpret_cast<const char*>(cfg()+112); }
inline size_t certLen(){return cfg()[12]+256u*cfg()[13];}
inline size_t keyLen(){return cfg()[14]+256u*cfg()[15];}
inline IPAddress configuredIp(){return IPAddress(cfg()[8],cfg()[9],cfg()[10],cfg()[11]);}
inline bool ready() {
  return memcmp(cfg(),"TRAMLI38",8)==0 && cfg()[8]!=0 &&
    certLen()>=256 && certLen()<=512 && keyLen()>=64 && keyLen()<=160 &&
    cfg()[240]==0x30 && cfg()[752]==0x30 &&
    strncmp(origin(),"https://",8)==0 && memchr(origin(),0,96) &&
    body()[0]=='{' && memchr(body(),0,128);
}

inline bool onConfiguredAddress() {
  return ready() && WiFi.status() == WL_CONNECTED && WiFi.localIP() == configuredIp();
}

inline bool acceptedOnConfiguredAddress(int socket) {
  sockaddr_storage local = {};
  socklen_t localSize = sizeof(local);
  if (getsockname(socket, reinterpret_cast<sockaddr*>(&local), &localSize) != 0) return false;
  const uint32_t expected = configuredIp();
  if (local.ss_family == AF_INET) {
    return reinterpret_cast<const sockaddr_in&>(local).sin_addr.s_addr == expected;
  }
#if LWIP_IPV6
  if (local.ss_family == AF_INET6) {
    const in6_addr& address = reinterpret_cast<const sockaddr_in6&>(local).sin6_addr;
    constexpr uint8_t mappedPrefix[] = {0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0xff, 0xff};
    return memcmp(address.s6_addr, mappedPrefix, sizeof(mappedPrefix)) == 0 &&
        memcmp(address.s6_addr + sizeof(mappedPrefix), &expected, sizeof(expected)) == 0;
  }
#endif
  return false;
}

inline esp_err_t reply(httpd_req_t* request) {
  const int socket = httpd_req_to_sockfd(request);
  char reqOrigin[96] = {};
  if (!onConfiguredAddress() || !acceptedOnConfiguredAddress(socket) ||
      httpd_req_get_hdr_value_str(request, "Origin", reqOrigin, sizeof(reqOrigin)) != ESP_OK ||
      strcmp(reqOrigin, origin()) != 0) {
    return httpd_resp_send_err(request, HTTPD_403_FORBIDDEN, nullptr);
  }
  httpd_resp_set_hdr(request, "Access-Control-Allow-Origin", origin());
  httpd_resp_set_hdr(request, "Vary", "Origin");
  httpd_resp_set_hdr(request, "Cache-Control", "no-store");
  httpd_resp_set_hdr(request, "Connection", "close");
  httpd_resp_set_type(request, "application/json");
  const esp_err_t result = httpd_resp_send(request, body(), strlen(body()));
  if (result == ESP_OK) httpd_sess_trigger_close(request->handle, socket);
  return result;
}

inline httpd_handle_t start() {
  httpd_handle_t server = nullptr;
  httpd_ssl_config_t config = HTTPD_SSL_CONFIG_DEFAULT();
  config.port_secure = kPort;
  config.httpd.ctrl_port = 32777;
  config.httpd.task_priority = tskIDLE_PRIORITY + 1;
  config.httpd.max_open_sockets = 1;
  config.httpd.max_uri_handlers = 1;
  config.httpd.backlog_conn = 1;
  config.httpd.lru_purge_enable = true;
  config.httpd.recv_wait_timeout = 2;
  config.httpd.send_wait_timeout = 2;
#if ESP_IDF_VERSION_MAJOR >= 5
  config.servercert = cfg()+240;
  config.servercert_len = certLen();
#else
  config.cacert_pem = cfg()+240;
  config.cacert_len = certLen();
#endif
#if ESP_IDF_VERSION >= ESP_IDF_VERSION_VAL(5, 5, 0)
  config.tls_handshake_timeout_ms = 2000;
#endif
  config.prvtkey_pem = cfg()+752;
  config.prvtkey_len = keyLen();
  if (httpd_ssl_start(&server, &config) != ESP_OK) return nullptr;
  httpd_uri_t health = {};
  health.uri = "/health";
  health.method = HTTP_GET;
  health.handler = reply;
  if (httpd_register_uri_handler(server, &health) != ESP_OK) {
    httpd_ssl_stop(server);
    return nullptr;
  }
  return server;
}

inline void maintain(void*) {
  httpd_handle_t server = nullptr;
  for (;;) {
    const bool connected = onConfiguredAddress();
    if (server == nullptr && connected) {
#if defined(ARDUINO_ARCH_ESP32)
      if (ESP.getFreeHeap() >= 52000 && ESP.getMaxAllocHeap() >= 16384)
#endif
        server = start();
    }
    if (server != nullptr && !connected) {
      httpd_ssl_stop(server);
      server = nullptr;
    }
    vTaskDelay(pdMS_TO_TICKS(kCheckEveryMs));
  }
}
}

inline void studioHealthTick() {
  static bool started = false;
  static uint32_t lastAttempt = 0;
  const uint32_t now = millis();
  if (started || now - lastAttempt < studio_health::kCheckEveryMs) return;
  lastAttempt = now;
  if (studio_health::onConfiguredAddress()) {
    started = xTaskCreate(studio_health::maintain, "studio-health", 4608, nullptr,
                          tskIDLE_PRIORITY + 1, nullptr) == pdPASS;
  }
}
