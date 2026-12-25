#include <stdint.h>
// Reserve DROM space only. Personalization takes place exclusively offline.
alignas(4) extern const uint8_t studioRc38Config[1024] = "JARO_TRAMLI_RC38_UNPROVISIONED";
