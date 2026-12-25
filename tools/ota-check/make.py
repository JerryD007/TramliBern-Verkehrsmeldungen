#!/usr/bin/env python3
"""Generate one readable, offline Script Editor file, UTF-8."""
from pathlib import Path
from sys import argv
import json
source=Path(__file__).with_name("reader.pl").read_text(encoding="utf-8")
script='''-- Trämli 1 • Pouze čtení přes USB. Spuštění v Editoru skriptů pomocí ▶.
-- Použije místní esptool z Arduino IDE. Žádný přenos na internet ani zápis do flash.
on run
    display dialog "Odpoj od Macu jen USB kabel Trämli 1. Ostatní zařízení nech zapojená. Zavři sériový monitor pro tuto desku." buttons {"Zrušit", "Pokračovat"} default button "Pokračovat" cancel button "Zrušit" with title "Trämli 1 • 1/2"
    set readerText to my usbSource()
    set commandBase to "/usr/bin/perl -e " & quoted form of readerText & " -- "
    try
        set startPorts to do shell script (commandBase & "before")
        set reportLine to startPorts
        if startPorts starts with "LIST" then
            display dialog "Teď připoj Trämli 1 datovým kabelem. Během kontroly nepřipojuj další zařízení. Displej se může dvakrát restartovat." buttons {"Zrušit", "Přečíst"} default button "Přečíst" cancel button "Zrušit" with title "Trämli 1 • 2/2"
            set scanText to do shell script (commandBase & "find " & quoted form of startPorts)
            set newPorts to paragraph 1 of scanText
            set reportLine to newPorts
            if newPorts starts with "LIST;" then
                set portNames to paragraphs 2 thru -1 of scanText
                if (count of portNames) is 1 then
                    set selectedPort to item 1 of portNames
                else
                    set pickedPorts to choose from list portNames with title "Trämli 1 • USB" with prompt "Přibylo více portů. Vyber jen známý port Trämli 1. Pokud si nejsi jistý, zvol Zrušit." OK button name "Přečíst" cancel button name "Zrušit"
                    if pickedPorts is false then return "Zrušeno"
                    set selectedPort to item 1 of pickedPorts
                end if
                with timeout of 180 seconds
                    set reportLine to do shell script (commandBase & "read " & quoted form of startPorts & " " & quoted form of newPorts & " " & quoted form of selectedPort)
                end timeout
            end if
        end if
    on error errorText number errorNumber
        if errorNumber is -128 then return "Zrušeno"
        set reportLine to "MAC-" & (errorNumber as text)
    end try
    set hint to "Zkopíruj výsledek a vlož ho do chatu. Zkratka HDR označuje jen hlavičku firmwaru."
    if reportLine is "NO-ESPTOOL" then
        set hint to "V Arduino IDE jsem nenašel nástroj esptool pro ESP32. Desky jsem se nedotkl."
    else if reportLine is "NO-NEW-USB" then
        set hint to "Nepřibyl žádný port. Zkontroluj datový kabel. Při prvním kroku musí být USB Trämli odpojené."
    else if reportLine is "PORT-CHANGED" then
        set hint to "Během kontroly se změnily porty. Pro jistotu jsem zastavil čtení. Neměň připojení ostatních zařízení."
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
