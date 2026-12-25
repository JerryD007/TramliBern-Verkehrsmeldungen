#!/usr/bin/env python3
"""Generate one readable, offline Script Editor file, UTF-8."""
from pathlib import Path
from sys import argv
import json
source=Path(__file__).with_name("reader.pl").read_text(encoding="utf-8")
script='''-- Trämli 1 • Pouze čtení přes USB. Spuštění v Editoru skriptů pomocí ▶.
-- Použije místní esptool z Arduino IDE. Žádný přenos na internet ani zápis do flash.
on run
    display dialog "Připoj přes USB jen Trämli 1 a zavři sériový monitor. Displej se krátce restartuje. Počkej na výsledek." buttons {"Zrušit", "Přečíst"} default button "Přečíst" cancel button "Zrušit" with title "Trämli 1 • Kontrola startu"
    set readerText to my usbSource()
    try
        with timeout of 180 seconds
            set reportLine to do shell script ("/usr/bin/perl -e " & quoted form of readerText)
        end timeout
    on error errorText number errorNumber
        set reportLine to "MAC-" & (errorNumber as text)
    end try
    set hint to "Zkopíruj výsledek a vlož ho do chatu. Zkratka HDR označuje jen hlavičku firmwaru."
    if reportLine is "NO-ESPTOOL" then
        set hint to "V Arduino IDE jsem nenašel nástroj esptool pro ESP32. Desky jsem se nedotkl."
    else if reportLine is "NO-USB" then
        set hint to "Nevidím sériový port. Zkontroluj datový USB kabel a připojení desky."
    else if reportLine is "MULTIPLE-USB" then
        set hint to "Je připojeno více sériových zařízení. Nech připojené jen Trämli 1 a spusť kontrolu znovu."
    else if reportLine is "LAYOUT" then
        set hint to "Rozložení paměti neodpovídá projektu. Další čtení jsem zastavil."
    else if reportLine starts with "USB-" or reportLine starts with "TIMEOUT-" then
        set hint to "Čtení se nezdařilo. Ujisti se, že je sériový monitor zavřený. Pokud obrazovka zhasla, po ukončení kontroly desku restartuj."
    else if reportLine starts with "MAC-" then
        set hint to "Na tomto Macu se místní kontrola nepodařila. Stačí poslat uvedený kód."
    end if
    set answerBox to display dialog (reportLine & return & return & hint) buttons {"Zavřít", "Zkopírovat"} default button "Zkopírovat" with title "Trämli 1 • Výsledek"
    if button returned of answerBox is "Zkopírovat" then set the clipboard to reportLine
    return reportLine
end run

-- Čitelný zdroj místní kontroly. Zpřístupňuje pouze kód stavu a typ hlavičky.
on usbSource()
    set sourceText to ""
''' + ''.join('    set sourceText to sourceText & ' + json.dumps(line,ensure_ascii=False) + ' & linefeed\n' for line in source.splitlines()) + '''    return sourceText
end usbSource
'''
Path(argv[1]).write_text(script,encoding="utf-8")
