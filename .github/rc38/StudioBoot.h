#pragma once
#include <esp_ota_ops.h>
#include <esp_system.h>

// Include once in the sketch. Replace Arduino's weak hook so initArduino()
// leaves a trial image pending until the local checks below have passed.
extern "C" bool verifyRollbackLater(void) { return true; }

static bool studioSlotOK(const esp_partition_t *p) {
  return p && p->type == ESP_PARTITION_TYPE_APP && p->size == 0x1e0000 &&
    ((p->subtype == ESP_PARTITION_SUBTYPE_APP_OTA_0 && p->address == 0x10000) ||
     (p->subtype == ESP_PARTITION_SUBTYPE_APP_OTA_1 && p->address == 0x1f0000));
}

static bool studioSelected(const esp_partition_t *running) {
  const esp_partition_t *boot = esp_ota_get_boot_partition();
  return studioSlotOK(running) && studioSlotOK(boot) && running->address == boot->address;
}

static bool studioBootConfirm(bool displayOk, bool settingsOk, bool provisioned) {
  const esp_partition_t *run = esp_ota_get_running_partition();
  if (!run) return false;
  esp_ota_img_states_t state = ESP_OTA_IMG_UNDEFINED;
  const esp_err_t result = esp_ota_get_state_partition(run, &state);
  const bool localOK = displayOk && settingsOk && provisioned && studioSelected(run);

  // Fresh USB install, empty OTA metadata, no factory partition.
  if (result == ESP_ERR_NOT_FOUND)
    return localOK && run->subtype == ESP_PARTITION_SUBTYPE_APP_OTA_0;
  if (result != ESP_OK) return false;
  if (state != ESP_OTA_IMG_PENDING_VERIFY)
    return localOK && (state == ESP_OTA_IMG_VALID || state == ESP_OTA_IMG_UNDEFINED);

  // Only an actual pending trial can request a restart. Never rewrite the
  // selector manually or retry a failed commit against a different slot.
  if (localOK && esp_ota_mark_app_valid_cancel_rollback() == ESP_OK &&
      esp_ota_get_state_partition(run, &state) == ESP_OK &&
      state == ESP_OTA_IMG_VALID && studioSelected(run)) return true;
  esp_restart();
  return false;
}
