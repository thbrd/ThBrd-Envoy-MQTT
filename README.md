# ThBrd - Envoy - MQTT

Deze app leest je Enphase IQ Gateway lokaal uit en stuurt de gegevens naar je MQTT-broker. Je kunt de berichten gebruiken in Home Assistant en Node-RED.

## Installeren in Home Assistant

1. Voeg de ThBrd-repository toe aan je appstore. [Open de appstore met de repository](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2Fthbrd%2FThBrd-Envoy-MQTT)
2. Zoek in **Instellingen → Apps → Appstore** naar **ThBrd - Envoy - MQTT** en installeer de app.
3. Vul onder **Configuratie** de gegevens van je gateway en MQTT-broker in. Sla op en start de app.

## Configuratie

| Instelling | Gebruik |
| --- | --- |
| `ENVOY_HOST` | Het lokale IP-adres of de hostnaam van je IQ Gateway. |
| `ENVOY_ENDPOINT` | Kies `/production.json` (standaard) of `/ivp/meters/readings` bij firmware D8 en `BATTERY_INSTALLED` uit. |
| `ENVOY_USE_HTTPS` | Zet aan om `/info` direct via HTTPS op te vragen. Als de optie uitstaat, probeert de app eerst HTTP en schakelt bij een fout over op HTTPS. Beide D8-uitleesroutes gebruiken HTTPS. |
| `MQTT_HOST` | Het adres van je MQTT-broker. |
| `MQTT_PORT` | De poort van je MQTT-broker. Standaard `1883`. |
| `MQTT_USER` en `MQTT_PASSWORD` | De inloggegevens van je MQTT-broker. |
| `MQTT_TOPIC` | Het topic voor de volledige JSON. Standaard `/envoy/json`. |
| `BATTERY_INSTALLED` | Zet aan voor livegegevens van je Enphase-batterij. |
| `USE_FREEDS` | Schakelt `Inverter/GridWatts` in voor de D7-meterroute en de batterijroute. Bij beide D8-keuzes met de batterijoptie uit wordt dit topic gepubliceerd zodra er een geldige wattwaarde is. |
| `POLL_INTERVAL` | Optionele pauze na een geslaagde uitlezing. Standaard en minimaal 15 seconden voor `/production.json` en 0,6 seconde voor meterstanden en livegegevens. |
| `RETRY_DELAY` | Optionele pauze bij een mislukte uitlezing. Voor `/production.json` wacht de app bij opeenvolgende fouten 15, 30, 60 en daarna 120 seconden. Langere ingestelde pauzes blijven gelden. Een geldige meting herstelt het normale interval. De leestime-out is 15 seconden. |

Sla een wijziging van `ENVOY_ENDPOINT` op en herstart de app. Je kunt via dezelfde keuzelijst terug naar `/production.json`. De gekozen D8-route verschijnt in het logboek.

### Aanmelden bij Enphase

Voor D7 en D8 vraagt de app automatisch een toegangstoken aan met `ENVOY_USER` en `ENVOY_USER_PASS`. De app probeert eerst Entrez en daarna Enlighten. De lokale Envoy controleert het token. De app hergebruikt de sessie en start vijf minuten voor de vervaldatum met vernieuwen. Bij een storing blijft de app de huidige sessie gebruiken zolang de gateway die accepteert. Na 60 seconden volgt een nieuwe poging. Een handmatig ingesteld token heeft voorrang en wordt niet automatisch vernieuwd.

Als de automatische aanmelding faalt, bijvoorbeeld door tweestapsverificatie, kun je een token aanmaken voor jouw systeem en gateway. [Open het Enphase-tokenportaal](https://entrez.enphaseenergy.com)

Kies in het portaal **Create access token**. Toon daarna de optionele instellingen in de app, plak het token in `ENVOY_ACCESS_TOKEN` en herstart. Laat deze instelling leeg om de automatische aanmelding te gebruiken.

## MQTT-uitvoer op D8

In de voorbeelden is `MQTT_TOPIC` ingesteld op `/envoy/json`. De app publiceert de volledige JSON die de gateway teruggeeft.

### `/production.json`

Voorbeeldbericht op `/envoy/json`

```json
{"production":[{"wNow":1200}],"consumption":[{"wNow":350}]}
```

In dit voorbeeld komt `350` op `Inverter/GridWatts`. De app gebruikt `consumption[0].wNow` als die waarde beschikbaar is. Anders gebruikt hij `production[0].wNow`.

### `/ivp/meters/readings`

Voorbeeldbericht op `/envoy/json`

```json
[{"activePower":1200},{"activePower":-175.4}]
```

In dit voorbeeld komt `-175` op `Inverter/GridWatts`. De app gebruikt de afgeronde `activePower` van het tweede meterrecord. Bij een ontbrekende of ongeldige wattwaarde verschijnt alleen het JSON-bericht.

De productie-JSON is een object en de meter-JSON is een lijst. Pas bij het wisselen van route eventuele sensortemplates en Node-RED-flows aan die `wNow` of `activePower` uitlezen.

## Andere uitleesroutes

| Instelling of firmware | Uitleesroute |
| --- | --- |
| D7 of D8 met `BATTERY_INSTALLED` aan | `/ivp/livedata/status` |
| D7 met `BATTERY_INSTALLED` uit | `/ivp/meters/readings` |
| D5 of R5 | `/stream/meter` |

## Zelfstandig draaien

Gebruik `data/options.json` als voorbeeld voor een losse installatie. Je kunt de instellingen ook als omgevingsvariabelen meegeven. Die krijgen voorrang op het JSON-bestand.

```bash
python3 -m pip install -r requirements.txt
python3 envoy_to_mqtt_json.py
```

Je kunt ook een container bouwen met `Dockerfile.standalone`. Koppel je configuratiemap aan `/app/data` om het optiebestand en de tokencache beschikbaar te houden.
