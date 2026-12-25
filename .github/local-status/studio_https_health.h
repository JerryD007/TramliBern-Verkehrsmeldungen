#pragma once

#include <WiFi.h>
#pragma push_macro("HTTP_ANY")
#undef HTTP_ANY
#include <esp_https_server.h>
#pragma pop_macro("HTTP_ANY")
#include <esp_idf_version.h>
#include <lwip/sockets.h>

// The public build contains no credentials. This immutable block is
// personalized only in the owner's private build.
extern const unsigned char watchBundle[1024];
inline const unsigned char* localBlock() {
  const unsigned char *p = watchBundle;
  asm volatile("" : "+r"(p));
  return p;
}
inline const char* watchIp(unsigned i) {
  return reinterpret_cast<const char*>(localBlock()+16+16*(i<3 ? i : 0));
}
#define TRAMLI_WATCH_PAUSED() (otaActive.load())
#include "TramliWatch.h"
#undef TRAMLI_WATCH_PAUSED
namespace studio_health {
inline const char* originName() {return reinterpret_cast<const char*>(localBlock()+64);}
inline const char* healthBody() {return reinterpret_cast<const char*>(localBlock()+160);}
inline IPAddress configuredIp() {
  IPAddress ip;
  if (!ip.fromString(watchIp(0))) return IPAddress(0,0,0,0);
  return ip;
}
inline unsigned certLen() {return localBlock()[8]+256u*localBlock()[9];}
inline unsigned keyLen() {return localBlock()[10]+256u*localBlock()[11];}
constexpr uint16_t kPort=8443;
constexpr uint32_t kCheckEveryMs=10000;
inline bool onConfiguredAddress() {
  return !memcmp(localBlock(),"RU37LAN1",8) && certLen()>0 && certLen()<=576 && keyLen()>0 && keyLen()<=128 && WiFi.status() == WL_CONNECTED && WiFi.localIP() == configuredIp();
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

inline esp_err_t reply(httpd_req_t* request, bool displays) {
  const int socket = httpd_req_to_sockfd(request);
  char origin[96] = {};
  if (!onConfiguredAddress() || !acceptedOnConfiguredAddress(socket) ||
      httpd_req_get_hdr_value_str(request, "Origin", origin, sizeof(origin)) != ESP_OK ||
      strcmp(origin, originName()) != 0) {
    return httpd_resp_send_err(request, HTTPD_403_FORBIDDEN, nullptr);
  }
  httpd_resp_set_hdr(request, "Access-Control-Allow-Origin", originName());
  httpd_resp_set_hdr(request, "Vary", "Origin");
  httpd_resp_set_hdr(request, "Cache-Control", "no-store");
  httpd_resp_set_hdr(request, "Connection", "close");
  httpd_resp_set_type(request, "application/json");
  char sample[288];
  if (displays && !TramliWatch::snapshot(sample,sizeof(sample))) {
    return httpd_resp_send_err(request,HTTPD_500_INTERNAL_SERVER_ERROR,nullptr);
  }
  const char *body=displays ? sample : healthBody();
  const esp_err_t result = httpd_resp_send(request,body,strlen(body));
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
  config.httpd.max_uri_handlers = 2;
  config.httpd.backlog_conn = 1;
  config.httpd.lru_purge_enable = true;
  config.httpd.recv_wait_timeout = 2;
  config.httpd.send_wait_timeout = 2;
#if ESP_IDF_VERSION_MAJOR >= 5
  config.servercert = (localBlock()+320);
  config.servercert_len = certLen();
#else
  config.cacert_pem = (localBlock()+320);
  config.cacert_len = certLen();
#endif
#if ESP_IDF_VERSION >= ESP_IDF_VERSION_VAL(5, 5, 0)
  config.tls_handshake_timeout_ms = 2000;
#endif
  config.prvtkey_pem = (localBlock()+896);
  config.prvtkey_len = keyLen();
  if (httpd_ssl_start(&server, &config) != ESP_OK) return nullptr;
  httpd_uri_t health = {};
  health.uri = "/health";
  health.method = HTTP_GET;
  health.handler = [](httpd_req_t *r){return reply(r,false);};
  httpd_uri_t local = {};
  local.uri = "/tramli";
  local.method = HTTP_GET;
  local.handler = [](httpd_req_t *r){return reply(r,true);};
  if (httpd_register_uri_handler(server, &health) != ESP_OK ||
      httpd_register_uri_handler(server, &local) != ESP_OK) {
    httpd_ssl_stop(server);
    return nullptr;
  }
  return server;
}

inline void maintain(void*) {
  httpd_handle_t server = nullptr;
  bool workerStarted=false;
  for (;;) {
    const bool connected = onConfiguredAddress();
    if (server == nullptr && connected) server = start();
    // Keep the pre-existing health endpoint available if worker allocation must wait.
    if (server != nullptr && connected && !workerStarted) workerStarted = TramliWatch::start();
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
    started = xTaskCreate(studio_health::maintain, "studio-health", 3072, nullptr,
                          tskIDLE_PRIORITY + 1, nullptr) == pdPASS;
  }
}
