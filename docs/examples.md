# Examples

Cards and automations to copy into your Home Assistant. They only use what Home Assistant includes, without additional cards from HACS or the Marketplace.

**Cards**

- [Stop panel](#stop-panel)
- [When to leave, by color](#when-to-leave-by-color)
- [Complete view for your phone](#complete-view-for-your-phone)
- [Look up any stop from your phone](#look-up-any-stop-from-your-phone)

**Automations**

- [Time to leave](#time-to-leave)
- [Tell me when the next bus is coming](#tell-me-when-the-next-bus-is-coming)
- [Few bikes or free docks](#few-bikes-or-free-docks)

How to use them:

- **Replace the entity IDs** with yours. You can find them in **Settings > Devices & services > Entities**.
- **Cards**: edit your dashboard, press **Add card**, choose **Manual** and paste the code.
- **Automations**: paste them in your `configuration.yaml` and restart. If you already have an `automation:` block there, add only the part that starts with `- alias`. To create them in the UI instead, go to **Settings > Automations & scenes**, create an empty automation, choose **Edit in YAML** in its menu and paste the content of the `- alias` block, without the dash and the indentation.
- **Notifications**: `notify.notify` uses the default notification service. To choose your phone, replace it with the action of the Home Assistant app, such as `notify.mobile_app_your_phone`.

The arrivals, bikes and alerts of the screenshots are simulated. Map data © [OpenStreetMap](https://www.openstreetmap.org/copyright) contributors.

## Stop panel

All the lines of a stop in a table, with the next two buses of each one. The first to arrive is at the top.

<img src="images/stop_panel.png" alt="Table with the lines of a stop, their destinations and their next two buses" width="450">

Write any line of your stop in the first row. The card finds the others, also the ones you add later:

```yaml
type: markdown
content: |
  {% set stop = device_id('sensor.cibeles_casa_de_america_line_27') %}
  {% set ns = namespace(lines=[]) %}
  {% for entity in device_entities(stop) if entity.startswith('sensor.') and state_attr(entity, 'line') %}
  {% set ns.lines = ns.lines + [{
    'line': state_attr(entity, 'line'),
    'destination': state_attr(entity, 'destination'),
    'next': states(entity) | int(999),
    'second': state_attr(entity, 'next_bus') | int(999),
  }] %}
  {% endfor %}
  {% macro minutes(value) -%}
  {{ '–' if value == 999 else '+45 min' if value == 45 else value ~ ' min' }}
  {%- endmacro %}
  ## {{ device_attr(stop, 'name') }}
  {% if ns.lines %}
  | Line | Destination | Next | Second |
  |:-----|:------------|-----:|-------:|
  {% for bus in ns.lines | sort(attribute='next') -%}
  | **{{ bus.line }}** | {{ bus.destination }} | **{{ minutes(bus.next) }}** | {{ minutes(bus.second) }} |
  {% endfor %}
  {% else %}
  EMT is not answering.
  {% endif %}
```

A dash means that there are no more buses coming.

## When to leave, by color

Each line changes its color with the time you have to reach the stop:

- **Red**: you will not arrive in time.
- **Orange**: leave now.
- **Green**: you still have time.

<img src="images/when_to_leave.png" alt="Three lines in red, orange and green, depending on the minutes left" width="450">

Change `walk` to the minutes you need to walk to the stop, `margin` to the minutes of notice you want, and the list of sensors:

```yaml
type: markdown
content: |
  {% set walk = 4 %}
  {% set margin = 4 %}
  {% set buses = [
    'sensor.cibeles_casa_de_america_line_14',
    'sensor.cibeles_casa_de_america_line_27',
    'sensor.cibeles_casa_de_america_line_5',
  ] %}
  {% for bus in buses %}
  {% set line = state_attr(bus, 'line') %}
  {% set minutes = states(bus) | int(-1) %}
  {% if minutes < 0 %}
  <ha-alert alert-type="info">{{ 'Line ' ~ line if line else state_attr(bus, 'friendly_name') }}: no information</ha-alert>
  {% elif minutes < walk %}
  <ha-alert alert-type="error"><b>Line {{ line }}</b> in {{ minutes }} min: wait for the next one</ha-alert>
  {% elif minutes < walk + margin %}
  <ha-alert alert-type="warning"><b>Line {{ line }}</b> in {{ minutes }} min: leave now</ha-alert>
  {% elif minutes == 45 %}
  <ha-alert alert-type="success"><b>Line {{ line }}</b> in more than 45 min</ha-alert>
  {% else %}
  <ha-alert alert-type="success"><b>Line {{ line }}</b> in {{ minutes }} min: leave in {{ minutes - walk }} min</ha-alert>
  {% endif %}
  {% endfor %}
```

## Complete view for your phone

The next buses, their position on the map, the service alerts and the BiciMAD stations in a single view.

<img src="images/phone_view.png" alt="View with the next buses, the map, the service alerts and the BiciMAD stations" width="350">

The map needs the options **Show on the map** and **Show its buses on the map** of the stop. You can turn them on with **Configure stop** in the menu of the stop, in the page of the integration.

This is a view, not a card: edit your dashboard, add a view, choose **Edit in YAML** in its menu and paste the code:

```yaml
title: My bus
path: my-bus
icon: mdi:bus
type: sections
max_columns: 1
sections:
  - type: grid
    cards:
      - type: heading
        heading: Next buses
        icon: mdi:bus-clock
      - type: tile
        entity: sensor.cibeles_casa_de_america_line_14
        name: Line 14
        color: blue
      - type: tile
        entity: sensor.cibeles_casa_de_america_line_27
        name: Line 27
        color: blue
      - type: tile
        entity: sensor.cibeles_casa_de_america_line_5
        name: Line 5
        color: blue
      - type: tile
        entity: sensor.cibeles_casa_de_america_line_45
        name: Line 45
        color: blue
      - type: map
        entities:
          - entity: sensor.cibeles_casa_de_america
            label_mode: icon
          - device_tracker.cibeles_casa_de_america_bus_14
          - device_tracker.cibeles_casa_de_america_bus_27
          - device_tracker.cibeles_casa_de_america_bus_5
          - device_tracker.cibeles_casa_de_america_bus_45
        grid_options:
          columns: full
          rows: 5
      - type: heading
        heading: Service alerts
        icon: mdi:alert-outline
      - type: markdown
        content: |
          {% for incident in state_attr('sensor.cibeles_casa_de_america_service_alerts', 'incidents') or [] %}
          - **{{ incident.lines | join(', ') }}**: [{{ incident.title }}]({{ incident.url }})
          {% else %}
          There are no alerts.
          {% endfor %}
      - type: heading
        heading: BiciMAD
        icon: mdi:bicycle
      - type: tile
        entity: sensor.2_metro_callao_bikes
        name: Callao, bikes
        color: green
      - type: tile
        entity: sensor.160_plaza_de_castilla_free_docks
        name: Castilla, docks
        color: green
```

## Look up any stop from your phone

This example uses the action [`emt_madrid.get_arrivals`](../README.en.md#get-the-arrivals-of-any-stop) to add a card where you type the number of a stop, press a button and see its next buses.

<img src="images/stop_lookup.png" alt="Card with the number of a stop and a table with its next buses" width="450">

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

## Time to leave

Notifies you when it is time to leave for your bus, only on working days and at the time you choose.

<img src="images/time_to_leave.png" alt="Notification with the minutes left for the bus" width="400">

In this example it takes 3 minutes to walk to the stop, so it notifies you when the bus is 3, 4 or 5 minutes away:

```yaml
automation:
  - alias: "Time to leave for the bus"
    triggers:
      - trigger: numeric_state
        entity_id: sensor.cibeles_casa_de_america_line_27
        above: 2
        below: 6
    conditions:
      - condition: time
        after: "07:45:00"
        before: "08:30:00"
        weekday: [mon, tue, wed, thu, fri]
      - condition: template
        value_template: >
          {{ this.attributes.last_triggered is none
             or now() - this.attributes.last_triggered > timedelta(minutes=5) }}
    actions:
      - action: notify.notify
        data:
          title: "Time to leave"
          message: >
            Line {{ state_attr('sensor.cibeles_casa_de_america_line_27', 'line') }}
            arrives in {{ states('sensor.cibeles_casa_de_america_line_27') }} min.
            {% set second = state_attr('sensor.cibeles_casa_de_america_line_27', 'next_bus') %}
            {% if second is not none %}
            The following one, in {{ '+45' if second == 45 else second }} min.
            {% endif %}
```

- It notifies you of every bus that comes during that time. The last condition avoids repeating it when the estimate of EMT goes up and down.
- If the bus is already that close when the time starts, it waits for the following one.
- It does not know about public holidays. If you use the [Workday](https://www.home-assistant.io/integrations/workday/) integration, add its sensor as a condition.

## Tell me when the next bus is coming

A switch for the days without a fixed time: turn it on, and it notifies you once when the bus is close. Then it turns itself off.

<img src="images/next_bus_switch.png" alt="Card with the minutes left for the bus and the switch that requests the notification" width="450">

1. Create a **Toggle** helper called "Notify me of the bus" in **Settings > Devices & services > Helpers**.
2. Add this automation. Change `6` in both places to choose how close the bus has to be:

   ```yaml
   automation:
     - alias: "Notify me of the next bus"
       triggers:
         - trigger: state
           entity_id: input_boolean.notify_me_of_the_bus
           to: "on"
         - trigger: numeric_state
           entity_id: sensor.cibeles_casa_de_america_line_27
           below: 6
         - trigger: state
           entity_id: input_boolean.notify_me_of_the_bus
           to: "on"
           for: "01:00:00"
           id: expired
       conditions:
         - condition: state
           entity_id: input_boolean.notify_me_of_the_bus
           state: "on"
         - condition: or
           conditions:
             - condition: trigger
               id: expired
             - condition: numeric_state
               entity_id: sensor.cibeles_casa_de_america_line_27
               below: 6
       actions:
         - action: input_boolean.turn_off
           target:
             entity_id: input_boolean.notify_me_of_the_bus
         - action: notify.notify
           data:
             title: "Line 27"
             message: >
               {% if trigger.id == 'expired' %}
               No bus has come close in the last hour.
               {% else %}
               Your bus arrives in {{ states('sensor.cibeles_casa_de_america_line_27') }} min.
               {% endif %}
   ```

3. Add this card to your dashboard:

   ```yaml
   type: entities
   title: Line 27
   entities:
     - entity: sensor.cibeles_casa_de_america_line_27
       name: Next bus
     - entity: input_boolean.notify_me_of_the_bus
       name: Notify me when it is close
       icon: mdi:bell-ring
   ```

If the bus is already close when you turn it on, it notifies you immediately. If none comes in an hour, for example because the service has ended, it tells you and turns itself off.

## Few bikes or free docks

Notifies you before you leave if there are few bikes at the station where you take one, or few free docks at the one where you leave it.

<img src="images/few_bikes.png" alt="Notification with the bikes and the free docks that are left" width="400">

It checks both stations at 7:45 on working days, and notifies you again if either of them drops below 3 before 8:30:

```yaml
automation:
  - alias: "Few bikes or free docks"
    triggers:
      - trigger: time
        at: "07:45:00"
      - trigger: numeric_state
        entity_id:
          - sensor.2_metro_callao_bikes
          - sensor.160_plaza_de_castilla_free_docks
        below: 3
    conditions:
      - condition: time
        after: "07:45:00"
        before: "08:30:00"
        weekday: [mon, tue, wed, thu, fri]
      - condition: or
        conditions:
          - condition: numeric_state
            entity_id: sensor.2_metro_callao_bikes
            below: 3
          - condition: numeric_state
            entity_id: sensor.160_plaza_de_castilla_free_docks
            below: 3
    actions:
      - action: notify.notify
        data:
          title: "BiciMAD"
          message: >
            Bikes at Callao: {{ states('sensor.2_metro_callao_bikes') }}.
            Free docks at Plaza de Castilla: {{ states('sensor.160_plaza_de_castilla_free_docks') }}.
```

A station out of service is `unavailable`, not 0, so this automation does not notify you of it.
