v1.0.30 16 december 2026

- De app wacht na elke uitlezing van /production.json minimaal 15 seconden en geeft de Envoy 15 seconden om te antwoorden.
- Na fouten loopt de pauze op tot twee minuten. Een geldige meting herstelt het normale interval.

v1.0.29 16 december 2026

- Automatische aanmelding via Entrez met Enlighten als tweede route.
- De app vernieuwt het token vijf minuten voor afloop op de achtergrond. Bij storingen probeert hij het na 60 seconden opnieuw en blijft de bestaande sessie beschikbaar.
- De Envoy controleert een nieuw token voordat de app het opslaat. Actuele tijdstempels en directe loguitvoer.

v1.0.28 2 december 2026

- De app en de appstore-repository heten ThBrd - Envoy - MQTT.
- Op D8 met de batterijoptie uit kies je via `ENVOY_ENDPOINT` tussen `/production.json` (standaard) en `/ivp/meters/readings`.
- De meterroute stuurt de volledige JSON naar `/envoy/json` en een geldige `activePower` van de tweede meter naar `Inverter/GridWatts`.
- De Nederlandstalige README beschrijft de installatie, aanmelding, padkeuze en MQTT-uitvoer.

v1.0.27 2 december 2026

- Bijgewerkt naar vk2him 1.0.25, met hergebruik van HTTPS-verbindingen en een instelbaar uitleesinterval.
- Op D8 met de batterijoptie uit leest de app `/production.json` via HTTPS. De volledige JSON gaat naar `/envoy/json`. `Inverter/GridWatts` krijgt `consumption[0].wNow` of `production[0].wNow` als de verbruikswaarde ontbreekt.
- De opstartcontrole probeert HTTPS als HTTP faalt. `ENVOY_ACCESS_TOKEN` biedt een alternatief voor automatische tokenaanvraag en aanmeldfouten tonen alleen de foutfase en statuscode.

 v1.0.26.2 Check voor consumption of production toegevoegd. 

 v1.0.26 Bugfix target toegevoegd

 v1.0.24 Bugfix
 
 v1.0.22 Consumtion changed to production

v1.0.21 Own Fork active power changed to wnow

v1.0.20 Own Fork

v1.0.18 20th Sept 2024 - Better handling for Batteries allowing it to be optional 

v1.0.15 19th Sept 2024 - Added Version 8 battery support with thanks to https://github.com/Underlyingglitch

v1.0.14 28th July - add debug code. ONLY ENABLE FOR TESTING !!!!!!

v1.0.12 23rd July - cater for R5 Envoy

v1.0.11 20th July 2023 Cache the token in a file, only generating a new one if the cached one is not avaliable or expired.

Firmware 5 and 7 compatible thanks to helderfmf

** Note - you must now configure your Envoy username and password to obtain token for Firmware 7

Auto find which firmware is installed in Envoy.

Auto generate token for firmware 7.

Auto generate password for firmware 5.

MQTT_TOPIC configurable.

MQTT_TOPIC_FREEDS configurable Optionally.

Get values with 1s interval for FW 7.

v1.0.7      - 22nd December 2022 - Updated Documentation for new mqtt integration method in configuration.yaml

Auto generate password for firmware 5.

v1.0.4      - 10th April 2022 - Added delay in start

v1.0.3      - 8th April 2022 - Added Mqtt Port to Configuration

v1.0.2      - 8th April 2022 - Update Documentation

v1.0.1      - 7th April 2022 - Initial release
