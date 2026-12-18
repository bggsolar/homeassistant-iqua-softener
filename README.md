# iQua Softener für Home Assistant

Custom Integration für [Home Assistant](https://www.home-assistant.io/), die Daten eines iQua-fähigen Wasserenthärters (z. B. **LEYCOsoft PRO**) aus der iQua-Cloud (`app.myiquaapp.com`) liest.

Die Integration wurde für die aktuelle iQua-Web-API neu aufgebaut. Die Idee stammt von [arturzx/homeassistant-iqua-softener](https://github.com/arturzx/homeassistant-iqua-softener), das nicht mehr weiterentwickelt wird.

![Sensoren in Home Assistant](sensor.png)

## Funktionen

- Rund 45 Sensoren aus der Cloud: Restkapazität, Wasserverbrauch (heute, gesamt, Ø), Durchfluss, Salz, Regenerationen, Stromausfälle, Funktionsprüfung, Verbrauchsmuster je Wochentag.
- Eigene Berechnungen: Restkapazität in Litern und %, Tage seit letzter Regeneration, Ø Tagesverbrauch, Ø Tage zwischen Regenerationen. Die Werte werden lokal gespeichert und überstehen Neustarts.
- Binärsensoren: Regeneration läuft, Kapazitätsberechnung bereit, Natrium-Grenzwert überschritten.
- Optional mit Hauswasserzähler: Rohwasseranteil (Verschnitt), effektive Härte (heute und geglättet) und effektiver Natriumgehalt.

Die Cloud wird alle **15 Minuten** abgefragt. Kürzere Intervalle führen dazu, dass der iQua-Server die IP sperrt.

## Installation

**HACS:** Dieses Repository als benutzerdefiniertes Repository (Typ *Integration*) hinzufügen und „iQua Softener“ installieren.

**Manuell:** Den Ordner `custom_components/iqua_softener` in das `config`-Verzeichnis von Home Assistant kopieren.

Anschließend Home Assistant neu starten.

## Einrichtung

`Einstellungen → Geräte & Dienste → Integration hinzufügen → iQua Softener`

Benötigt werden:

- E-Mail und Passwort des iQua-Kontos
- die **Geräte-UUID** (nicht die Seriennummer)

So findest du die UUID: Auf https://app.myiquaapp.com anmelden, unter **My devices** das Gerät öffnen und die UUID aus der URL kopieren: `https://app.myiquaapp.com/devices/<DEVICE_UUID>`.

Die Zugangsdaten werden bei der Einrichtung geprüft. Lehnt die Cloud sie später ab (z. B. nach einer Passwortänderung), bietet Home Assistant automatisch eine Neuanmeldung an.

## Optionen

`Einstellungen → Geräte & Dienste → iQua Softener → Konfigurieren`

- **Wasserzähler Haus (Sensor):** z. B. `sensor.watermeter_value`. Ohne Hauszähler bleiben die Verschnitt-Sensoren *nicht verfügbar*.
- **Einheit Hauszähler:** `auto` (Einheit am Sensor erkennen), `m3`, `l` oder `factor` (eigener Faktor zu Litern).
- **Eigenverbrauch pro Regeneration (Liter):** Standard 100 L. Wird an Regenerationstagen vom Hausverbrauch abgezogen.

Härte und Natrium stellst du direkt am Gerät über die Konfigurations-Entitäten ein. Änderungen wirken sofort, ohne Neustart:

| Entität | Standard |
|---|---|
| Rohwasserhärte (°dH) | Wert aus der Cloud, sonst **12,0 °dH** |
| Weichwasserhärte (°dH) | 0,0 °dH |
| Natrium im Rohwasser (mg/L) | 80,0 mg/L |

## Berechnungen

Alle Verschnitt-Werte beziehen sich auf **heute**, weil Haus- und Enthärterzähler unterschiedliche Startpunkte haben.

- **Rohwasser heute** = Haus heute − Enthärter heute
- **Rohwasseranteil heute** = Rohwasser heute / Haus heute
- **Effektive Härte heute** = Rohwasserhärte × Rohwasseranteil + Weichwasserhärte × (1 − Rohwasseranteil)
- **Effektive Härte (geglättet):** EWMA mit ca. 60 Minuten Zeitkonstante

**Natrium:** Bei der Enthärtung durch Ionenaustausch werden pro entferntem °dH etwa 8 mg/L Natrium zugegeben (LEYCOsoft-PRO-Serviceanleitung):

`Na_eff = Na_roh + (H_roh − H_eff) × 8`

Der Binärsensor wird `an`, sobald `Na_eff` den Grenzwert der Trinkwasserverordnung von **200 mg/L** überschreitet.

Leistungsdaten der LEYCOsoft Pro 9 zur Plausibilisierung: [docs/leycosoft_pro_9.md](docs/leycosoft_pro_9.md)

## Entwicklung

```bash
pip install -r requirements_test.txt
python -m pytest
```

Jeder Push und Pull Request wird mit hassfest, der HACS-Validierung und den Tests geprüft.

## Lizenz

[MIT](LICENSE)
