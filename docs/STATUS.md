# Projektstatus Boxenfunk

> Einzige Wahrheitsquelle zwischen Threads. Am Ende jedes Threads aktualisieren.

**Stand:** 2026-12-23 · **Version:** 0.12.0 (Styles überarbeitet) · **Letzter Thread:** Projekt verbessern

## Erledigt
- Styles überarbeitet (v0.12.0): Regeln stehen oben in `overlay/style.py`. Jeder Style setzt alle
  Farbrollen aus `overlay/base.py`, dazu Formen (`base.Form`) und Fahrerfarben. Widgets zeichnen
  Kästen, Balken und Felder nur über `base.panel/bar/chip`, keine festen Farben. Auswahl mit
  Bildern: `overlay/stilkarten.py`. Schlüssel design_1…4 bleiben in den Einstellungen gespeichert.
- T0 (abgenommen: exe startet beim Nutzer, Fenster erscheint): Repo-Gerüst, `pyproject.toml`, Ordnerstruktur, leere Qt-App (Statusfenster, `--version`,
  `--quit-after`), CI (ruff + pytest auf ubuntu + windows), Release-Workflow (PyInstaller-exe; neue Version in
  `pyproject.toml` + Push nach main → Release `vX.Y.Z` wird automatisch angelegt, inkl. Smoke-Test der exe), ADR-001, GPLv3-Lizenz.

- T1 (Umsetzung): `Boxenfunk-LMU-Recorder.exe` (Konsole) zeichnet LMU-Shared-Memory mit 5 Hz als
  `.jsonl.gz` auf (nur Änderungen, Keyframe/60 s, Rotation/Stunde, Rohkopie/5 min, absturzsicher).
  Auswertung `Boxenfunk-LMU-Recorder pruefen <Datei|Ordner>` rekonstruiert Standings, eigene Runden/VE,
  Boxenstopps. Format + offene Prüfpunkte: ADR-002. Nutzer-Anleitung: `docs/anleitung-aufnahme.md`.
  Getestet mit simuliertem Multiclass-Rennen (tests/unit/fake_lmu.py), echte Daten fehlen noch.

- iRacing-Recorder (v0.2.0, Branch `claude/project-thread-04uhgp`): `Boxenfunk-iRacing-Recorder.exe`,
  eigenes Programm + eigener Ordner, gleiches Format (ADR-002 Nachtrag), Auswertung per `pruefen`.
  Getestet mit simuliertem Rennen, auch über den echten `pyirsdk`-Lesepfad (Speicherabbild). Anleitung:
  `docs/anleitung-iracing.md`. Echte Aufnahme fehlt noch.

- Overlay-Prototyp (v0.3.0, Branch `claude/project-thread-zmgetj`): `Boxenfunk.exe` zeigt Standings,
  Relative, Delta, Inputs, VE & Sprit live über LMU (Qt, rahmenlose durchklickbare Fenster,
  `overlay/`). Vorgezogener Teil von T2: `model/race_state.py`, `adapters/lmu/translate.py`,
  `adapters/sources.py` (Live + `ReplaySource`), `core/tracker.py`, `core/views.py`.
  Geprüft mit der LMU-Aufnahme eines 1h-Rennens (Bahrain, 38 Autos, Hyper+GT3): VE-Verbrauch je
  Runde stimmt mit der Recorder-Auswertung überein (5,37 %), Abstände über `mTimeBehindNext`.
  Anleitung `docs/anleitung-prototyp.md`. v0.3.0 von Robert live getestet (14.11.): VE/Sprit,
  Delta, Inputs ok; Relative ungenau, Input-Graph ruckelig, Standings-Format → behoben in 0.3.1
  (`core/track_timing.py`, schneller Eingabe-Weg, Update-Knopf `updater.py`, Abgleich
  `core/abgleich.py`). Prüfweg: Robert lässt beim Testen den LMU-Recorder mitlaufen, Abgleich
  läuft dann auf der Aufnahme.

- Widget-Einstellungen LMU (v0.8.1, Branch `claude/project-thread-32jph5`): `overlay/options.py`
  (Liste der Einstellungen je Widget, gespeichert unter `widget_einstellungen`, nur Abweichungen),
  `overlay/einstellungen.py` (Einstellfenster mit Reitern und Live-Vorschau), `overlay/demo.py`
  (Beispielrennen für die Vorschau), `core/delta.py` (eigenes Delta zu letzter Runde / Stint-Bestzeit
  wie TinyPedal module_delta). Nicht gebaut: Wetter/Strategie/Circle-of-Doom (Widgets fehlen),
  Einstellungen je Situation, Delta zu Feld-Bestzeit/Optimalrunde und Sektoren, Lock/Spin-LEDs,
  Sprit-Planer vor dem Rennen, Flagge an eigenem Platz, Reifen „nächster Stopp“, Größe als Regler.

- Stream-Look (v0.9.0, Branch `claude/project-thread-90487m`): Style `design_4`
  (`overlay/style.py`, Positionsspalte `pos="strip"`), Schaltblitze im Inputs-Widget
  (`core/revlights.py`, wie TinyPedal rpm_led, iRacing PlayerCarSL*RPM), Widget Wetter
  (`WeatherOverlay`), Knopf „Stream-Look übernehmen“ (`Controller.apply_stream_look`), neue Datenfelder (Feuchte, Wind, Himmel, Grip, Incident-Grenze,
  Sektor-Anfänge, iRating/Lizenz/Land, Gänge, Begrenzer). Neue Widgets sind erst aus
  (`Overlay.default_on`). Sektoren-Widget („VS Session Best Lap“) auf Roberts Wunsch wieder entfernt: gehört zu iRacing selbst.
  Nicht gebaut: Länderflaggen (iRacing meldet das Land als Text
  `FlairName`, Flaggenbilder fehlen), „Show reference car“, Wetter-Vorhersage aus dem Entwurf.

- Circle of Doom (v0.10.0, Branch `claude/project-thread-x4ifm6`): Widget `overlay/cod.py`
  (`DoomOverlay`, Schlüssel `cod`), Rechnung `core/pitloss.py` (`PitLoss` lernt je Strecke
  Durchfahrt/Volltank/Reifen, gespeichert in `boxenverlust.json`; `doom_view` = Platz nach dem
  Stopp über die eigene Vergleichsrunde wie TinyPedal track_map). LMU-Standzeit aus dem
  Boxenmenü per REST (`adapters/lmu/rest.py`, Port 6397, ungetestet live), iRacing aus
  `PitSvFlags`/`PitSvFuel`. Einstellfenster: `AUTO_BY` (grünes „auto“), `size_at`/`TAB_COLS`
  für die Anordnung wie im Entwurf. Nicht gebaut: Situation-Vorgaben aus dem Entwurf (Quali:
  Tanken „nur bis Ziel“), Strafen (Drive-Through/Stop&Go).

- Robustheit, Strategie, Renningenieur (v0.11.0, Branch `claude/project-thread-5q02fj`):
  `overlay/protokoll.py` (Protokoll `boxenfunk.log`), `overlay/einzelstart.py`, `overlay/tray.py`,
  `SimStatusProbe` in `adapters/iracing/sdk.py`. Strategie: `strategy/stints.py`,
  `strategy/planer.py`, Widget `overlay/strategie.py`. Renningenieur (T8a): `engineer/sammler.py`
  (auch live im Controller), `bericht.py` (Datenpaket), `seite.html` (Vorlage), `lesen.py`
  (eigener Prozess `--auswerten`), Fenster `overlay/renningenieur.py`. Geprüft mit der
  8h-Aufnahme und dem iRacing-Rennen. **Ungetestet im laufenden Spiel:** Einfrieren unter Windows
  behoben?, Symbol neben der Uhr/Autostart, Strategie live, Renningenieur „Laufendes Rennen“.

## Entscheidungen
| ID | Entscheidung | Status |
|---|---|---|
| D1 | Python 3.12 + PySide6 | ✅ |
| D2 | exe-Build über GitHub Actions | ✅ |
| D3 | Lizenz GPL-3.0-or-later | ✅ (Nutzer bestätigt 2026-11-12) |
| D4 | Repo öffentlich | ✅ (Nutzer hat es öffentlich angelegt) |

## Nächster Schritt
- Rückmeldung zu 0.11.0 aus einem echten Rennen (am besten mit Boxenstopp und Aufnahme).
- Strategie-Aussehen: Entwurf gefiel dem Nutzer noch nicht ganz, er sagt, was anders soll.
- Danach: Wetter-Vorhersage, Renningenieur online/teilen (T8c), Sprachansagen (T9).

## Offene Punkte
- iRacing: noch keine Aufnahme mit Boxenstopp oder Fahrerwechsel.

## Hinweise für Claude
- Diese Session darf keine Tags pushen und keine Releases per API anlegen → Releases entstehen nur über release.yml beim Push nach main.
- Nutzer ist kein Programmierer: einfache Sprache, keine Fachbegriffe.

## Technische Schulden
- Relative-Abstand wie TinyPedal aus der Differenz von mTimeIntoLap (seit 0.3.4).
  Live-Quelle baut pro Abfrage den kompletten Snapshot (ca. 3 ms bei 20 Hz), später gezielter lesen.
- Recorder-Fenster: Status als neue Zeile alle 10 s (kein schönes Live-Feld).
- exe ist nicht signiert (SmartScreen-Warnung).
- `--onefile` startet etwas langsamer (Entpacken); ggf. später `--onedir`.
