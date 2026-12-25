from pathlib import Path
from hashlib import sha256
import sys
p=Path(sys.argv[1])
assert sha256(p.read_bytes()).hexdigest()=='7e86dd4f13ea035b717433e1e31a2e0607b2ee82575bdea60a1aa7ebe6c0379a'
s=p.read_text()
def sub(a,b,n=1):
 global s
 assert s.count(a)==n,(a,s.count(a))
 s=s.replace(a,b)
sub('4.0 RC35 OTA-TEST','4.0 RC38 Studio HTTPS',2)
sub('#include <esp_ota_ops.h>','#include <esp_ota_ops.h>\n#include "StudioBoot.h"')
sub('#include <XPT2046_Touchscreen.h>','#include <XPT2046_Touchscreen.h>\n#include "studio_https_health.h"')
sub('Arduino_DataBus *bus = new Arduino_ESP32SPI(2, 15, 14, 13, 12, HSPI);\nArduino_GFX *gfx = new Arduino_ST7796(bus, GFX_NOT_DEFINED, 1);','Arduino_DataBus *bus = nullptr;\nArduino_GFX *gfx = nullptr;\nstatic bool studioBootReady = false;')
sub('  prefs.begin("tramli-bern", false);','  // Preferences opened during the local boot check.')
sub('  gfx->begin(27000000);','''  // No networking, splash, touch calibration or HTTPS before the OTA decision.
  static Arduino_ESP32SPI panelBus(2, 15, 14, 13, 12, HSPI);
  static Arduino_ST7796 panel(&panelBus, GFX_NOT_DEFINED, 1);
  bus = &panelBus;
  gfx = &panel;
  const bool displayOk = gfx->begin(27000000);
  const bool settingsOk = prefs.begin("tramli-bern", false);
  studioBootReady = studioBootConfirm(displayOk, settingsOk, studio_health::ready());
  Serial.printf("RC38 boot self-check %d, display %d, NVS %d, reset %u\\n",
                studioBootReady, displayOk, settingsOk, (unsigned)esp_reset_reason());''')
sub('  serviceWifi();\n  serviceWifiQR();','  serviceWifi();\n  if (studioBootReady) studioHealthTick();\n  serviceWifiQR();')
sub("autocomplete='new-password'>","autocomplete='new-password'><label><input type='checkbox' autocomplete='off' onchange='this.form.elements.pass.type=this.checked?&quot;text&quot;:&quot;password&quot;'> Passwort anzeigen</label>")
p.write_text(s)
