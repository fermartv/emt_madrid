# EMT Madrid integration for Home Assistant

Follow the buses and the public bikes of Madrid from Home Assistant:

- **Bus arrivals**: minutes until the next two buses of each line at your stops.
- **Service alerts**: detours, moved stops and other alerts of your lines, with an event for each new one to use in your automations.
- **BiciMAD**: available bikes and free docks at your stations.
- **Map**: your stops, your stations and the next buses on their way.
- **Actions**: arrivals of any stop and alerts of any line, for your scripts and automations.

Everything is configured from the UI, and you can find your stops by their number, on a map or near you.

Thanks to [EMT Madrid MobilityLabs](https://mobilitylabs.emtmadrid.es/) for providing the data and [documentation](https://apidocs.emtmadrid.es/).

![Bus stop with the sensors of its lines and its service alerts](example.png)

## Prerequisites

To use the EMT Mobilitylabs API you need to register in their [website](https://mobilitylabs.emtmadrid.es/). You have to provide a valid email account and a password that will be used to configure the integration, and a valid phone number. You will receive a confirmation email to activate your account and an SMS with a verification code. It will not work until you have completed all the steps.

It requires Home Assistant 2026.3 or later.

## Installation

### Marketplace installation

The Marketplace is included in Home Assistant 2026.11 and later. In earlier versions, search for "EMT Madrid" in [HACS](https://hacs.xyz/) if you have it, or follow the [manual installation](#manual-installation).

1. Go to **Settings > Marketplace**. Only administrators can see it.
2. Search for "EMT Madrid" and open its page.
3. Select **Install**. Check the version and select **Install** again. If it asks you to connect your GitHub account, follow the steps on the screen.
4. If Home Assistant asks you to restart, do it.

You can also open its page directly with this button:

[![Open your Home Assistant instance and open this repository in the Marketplace.](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=fermartv&repository=emt_madrid&category=integration)

### Manual installation

1. Using the tool of choice open the directory for your HA configuration (where you find `configuration.yaml`).
2. If you do not have a `custom_components` directory there, you need to create it.
3. In the `custom_components` directory create a new directory called `emt_madrid`.
4. Download _all_ the files from the `custom_components/emt_madrid/` directory in this repository.
5. Place the files you downloaded in the new directory you created.
6. Restart Home Assistant

## Configuration

Everything is configured from the Home Assistant UI:

[![Open your Home Assistant instance and start setting up a new integration.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=emt_madrid)

1. Go to **Settings > Devices & services > Add integration**, search for "EMT Madrid" and enter your MobilityLabs email and password.
2. In the page of the integration, press **Add stop** and choose how to [find the stop](#finding-a-stop-or-a-station). Then choose the lines you want to follow. If you do not select any, you will have a sensor for every line of the stop.

![How to add a bus stop by its number](example_add_stop.gif)

For a BiciMAD station, press **Add BiciMAD station** and [find it](#finding-a-stop-or-a-station) in the same way.

Repeat these steps for each stop or station. Turn on **Show on the map** if you want to see the stop or the station on the [map](#map), and **Show its buses on the map** to see the buses that are coming to a stop.

You can change the lines and the map options later with **Configure stop** in the menu of the stop, or **Configure station** in the one of the station. If you change your MobilityLabs password, Home Assistant will ask you for the new one.

Every account is called "EMT Madrid", because Home Assistant writes that name in its log and your email should not be there. If you add several accounts, use **Rename** in the menu of each one to tell them apart.

### Finding a stop or a station

| Option | Use it when |
|---|---|
| **I know the stop number** | You have the number written on the bus stop sign. |
| **I know the number or the name** | You want to search the list of BiciMAD stations. |
| **Search on the map** | You want to move a marker to any point. |
| **Near my location** | You are close to the stop or the station. |
| **Near a place saved in Home Assistant** | You want what is around your home, your work or any other zone. |

The last three show the stops or the stations within the radius you choose, between 100 and 1,000 metres (300 by default), the closest first. The stops come with their lines, destinations and address, and the stations with their address. The ones you have already added are not in the list.

**Near my location** uses the last location that Home Assistant has for you, not the one of the browser. Your user must be linked to a person in **Settings > People**, with a device that reports its location, such as a phone with the Home Assistant app.

### Updating from version 2 (YAML)

Version 3 imports the `platform: emt_madrid` blocks of your `configuration.yaml` the first time it starts. Your sensors keep their entity ID, history, name and icon.

If you come from 2.0.x and follow the same line at two stops with the same name, one of the entity IDs ends in `_2`. Check that each one is still the stop you expect, because 2.0.x did not save which was which.

1. Make a backup.
2. Update the integration and restart Home Assistant.
3. Check in **Settings > Devices & services** that all your stops are there.
4. Delete the `platform: emt_madrid` blocks from your YAML and restart. Until you do it, the stops you delete from the UI will come back at every restart.

If you want to go back to version 2 you will need the YAML blocks, so keep a copy for a while.

## Sensors

### Bus lines

Each stop is a device, with a sensor for each line. The data is updated every minute, with a single request for all the lines of a stop.

#### State

| Attribute | Type | Description |
|-----------|------|-------------|
| state | int | Arrival time in minutes for the next bus. Shows "unknown" when there are no more buses coming, 45 when the arrival time is over 45 minutes, and "unavailable" when EMT does not answer. |

#### Attributes

<img src="example_attributes.png" alt="Attributes of the sensor of a line" width="400">

| Attribute | Type | Description |
|-----------|------|-------------|
| next_bus | int | Arrival time in minutes for the second bus. Empty when there are no more buses coming and 45 when the arrival time is over 45 minutes. |
| stop_id | int | Bus stop number. |
| stop_name | string | Bus stop name from EMT. |
| stop_address | string | Bus stop address from EMT. |
| line | string | Bus line. |
| destination | string | Bus line last stop. |
| origin | string | Bus line first stop. |
| start_time | string | Time at which the first bus leaves the first stop. |
| end_time | string | Time at which the last bus leaves the first stop. |
| max_frequency | int | Maximum minutes between buses. |
| min_frequency | int | Minimum minutes between buses. |
| bus_latitude | float | Latitude of the next bus. |
| bus_longitude | float | Longitude of the next bus. |
| bus_id | int | ID of the next bus. |
| bus_distance | int | Distance (in metres) from the next bus to the stop. |
| bus_estimate_seconds | int | Estimated arrival time in seconds for the next bus. Empty when the arrival time is over 45 minutes. |

Some days EMT does not publish the schedule of a stop. In that case `start_time`, `end_time`, `max_frequency` and `min_frequency` are empty.

### Service alerts

Each stop has a sensor with the number of active alerts (detours, moved stops...) that affect the lines you follow. It is updated every 30 minutes. The alerts that have not started yet are not included.

The attribute `incidents` is a list with the `incident_id`, `title`, `lines`, `cause`, `effect`, `start`, `end` and `url` of each alert. It is not saved in the history. The complete text of the alerts is available with the action [`emt_madrid.get_incidents`](#action-get-the-service-alerts).

EMT publishes the alerts by line, not by stop, so an alert can be about another part of the route.

This card shows the alerts of a stop. Replace the entity ID with yours:

```yaml
type: markdown
content: |
  {% for incident in state_attr('sensor.cibeles_casa_de_america_service_alerts', 'incidents') or [] %}
  - **{{ incident.lines | join(', ') }}**: [{{ incident.title }}]({{ incident.url }})
  {% else %}
  There are no alerts.
  {% endfor %}
```

#### New alerts

Each stop also has an `event` entity that announces each new alert once, with the same details as attributes: `incident_id`, `title`, `lines`, `cause`, `effect`, `start`, `end` and `url`. Its state is the time of the last one.

- The alerts that are already active when you add your first stop are not announced, and neither are the old alerts of the stops or lines you add later.
- The alerts published while Home Assistant was stopped are announced when it starts.
- An alert planned for another day is announced when it starts.

This automation notifies you of each new alert. Replace the entity ID with yours, and keep `mode: queued` because several alerts can arrive at the same time:

```yaml
automation:
  - alias: "New alert at my stop"
    mode: queued
    triggers:
      - trigger: state
        entity_id: event.cibeles_casa_de_america_new_service_alert
        not_from: "unavailable"
        not_to: ["unavailable", "unknown"]
    actions:
      - action: notify.notify
        data:
          title: "EMT: lines {{ trigger.to_state.attributes.lines | join(', ') }}"
          message: "{{ trigger.to_state.attributes.title }} {{ trigger.to_state.attributes.url or '' }}"
```

### Map

The stops and the BiciMAD stations with **Show on the map** turned on have one more sensor, with their name. Its state is the address, and its attributes `latitude` and `longitude` place it on the **Map** panel and on the [map cards](https://www.home-assistant.io/dashboards/map/) you add it to.

The option is off by default, also for the stops and stations you already had. If EMT does not publish the position, the sensor is not created.

![Bus stop and the next buses of its lines on the map](example_map.png)

The stops with **Show its buses on the map** turned on have a `device_tracker` for each line you follow, with the position of its next bus. Its marker is the number of the line. It is also off by default, and it does not make additional requests. It has the attributes `line`, `destination` and `bus_id`.

The tracker follows the next bus of the line, not a specific vehicle: when a bus passes by the stop, the marker jumps to the following one. It is not on the map when there are no more buses coming, when EMT does not know the position of the next one or when EMT does not answer.

### BiciMAD

Each station is a device with two sensors: available bikes and free docks. They are updated every 2 minutes and become unavailable when the station is out of service, so 0 bikes always means an empty station.

![BiciMAD station with its available bikes and free docks](example_bicimad.png)

### Daily limit of requests

MobilityLabs limits the daily requests of each account (20,000 at the time of writing). Each stop makes 1,440 a day, so the limit is around 13 stops. The BiciMAD stations make 720 between all of them, and the alerts 48. When it is reached, the sensors become unavailable and the integration tries again every 15 minutes.

### Second bus sensor

If you want a specific sensor for the second bus, create a [template sensor](https://www.home-assistant.io/integrations/template/) in **Settings > Devices & services > Helpers**, or in your `configuration.yaml`. Replace the entity ID with yours:

```yaml
template:
  - sensor:
      - name: "Second bus 27"
        unit_of_measurement: "min"
        device_class: duration
        state: "{{ state_attr('sensor.cibeles_casa_de_america_line_27', 'next_bus') }}"
        availability: "{{ state_attr('sensor.cibeles_casa_de_america_line_27', 'next_bus') is not none }}"
```

## Action: get the arrivals of any stop

The action `emt_madrid.get_arrivals` returns the upcoming buses of any stop, even if it is not configured. It is useful in scripts and automations, and it only makes requests when you call it.

| Field | Required | Description |
|-------|----------|-------------|
| stop_id | Yes | Bus stop number. |
| lines | No | Lines to include. By default, all of them. |
| config_entry_id | No | Account to use. Only needed if you have several. |

```yaml
script:
  next_buses:
    sequence:
      - action: emt_madrid.get_arrivals
        data:
          stop_id: 72
          lines: ["27", "5"]
        response_variable: stop
      - action: notify.notify
        data:
          message: >
            {% for bus in stop.arrivals %}
            {{ bus.line }}: {{ bus.minutes if bus.minutes is not none else "+45" }} min
            {% else %}
            No buses at {{ stop.stop_name }}
            {% endfor %}
```

The response is sorted by arrival time. `minutes` is empty when the bus is so far that EMT does not estimate its arrival, and `arrivals` is an empty list when there are no buses:

```yaml
stop_id: 72
stop_name: Cibeles-Casa de América
arrivals:
  - line: "27"
    destination: PLAZA CASTILLA
    minutes: 2
    distance: 250
```

### Example: look up any stop from your phone

This example adds a card where you type the number of a stop, press a button and see its next buses.

1. Create two helpers in **Settings > Devices & services > Helpers**: a **Number** called "Bus stop" (minimum 1, maximum 99999, step 1, shown as an input field) and a **Button** called "Check bus stop".
2. Add this to your `configuration.yaml` and restart. Replace `72` with any stop that exists: it is only used to know whether EMT is answering when your stop fails.

   ```yaml
   template:
     - triggers:
         - trigger: state
           entity_id: input_number.bus_stop
           not_from: ["unavailable", "unknown"]
         - trigger: state
           entity_id: input_button.check_bus_stop
           not_from: "unavailable"
           not_to: ["unavailable", "unknown"]
       actions:
         - variables:
             stop: null
             known_stop: null
         - action: emt_madrid.get_arrivals
           data:
             stop_id: "{{ states('input_number.bus_stop') | int }}"
           response_variable: stop
           continue_on_error: true
         - if: "{{ stop is none }}"
           then:
             - action: emt_madrid.get_arrivals
               data:
                 stop_id: 72
               response_variable: known_stop
               continue_on_error: true
       sensor:
         - name: "Bus stop lookup"
           unique_id: bus_stop_lookup
           device_class: timestamp
           state: "{{ now() }}"
           attributes:
             result: >
               {{ 'ok' if stop is not none
                  else 'stop_not_found' if known_stop is not none
                  else 'no_answer' }}
             stop_name: "{{ stop.stop_name if stop is not none else none }}"
             arrivals: "{{ stop.arrivals if stop is not none else [] }}"
   ```

3. Add this card to your dashboard:

   ```yaml
   type: vertical-stack
   cards:
     - type: entities
       entities:
         - input_number.bus_stop
         - input_button.check_bus_stop
     - type: markdown
       content: |
         {% set lookup = 'sensor.bus_stop_lookup' %}
         {% set result = state_attr(lookup, 'result') %}
         {% if result == 'stop_not_found' %}
         The stop does not exist.
         {% elif result == 'no_answer' %}
         EMT is not answering, try again.
         {% elif result == 'ok' %}
         **{{ state_attr(lookup, 'stop_name') }}** at {{ as_timestamp(states(lookup)) | timestamp_custom('%H:%M') }}
         {% if state_attr(lookup, 'arrivals') %}
         | Line | Destination | Minutes |
         |:-----|:------------|--------:|
         {% for bus in state_attr(lookup, 'arrivals') -%}
         | {{ bus.line }} | {{ bus.destination }} | {{ bus.minutes if bus.minutes is not none else '+45' }} |
         {% endfor %}
         {% else %}
         There are no upcoming buses.
         {% endif %}
         {% else %}
         Type the number of a stop.
         {% endif %}
   ```

The times are the ones of the moment you type the number. Press the button to update them.

## Action: get the service alerts

The action `emt_madrid.get_incidents` returns the alerts of any line, with their complete text. Each call makes a request.

| Field | Required | Description |
|-------|----------|-------------|
| lines | No | Lines to include. By default, all of them. |
| status | No | `active` (default), `upcoming`, `finished`, `unknown` (the dates are missing or wrong) or `all`. |
| config_entry_id | No | Account to use. Only needed if you have several. |

```yaml
script:
  upcoming_alerts:
    sequence:
      - action: emt_madrid.get_incidents
        data:
          lines: ["27", "5"]
          status: upcoming
        response_variable: alerts
      - action: notify.notify
        data:
          message: >
            {% for incident in alerts.incidents %}
            {{ incident.start | as_datetime | as_local }}: {{ incident.title }}
            {% else %}
            No upcoming alerts
            {% endfor %}
```

The response has the same details as the sensor, plus `status` and `description`. `incidents` is an empty list when there are no alerts:

```yaml
incidents:
  - incident_id: "1234"
    title: "Obras: Doctor Esquerdo, afectadas 6 líneas de EMT."
    lines: ["2", "143"]
    cause: Obras
    effect: Parada trasladada
    start: "2026-09-17T08:00:00+02:00"
    end: "2027-09-14T16:28:00+02:00"
    url: http://feeds.emtmadrid.es:8082/docs/parada-151.pdf
    status: active
    description: La parada 151 se traslada 30 metros.
```

## Development

The project uses [uv](https://docs.astral.sh/uv/). To run the tests with a local copy of the [emt-madrid](https://github.com/fermartv/EMTMadrid) library in the folder next to this one:

```bash
uv run --with-editable ../EMTMadrid python -m pytest
```

The tests need Python 3.14.2 or later. They run against the Home Assistant version of `pytest-homeassistant` in `pyproject.toml`: change it to test against another one.

---

If you find this integration useful, please give it a ⭐ on [GitHub](https://github.com/fermartv/emt_madrid).
