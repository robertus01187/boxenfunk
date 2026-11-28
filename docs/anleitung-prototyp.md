# Anleitung: Overlay-Prototyp in Le Mans Ultimate ausprobieren

Ab Version 0.3.0 zeigt `Boxenfunk.exe` die ersten Overlays live über LMU:
**Standings, Relative, Delta, Inputs, VE & Sprit, Sprit-Rechner und Flaggen**. Das ist ein Prototyp: Aussehen nach den
Entwürfen aus dem Design-Thread, aber noch ohne Einstellungsfenster je Widget, ohne Taste zum
Ein-/Ausblenden und nur für LMU.

## Einmalig vorbereiten

1. Auf der [Release-Seite](https://github.com/robertus01187/boxenfunk/releases/latest) die Datei
   **`Boxenfunk.exe`** herunterladen und in deinen Boxenfunk-Ordner legen (z. B. `C:\Boxenfunk\`).
2. Herstellerlogos (optional): den Ordner **`Boxenfunk-Logos`** (bekommst du im Projekt-Chat als ZIP)
   direkt neben die exe legen. Ohne Logos stehen dort Kürzel wie „POR“ oder „BMW“.
3. In LMU muss **„Enable Plugins“** an sein (wie beim Recorder, siehe `anleitung-aufnahme.md`).
4. In LMU unter **Einstellungen → Grafik → Anzeigemodus** „**Rahmenloses Fenster**“ (Borderless)
   wählen. Im echten Vollbild liegen die Overlays hinter dem Spiel.

## Ausprobieren

1. `Boxenfunk.exe` starten (Windows-Warnung: „Weitere Informationen“ → „Trotzdem ausführen“).
   Es öffnet sich das kleine Boxenfunk-Fenster mit „Warte auf Le Mans Ultimate …“.
2. LMU starten und auf die Strecke fahren. Sobald du im Auto sitzt, erscheinen die Overlays und im
   Boxenfunk-Fenster steht „LMU verbunden“.
3. **Verschieben:** Im Boxenfunk-Fenster auf **„Overlays verschieben“** klicken. Die Overlays
   bekommen einen gelben gestrichelten Rahmen und lassen sich mit der Maus ziehen. Danach
   **„Fertig – Positionen festsetzen“** klicken. Die Positionen werden gespeichert.
   Tipp: Zum Verschieben im Spiel kurz mit Alt+Tab zum Boxenfunk-Fenster wechseln.
4. **Größe:** Im Verschiebe-Modus an der gelben Ecke unten rechts eines Widgets ziehen: alles wird gleichmäßig größer. An einer Kante (links, rechts, oben, unten) ziehen macht das Widget nur breiter oder höher; wird es zu eng, blendet es Teile aus. Jedes Widget merkt sich Größe und Form.
5. **Voreinstellungen:** Training, Quali, Rennen und Zuschauen haben je eigene Widgets, Positionen und Größen. „Automatisch“ nimmt die passende. Zum Bearbeiten oben die Voreinstellung wählen, dann verschieben und an/aus schalten; danach wieder „Automatisch“ wählen.
   **VE & Sprit:** „Nachtanken bis zum Ende“ an/aus und die Zahl der Sicherheitsrunden stellst du im Boxenfunk-Fenster ein.
6. **Standings:** „Alle Klassen“ (jede Klasse mit Namen getrennt) oder „Nur meine Klasse“.
   **Spaltenbreiten:** „Overlays verschieben“ drücken, dann oben rechts am Standings-Widget auf den
   Bleistift klicken. Jede Spalte bekommt eine gestrichelte Linie am rechten Rand; die Linie mit
   gedrückter Maustaste nach links oder rechts ziehen. Schmaler als der Inhalt geht nicht (die Linie
   wird dann rot). Ohne laufendes Spiel zeigt das Widget dafür Beispielzeilen. Nochmal auf den
   Bleistift oder „Fertig“ drücken zum Festsetzen. „Spaltenbreiten zurücksetzen“ stellt alles zurück.
   **Zu lange Namen:** entweder „Vorname abkürzen“ (aus „Max Mustermann“ wird „M. Mustermann“) oder
   „Weich ausblenden“ (der Name läuft vor der nächsten Spalte unsichtbar aus).
7. **Zuschauen:** Fährt ein Teamkollege, folgen Standings, Relative, VE und Flaggen automatisch dem Auto, in dem du zuletzt gesessen hast. Unter „Beim Zuschauen folgen“ kannst du auch ein anderes Auto wählen. Delta, Inputs und Reifen sind dann aus, weil LMU diese Werte beim Zuschauen nicht liefert.
8. **Einzelne Widgets aus:** Haken im Boxenfunk-Fenster entfernen.
9. **Animation:** Im Boxenfunk-Fenster oben auf den Reiter „Animation“. Für Standings und Relative getrennt wählen, wie die Zeilen bei einem Überholmanöver die Plätze tauschen (Aus, Gleiten, Gleiten + Aufleuchten, Überblenden) und wie schnell. Die Vorschau darunter zeigt es sofort.
10. **Beenden:** Boxenfunk-Fenster schließen.

## Neue Version holen

Ab Version 0.3.1 gibt es im Boxenfunk-Fenster den Knopf **„Nach Update suchen“**. Er lädt die
neueste Boxenfunk.exe, tauscht sie aus und startet Boxenfunk neu. Deine Einstellungen (Positionen,
Größe, Auswahl) bleiben erhalten. Gibt es eine neue Version, steht das schon beim Start auf dem Knopf.

## Beim Testen mitschreiben lassen

Drück beim Testen im Boxenfunk-Fenster auf **„● Aufnahme starten“** (ab Version 0.3.2; vorher den
Boxenfunk-LMU-Recorder zusätzlich starten) und danach auf **„■ Aufnahme beenden“**. Mit
**„Aufnahmen-Ordner öffnen“** kommst du direkt zu den Dateien; schick mir alle Dateien der Aufnahme.
Ich kann dann genau nachspielen, was die Overlays gezeigt haben, und automatisch mit den Werten des
Spiels vergleichen. Siehst du etwas Falsches, merk dir grob die Uhrzeit oder mach ein Bildschirmfoto.

## Was die Widgets zeigen

- **Standings:** je Klasse die Spitze, in deiner Klasse zusätzlich die Autos um dich herum.
  Spalten: Klassenplatz, gewonnene/verlorene Plätze seit dem Start, Startnummer, Fahrer, Marke,
  Abstand zur Klassenspitze (GAP), zum Auto davor (INT), letzte Runde (lila Strich = schnellste der
  Klasse, grün = eigene Bestzeit), Reifen, VE in %, Box-Status (BOX = Stopp angefordert, PIT = in der
  Box, sonst Runden seit dem letzten Stopp), Anzahl Stopps, Trend: Rundenzeit-Unterschied der letzten
  3 Runden zu dir (grün = du warst schneller, nur deine Klasse).
- **Relative:** die 3 Autos vor und hinter dir auf der Strecke, Abstand in Sekunden. Rot = liegt
  Runden vor dir, blau = liegt Runden hinter dir (überrundet), weiß = gleiche Runde.
- **Delta:** Abstand zu deiner Bestzeit in dieser Session, Pfeil = gewinnst/verlierst du gerade,
  darunter die geschätzte Rundenzeit.
- **Inputs:** Gas (grün) und Bremse (rot, gelb wenn ABS eingreift) der letzten 8 Sekunden, Balken,
  Gang, Tempo, Lenkrad. Leisten links: ABS (gelb) und TC (blau) leuchten, wenn sie eingreifen.
- **VE & Sprit:** Stand und Restrunden (Durchschnitt der letzten 5 sauberen Runden), der knappere
  Wert gelb markiert. Kasten „+1 Runde“: wie viel du pro Runde verbrauchen darfst, um eine Runde
  länger zu fahren, und wie viel du dafür sparen musst.
- **Sprit-Rechner:** Oben Liter im Tank, Tankbalken (weißer Strich = so viel bräuchtest du ab jetzt
  bis ins Ziel) und gefahrene / ungefähr gesamte Runden. Darunter vier Zeilen mit je einem
  Verbrauch: **Ø** (Schnitt der letzten 5 sauberen Runden), **QUALI** (Verbrauch deiner schnellsten
  Runde = volles Tempo), **LAST** (letzte Runde) und **-1 LAP** (Ø, aber eine Runde weniger bis ins
  Ziel). Je Zeile: Verbrauch pro Runde, Runden, die der Tank noch reicht, wie viel du nachtanken
  musst und was im Ziel übrig bleibt, wenn du die BOX-Menge tankst (rot = fehlt). **BOX** = Ø-Bedarf
  auf ganze Liter aufgerundet; Haken = passt in einen Stopp, rotes Ausrufezeichen = Tank zu klein.
  Beim Zuschauen aus (LMU liefert dann keinen Sprit).

## Was ich wissen möchte

- Erscheinen die Overlays über LMU und bleibt das Spiel flüssig?
- Klickt man im Rennen durch die Overlays hindurch (Maus ins Spiel)?
- Stimmen Plätze und Abstände ungefähr mit der Anzeige im Spiel oder TinyPedal überein?
- Was stört am Aussehen oder fehlt dir zuerst?

## Für die Entwicklung (nicht nötig zum Ausprobieren)

Ohne Spiel lässt sich eine Aufnahme abspielen:
`Boxenfunk.exe --abspielen <Aufnahme-Ordner> --ab-rennen --tempo 4`
