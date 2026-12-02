#!/usr/bin/python3
# 
# This version reads json from Envoy then publishes the json to mqtt broker
#
# Version 1.0 1st September 2021 - Initial release
# Version 1.1 7th November 2021 - Include date/time to output for checking 
# Version 1.2 6th April 2022 - tidy up some comments
# Version 1.3 7th April 2022 - converted to work as a Home Assistant Addon
# 
#Version 1.4 17th July 2023 - converted to work with V7 firmware by https://github.com/helderfmf
#
# Ian Mills
# vk2him@gmail.com
#


import json
import urllib3
import requests
from requests.auth import HTTPDigestAuth
import threading
import pprint
from datetime import datetime
import time
import xml.etree.ElementTree as ET
#disable warnings of self signed certificate https
urllib3.disable_warnings()
import paho.mqtt.client as mqtt

pp = pprint.PrettyPrinter()
import xml.etree.ElementTree as ET
import hashlib
import math
import os
from pathlib import Path
session = requests.Session()


# Settings come from environment variables, then data/options.json (optional).
options_file = os.environ.get("OPTIONS_FILE", "data/options.json")
if os.path.exists(options_file):
    with open(options_file, "r") as f:
        option_dict = json.load(f)
else:
    option_dict = {}


def get_option(key, default=None):
    return os.environ.get(key, option_dict.get(key, default))


def get_bool_option(key, default=False):
    value = get_option(key, default)
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() == "true"

def get_float_option(key, default):
    value = get_option(key, default)
    try:
        return float(value)
    except (TypeError, ValueError):
        print(f'Invalid value for {key}: using default {default}')
        return float(default)
##

now = datetime.now()
dt_string = now.strftime("%d/%m/%Y %H:%M:%S")
#print ("date =", dt_string)

#
##### Settings Start here
#
# I use the Home Assistant Mosquito broker add-on but you can use an external one if needed
# python

MQTT_HOST = get_option("MQTT_HOST")  # Note - if issues connecting, use FQDN for broker IP instead of hassio.local
MQTT_PORT = int(get_option("MQTT_PORT", 1883))
MQTT_TOPIC = get_option("MQTT_TOPIC", "/envoy/json")  # Use the same topic in your MQTT sensors.
MQTT_USER = get_option("MQTT_USER")     # As described in the Documentation for the HA Mosquito broker add-on, the MQTT user/password are the user setup for mqtt
MQTT_PASSWORD = get_option("MQTT_PASSWORD")    # If you use an external broker, use those details instead
ENVOY_HOST = get_option("ENVOY_HOST", "envoy.local")  # ** Enter envoy-s IP. Note - use FQDN and not envoy.local if issues connecting
PRODUCTION_ENDPOINT = "/production.json"
METER_READINGS_ENDPOINT = "/ivp/meters/readings"
ENVOY_ENDPOINT = get_option("ENVOY_ENDPOINT", PRODUCTION_ENDPOINT)
ENVOY_USE_HTTPS= get_bool_option("ENVOY_USE_HTTPS")
ENVOY_USER= get_option("ENVOY_USER")
ENVOY_USER_PASS= get_option("ENVOY_USER_PASS")
ENVOY_ACCESS_TOKEN = (get_option("ENVOY_ACCESS_TOKEN") or "").strip()
USE_FREEDS= get_bool_option("USE_FREEDS")
BATTERY_INSTALLED= get_bool_option("BATTERY_INSTALLED")
DEBUG= get_bool_option("DEBUG")
MQTT_TOPIC_FREEDS = "Inverter/GridWatts"
RETRY_DELAY = get_float_option("RETRY_DELAY", 0)
####  End Settings - no changes after this line

#Password generator
userName = b'installer'
DEFAULT_REALM = b'enphaseenergy.com'
gSerialNumber = None
TOKEN_FILE = Path("data/token.txt")
####  End Settings - no changes after this line

#json validator
def is_json_valid(json_data):
    if isinstance(json_data, bytes):
        json_data = json_data.decode('utf-8', errors='replace')
    try:
        json.loads(json_data)
    except ValueError as e:
        return False
    return True

def read_envoy_info():
    schemes = ("https",) if ENVOY_USE_HTTPS else ("http", "https")
    for scheme in schemes:
        url = f"{scheme}://{ENVOY_HOST}/info"
        try:
            response = session.get(url, timeout=5, verify=False)
            response.raise_for_status()
            info = ET.fromstring(response.content)
        except (requests.RequestException, ET.ParseError) as error:
            print(dt_string, f"Unable to read {url}: {error}")
            continue

        serial = (info.findtext(".//sn") or "").strip()
        firmware = (info.findtext(".//software") or "").strip()
        if serial and firmware:
            print(dt_string, f"Read Envoy information via {scheme.upper()}")
            return serial, firmware
        print(dt_string, f"The response from {url} has no serial number or firmware version.")

    raise SystemExit("Could not read Envoy information. Check ENVOY_HOST and HTTPS settings.")


serialNumber, firmware_version = read_envoy_info()
if firmware_version.startswith(("R5.", "D5.")):
    envoy_version = 5
elif firmware_version.startswith("D7."):
    envoy_version = 7
elif firmware_version.startswith("D8."):
    envoy_version = 8
else:
    raise SystemExit(f"Unsupported Envoy firmware version: {firmware_version}")
print(dt_string, f"Detected Envoy firmware {firmware_version}")

if USE_FREEDS or (envoy_version == 8 and not BATTERY_INSTALLED):
    print(dt_string, "Publishing power readings to:", MQTT_TOPIC_FREEDS)


class EnvoyAuthError(RuntimeError):
    """An Enphase account or local access token could not be used."""


def request_enphase_token():
    if not ENVOY_USER or not ENVOY_USER_PASS:
        raise EnvoyAuthError("Set ENVOY_USER and ENVOY_USER_PASS or provide ENVOY_ACCESS_TOKEN.")

    print(dt_string, "Requesting a new Enphase access token")
    try:
        login = requests.post(
            "https://enlighten.enphaseenergy.com/login/login.json?",
            data={"user[email]": ENVOY_USER, "user[password]": ENVOY_USER_PASS},
            timeout=15,
        )
    except requests.RequestException:
        raise EnvoyAuthError("Could not reach Enphase Enlighten. Check internet access.") from None

    if login.status_code != 200:
        raise EnvoyAuthError(
            f"Enphase sign-in failed (HTTP {login.status_code}). "
            "Check your Enphase credentials or supply ENVOY_ACCESS_TOKEN."
        )

    try:
        login_data = login.json()
    except ValueError:
        login_data = None
    session_id = login_data.get("session_id") if isinstance(login_data, dict) else None
    if not session_id:
        raise EnvoyAuthError(
            "Enphase sign-in did not return a session ID. "
            "If your account uses two-step verification, supply ENVOY_ACCESS_TOKEN."
        )

    try:
        response = requests.post(
            "https://entrez.enphaseenergy.com/tokens",
            json={"session_id": session_id, "serial_num": serialNumber, "username": ENVOY_USER},
            timeout=15,
        )
    except requests.RequestException:
        raise EnvoyAuthError("Could not reach the Enphase token service.") from None

    if response.status_code != 200:
        raise EnvoyAuthError(
            f"Enphase token request failed (HTTP {response.status_code}). "
            "Check that your Enphase account has access to this gateway or supply ENVOY_ACCESS_TOKEN."
        )

    token = response.text.strip()
    parts = token.split(".")
    if len(parts) != 3 or not all(parts) or any(character.isspace() for character in token):
        raise EnvoyAuthError("Enphase returned an invalid access token. Supply ENVOY_ACCESS_TOKEN.")

    try:
        TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
        TOKEN_FILE.write_text(token, encoding="utf-8")
    except OSError:
        print(dt_string, "Could not cache the Enphase access token. It will be requested again at restart.")
    print(dt_string, "Enphase access token received")
    return token


def get_authenticated_envoy(url):
    global ENVOY_TOKEN
    headers = {"Authorization": f"Bearer {ENVOY_TOKEN}"}
    response = session.get(url, timeout=5, verify=False, headers=headers)

    if response.status_code == 401 and not ENVOY_ACCESS_TOKEN:
        ENVOY_TOKEN = request_enphase_token()
        headers = {"Authorization": f"Bearer {ENVOY_TOKEN}"}
        response = session.get(url, timeout=5, verify=False, headers=headers)

    if response.status_code in (401, 403):
        raise EnvoyAuthError(
            f"The Envoy rejected the access token (HTTP {response.status_code}). "
            "Check that the token is valid for this gateway and update ENVOY_ACCESS_TOKEN if needed."
        )
    return response, headers


if envoy_version != 5:
    if ENVOY_ACCESS_TOKEN:
        ENVOY_TOKEN = ENVOY_ACCESS_TOKEN
        print(dt_string, "Using the manually configured Enphase access token")
    else:
        try:
            ENVOY_TOKEN = TOKEN_FILE.read_text(encoding="utf-8").strip() if TOKEN_FILE.exists() else ""
        except (OSError, UnicodeError):
            ENVOY_TOKEN = ""
            print(dt_string, "Could not read the cached Enphase access token")

        if ENVOY_TOKEN:
            print(dt_string, "Using the cached Enphase access token")
        else:
            try:
                ENVOY_TOKEN = request_enphase_token()
            except EnvoyAuthError as error:
                raise SystemExit(str(error)) from None

# The callback for when the client receives a CONNACK response from the server.
    # Subscribing after on_connect() means that if the connection is lost
    # the subscription will be renewed when reconnecting.
    #The parameter rc is an integer giving the return code:
    #0: Success
    #1: Refused – unacceptable protocol version
    #2: Refused – identifier rejected
    #3: Refused – server unavailable
    #4: Refused – bad user name or password (MQTT v3.1 broker only)
    #5: Refused – not authorised (MQTT v3.1 broker only

def on_connect(client, userdata, flags, rc):
    """
    Handle connections (or failures) to the broker.
    This is called after the client has received a CONNACK message
    from the broker in response to calling connect().
    The parameter rc is an integer giving the return code:
    0: Success
    1: Refused . unacceptable protocol version
    2: Refused . identifier rejected
    3: Refused . server unavailable
    4: Refused . bad user name or password (MQTT v3.1 broker only)
    5: Refused . not authorised (MQTT v3.1 broker only)
    """
    if rc == 0:
        print(dt_string,"Connected to %s:%s" % (MQTT_HOST, MQTT_PORT))
        # Subscribe to our incoming topic
        client.subscribe(MQTT_TOPIC)
        print(dt_string,'Subscribed to MQTT_TOPIC:', "{0}".format(MQTT_TOPIC))
    elif rc == 1:
        print(dt_string," Connection refused - unacceptable protocol version")
    elif rc == 2:
        print(dt_string," Connection refused - identifier rejected")
    elif rc == 3:
        print(dt_string," Connection refused - server unavailable")
    elif rc == 4:
        print(dt_string," Connection refused - bad user name or password")
    elif rc == 5:
        print(dt_string," Connection refused - not authorised")
    else:
        print(dt_string," Connection failed - result code %d" % (rc))

def on_publish(client, userdata, mid) :
    print("mid: {0}".format(str(mid)))

def on_disconnect(client, userdata, rc) :
    print("Disconnect returned:")
    print("client: {0}".format(str(client)))
    print("userdata: {0}".format(str(userdata)))
    print("result: {0}".format(str(rc)))

def on_log(client, userdata, level, buf) :
    print("{0}".format(buf))

client               = mqtt.Client()
client.on_connect    = on_connect
#client.on_publish    = on_publish
client.on_disconnect = on_disconnect
# Uncomment to enable debug messages
#client.on_log       = on_log
client.username_pw_set(MQTT_USER, MQTT_PASSWORD)
if DEBUG: print(dt_string, 'Will wait for mqtt connect')
client.connect(MQTT_HOST,int(MQTT_PORT), 30)
if DEBUG: print(dt_string, 'Finished waiting for mqtt connect')
client.loop_start()

## Generation of Envoy password based on serial number, copy from https://github.com/sarnau/EnphaseEnergy/passwordCalc.py
## Credits to Markus Fritze https://github.com/sarnau/EnphaseEnergy
def emupwGetPasswdForSn(serialNumber, userName, realm):
    if serialNumber == None or userName == None:
        return None
    if realm == None:
        realm = DEFAULT_REALM
    return hashlib.md5(b'[e]' + userName + b'@' + realm + b'#' + serialNumber + b' EnPhAsE eNeRgY ').hexdigest()

def emupwGetPasswd(userName,realm):
    global gSerialNumber
    if gSerialNumber:
        return emupwGetPasswdForSn(gSerialNumber, userName, realm);
    return None;

def emupwGetPublicPasswd(serialNumber, userName, realm, expiryTimestamp=0):
    if expiryTimestamp==0:
        expiryTimestamp = int(time.time());
    return hashlib.md5(userName + b'@' + realm + b'#' + serialNumber + b'%d' % expiryTimestamp).hexdigest()

def emupwGetMobilePasswd(serialNumber,userName,realm=None):
    global gSerialNumber
    gSerialNumber = serialNumber
    digest = emupwGetPasswdForSn(serialNumber,userName,realm)
    countZero = digest.count('0')
    countOne = digest.count('1')
    password = ''
    for cc in digest[::-1][:8]:
        if countZero == 3 or countZero == 6 or countZero == 9:
            countZero = countZero -1
        if countZero > 20:
            countZero = 20
        if countZero < 0:
            countZero = 0
        if countOne == 9 or countOne == 15:
            countOne = countOne -1
        if countOne > 26:
            countOne = 26
        if countOne < 0:
            countOne = 0
        if cc == '0':
            password += chr(ord('f') + countZero)
            countZero = countZero - 1
        elif cc == '1':
            password += chr(ord('@') + countOne)
            countOne = countOne -1
        else:
            password += cc
    return password

def rounded_watts(value):
    if type(value) is int or (type(value) is float and math.isfinite(value)):
        return round(value)
    return None


def production_json_watts(readings):
    if not isinstance(readings, dict):
        return None

    for measurement in ("consumption", "production"):
        entries = readings.get(measurement)
        if not isinstance(entries, list) or not entries or not isinstance(entries[0], dict):
            continue
        watts = rounded_watts(entries[0].get("wNow"))
        if watts is not None:
            return watts
    return None


def scrape_stream_production():
    poll_interval = get_float_option("POLL_INTERVAL", 1)
    url = f"https://{ENVOY_HOST}{PRODUCTION_ENDPOINT}"
    while True:
        delay = RETRY_DELAY
        try:
            response, _ = get_authenticated_envoy(url)
            if response.status_code != 200:
                print(dt_string, f"Envoy /production.json returned HTTP {response.status_code}")
            else:
                readings = response.json()
                client.publish(topic=MQTT_TOPIC, payload=json.dumps(readings), qos=0)
                watts = production_json_watts(readings)
                if watts is not None:
                    client.publish(topic=MQTT_TOPIC_FREEDS, payload=json.dumps(watts), qos=0)
                elif DEBUG:
                    print(dt_string, "No valid consumption or production wNow in /production.json")
                delay = poll_interval
        except EnvoyAuthError as error:
            print(dt_string, str(error))
            delay = max(RETRY_DELAY, 30)
        except ValueError:
            print(dt_string, "Invalid JSON response from /production.json")
        except requests.RequestException as error:
            print(dt_string, f"Could not read /production.json: {error}")
        time.sleep(delay)

def scrape_stream_livedata():
    poll_interval = get_float_option("POLL_INTERVAL", 0.6)
    activate_json={"enable": 1}
    while True:
        delay = RETRY_DELAY  # default for errors, set to poll_interval on success
        try:
            url = 'https://%s/ivp/livedata/status' % ENVOY_HOST 
            stream, headers = get_authenticated_envoy(url)
            if stream.status_code != 200:
                print(dt_string,'Failed connect to Envoy got ', stream)
            elif is_json_valid(stream.content):
                if stream.json()['connection']['sc_stream'] == 'disabled':
                    url_activate='https://%s/ivp/livedata/stream' % ENVOY_HOST
                    print(dt_string, 'Stream is not active, trying to enable')
                    response_activate=session.post(url_activate, verify=False, headers=headers, json=activate_json)
                    if is_json_valid(response_activate.content):
                        if response_activate.json()['sc_stream']=='enabled':
                            print(dt_string, 'Success, stream is active now')
                            delay = poll_interval  # not an error, give the Envoy a moment for fresh data
                        else:
                            print(dt_string, 'Failed to activate stream ', response_activate.content)
                    else:
                        print(dt_string, 'Invalid Json Response:', response_activate.content)
                else:
                    json_string = json.dumps(stream.json())
                    #print(dt_string, 'Json Response:', json_string)
                    client.publish(topic= MQTT_TOPIC , payload= json_string, qos=0 )
                    if USE_FREEDS: 
                        json_string_freeds = json.dumps(round(stream.json()["meters"]["grid"]["agg_p_mw"]*0.001))
                        client.publish(topic= MQTT_TOPIC_FREEDS , payload= json_string_freeds, qos=0 )
                    delay = poll_interval
            elif not is_json_valid(stream.content):
                print(dt_string, 'Invalid Json Response:', stream.content)

        except EnvoyAuthError as error:
            print(dt_string, str(error))
            delay = max(RETRY_DELAY, 30)
        except requests.RequestException as e:
            print(dt_string, ' Exception fetching stream data: %s' % e)
        time.sleep(delay)

def scrape_stream_meters():
    poll_interval = get_float_option("POLL_INTERVAL", 0.6)
    url = f"https://{ENVOY_HOST}{METER_READINGS_ENDPOINT}"
    publish_watts = USE_FREEDS or envoy_version == 8
    while True:
        delay = RETRY_DELAY  # default for errors, set to poll_interval on success
        try:
            if DEBUG: print(dt_string, 'Url:', url)
            stream, _ = get_authenticated_envoy(url)
            if DEBUG: print(dt_string, 'stream:', stream.content)
            if stream.status_code != 200:
                print(dt_string,'Failed connect to Envoy got ', stream)
                if DEBUG: print(dt_string, 'stream after != 200:', stream.content)
            else:
                if is_json_valid(stream.content):
                    readings = stream.json()
                    if DEBUG: print(dt_string, 'Json Response:', readings)
                    client.publish(topic=MQTT_TOPIC, payload=json.dumps(readings), qos=0)
                    if publish_watts and isinstance(readings, list) and len(readings) > 1:
                        grid_meter = readings[1]
                        watts = rounded_watts(grid_meter.get("activePower")) if isinstance(grid_meter, dict) else None
                        if watts is not None:
                            client.publish(topic=MQTT_TOPIC_FREEDS, payload=json.dumps(watts), qos=0)
                    delay = poll_interval
                else:
                    print(dt_string, 'Invalid Json Response:', stream.content)
        except EnvoyAuthError as error:
            print(dt_string, str(error))
            delay = max(RETRY_DELAY, 30)
        except requests.RequestException as e:
            print(dt_string, ' Exception fetching stream data: %s' % e)
        time.sleep(delay)

def scrape_stream():
    serial = serialNumber.encode("utf-8")
    ENVOY_PASSWORD=emupwGetMobilePasswd(serial, userName)
    auth = HTTPDigestAuth(userName.decode(), ENVOY_PASSWORD)
    marker = b'data: '
    while True:
        try:
            if ENVOY_USE_HTTPS:
                url = 'https://%s/stream/meter' % ENVOY_HOST
            else:
                url = 'http://%s/stream/meter' % ENVOY_HOST
            if DEBUG: print(dt_string, 'Url:', url)
            # Long-lived stream, reconnects are rare, so a shared session gives almost no benefit here. It is used anyway for consistency.
            stream = session.get(url, auth=auth, stream=True, timeout=5)
#            if DEBUG: print(dt_string, 'stream:', stream.content)
            for line in stream.iter_lines():
#                if DEBUG: print(dt_string, 'Line:', line)
                if line.startswith(marker):
                    if DEBUG: print(dt_string, 'Line marker:', line)
                    data = json.loads(line.replace(marker, b''))
#                    if DEBUG: print(dt_string, 'Data:', data)
                    json_string = json.dumps(data)                                   
                    client.publish(topic= MQTT_TOPIC , payload= json_string, qos=0 )
        except requests.exceptions.RequestException as e:
            print(dt_string, ' Exception fetching stream data: %s' % e)
            time.sleep(RETRY_DELAY)

def main():
    if envoy_version == 5:
        stream_target = scrape_stream
    elif BATTERY_INSTALLED:
        stream_target = scrape_stream_livedata
    elif envoy_version == 8:
        if ENVOY_ENDPOINT == PRODUCTION_ENDPOINT:
            stream_target = scrape_stream_production
        elif ENVOY_ENDPOINT == METER_READINGS_ENDPOINT:
            stream_target = scrape_stream_meters
        else:
            raise SystemExit(f"Select {PRODUCTION_ENDPOINT} or {METER_READINGS_ENDPOINT} in ENVOY_ENDPOINT.")
        print(dt_string, f"Reading D8 data from {ENVOY_ENDPOINT}")
    elif envoy_version == 7:
        stream_target = scrape_stream_meters
    else:
        print(dt_string,'Don''t know what version to use, will not start')
        return

    threading.Thread(target=stream_target).start()

if __name__ == '__main__':
    main()
