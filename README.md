# Integración de EMT Madrid para Home Assistant

**Español** | [English](https://github.com/fermartv/emt_madrid/blob/master/README.en.md)

Esta integración añade los autobuses de la EMT de Madrid y BiciMAD a Home Assistant. Consulta en tu dashboard cuándo llega tu próximo autobús o úsalo en tus automatizaciones.

- **Llegadas de autobuses**: minutos que faltan para los dos próximos autobuses de cada línea en tus paradas.
- **Incidencias**: desvíos, paradas trasladadas y otros avisos de tus líneas, con un evento por cada incidencia nueva para usarlo en tus automatizaciones.
- **BiciMAD**: bicis disponibles y huecos libres en tus estaciones.
- **Mapa en directo**: tus paradas, tus estaciones y los próximos autobuses en camino.
- **Automatizaciones**: por ejemplo, anuncia por un altavoz que tu autobús llega en 5 minutos. También hay acciones para consultar las llegadas de cualquier parada y las incidencias de cualquier línea.

Solo necesitas una cuenta gratuita de la EMT, y todo se configura desde la interfaz.

![Parada de autobús con los sensores de sus líneas y sus incidencias](example.png)

## Requisitos

- Home Assistant 2026.3 o posterior.
- Una cuenta de EMT MobilityLabs:
  1. Regístrate en su [web](https://mobilitylabs.emtmadrid.es/) con un email válido, una contraseña y un número de teléfono válido. Usarás el email y la contraseña para configurar la integración.
  2. Activa la cuenta con el correo de confirmación y el código de verificación que recibirás por SMS. No funcionará hasta que completes todos los pasos.

## Instalación

El Marketplace está incluido en Home Assistant 2026.11 y posteriores. En versiones anteriores, busca «EMT Madrid» en [HACS](https://hacs.xyz/) si lo tienes, o sigue la [instalación manual](#instalación-manual).

1. Ve a **Ajustes > Marketplace**. Solo lo ven los administradores.
2. Busca «EMT Madrid» y abre su página.
3. Pulsa **Instalar**. Comprueba la versión y pulsa **Instalar** de nuevo. Si te pide conectar tu cuenta de GitHub, sigue los pasos de la pantalla.
4. Si Home Assistant te pide reiniciar, hazlo.

También puedes abrir su página directamente con este botón:

[![Abre tu Home Assistant y muestra este repositorio en el Marketplace.](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=fermartv&repository=emt_madrid&category=integration)

Si ya usas la versión 2, lee antes [cómo actualizar](#actualizar-desde-la-versión-2-yaml).

## Configuración

Todo se configura desde la interfaz de Home Assistant:

[![Abre tu Home Assistant y empieza a configurar una integración nueva.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=emt_madrid)

1. Ve a **Ajustes > Dispositivos y servicios > Añadir integración**, busca «EMT Madrid» e introduce tu email y tu contraseña de MobilityLabs.
2. En la página de la integración, pulsa **Añadir parada** y elige cómo buscarla: por su número, en un mapa o cerca de ti. Después, elige las líneas que quieres seguir. Si no marcas ninguna, tendrás un sensor por cada línea de la parada.

![Cómo añadir una parada de autobús por su número](example_add_stop.gif)

Para una estación de BiciMAD, pulsa **Añadir estación de BiciMAD** y búscala de la misma forma.

Repite estos pasos con cada parada o estación. Activa **Mostrar en el mapa** si quieres ver la parada o la estación en el [mapa](#mapa), y **Mostrar sus autobuses en el mapa** para ver los autobuses que se acercan a una parada.

### Límite diario de consultas

MobilityLabs limita las consultas diarias de cada cuenta (20.000 cuando se escribió esto). Cada parada hace 1.440 al día, así que el límite está en unas 13 paradas. Las estaciones de BiciMAD hacen 720 entre todas, y las incidencias, 48. Cuando se alcanza, los sensores dejan de estar disponibles y la integración vuelve a intentarlo cada 15 minutos.

## Actualizar desde la versión 2 (YAML)

La versión 3 importa los bloques `platform: emt_madrid` de tu `configuration.yaml` la primera vez que arranca. Tus sensores conservan su ID, historial, nombre e icono.

Si vienes de la 2.0.x y sigues la misma línea en dos paradas con el mismo nombre, uno de los ID de entidad termina en `_2`. Comprueba que cada uno sigue siendo la parada que esperas, porque la 2.0.x no guardaba cuál era cuál.

1. Haz una copia de seguridad.
2. Actualiza la integración y reinicia Home Assistant.
3. Comprueba en **Ajustes > Dispositivos y servicios** que están todas tus paradas.
4. Borra los bloques `platform: emt_madrid` de tu YAML y reinicia. Hasta que lo hagas, las paradas que elimines desde la interfaz volverán a aparecer en cada reinicio.

Si quieres volver a la versión 2 necesitarás los bloques YAML, así que guarda una copia durante un tiempo.

## Sensores

### Líneas de autobús

Cada parada es un dispositivo, con un sensor por cada línea. Los datos se actualizan cada minuto, con una sola consulta para todas las líneas de una parada.

#### Estado

| Atributo | Tipo | Descripción |
|----------|------|-------------|
| state | int | Minutos que faltan para el próximo autobús. Es «desconocido» (`unknown`) cuando no vienen más autobuses, 45 cuando faltan más de 45 minutos y «no disponible» (`unavailable`) cuando la EMT no responde. |

#### Atributos

<img src="example_attributes.png" alt="Atributos del sensor de una línea" width="400">

| Atributo | Tipo | Descripción |
|----------|------|-------------|
| next_bus | int | Minutos que faltan para el segundo autobús. Vacío cuando no vienen más autobuses y 45 cuando faltan más de 45 minutos. |
| stop_id | int | Número de la parada. |
| stop_name | string | Nombre de la parada según la EMT. |
| stop_address | string | Dirección de la parada según la EMT. |
| line | string | Línea de autobús. |
| destination | string | Última parada de la línea. |
| origin | string | Primera parada de la línea. |
| start_time | string | Hora a la que sale el primer autobús de la primera parada. |
| end_time | string | Hora a la que sale el último autobús de la primera parada. |
| max_frequency | int | Máximo de minutos entre autobuses. |
| min_frequency | int | Mínimo de minutos entre autobuses. |
| bus_latitude | float | Latitud del próximo autobús. |
| bus_longitude | float | Longitud del próximo autobús. |
| bus_id | int | ID del próximo autobús. |
| bus_distance | int | Distancia (en metros) del próximo autobús a la parada. |
| bus_estimate_seconds | int | Segundos estimados que faltan para el próximo autobús. Vacío cuando faltan más de 45 minutos. |

Algunos días la EMT no publica el horario de una parada. En ese caso, `start_time`, `end_time`, `max_frequency` y `min_frequency` están vacíos.

#### Sensor del segundo autobús

Si quieres un sensor específico para el segundo autobús, crea un [sensor de plantilla](https://www.home-assistant.io/integrations/template/) en **Ajustes > Dispositivos y servicios > Ayudantes**, o en tu `configuration.yaml`. Cambia el ID de entidad por el tuyo:

```yaml
template:
  - sensor:
      - name: "Segundo autobús 27"
        unit_of_measurement: "min"
        device_class: duration
        state: "{{ state_attr('sensor.cibeles_casa_de_america_linea_27', 'next_bus') }}"
        availability: "{{ state_attr('sensor.cibeles_casa_de_america_linea_27', 'next_bus') is not none }}"
```

### Incidencias

Cada parada tiene un sensor con el número de incidencias activas (desvíos, paradas trasladadas...) que afectan a las líneas que sigues. Se actualiza cada 30 minutos. No incluye las incidencias que aún no han empezado.

El atributo `incidents` es una lista con el `incident_id`, `title`, `lines`, `cause`, `effect`, `start`, `end` y `url` de cada incidencia. No se guarda en el historial. El texto completo de las incidencias se consulta con la acción [`emt_madrid.get_incidents`](#consultar-las-incidencias).

La EMT publica las incidencias por línea, no por parada, así que una incidencia puede referirse a otra parte del recorrido.

Esta tarjeta muestra las incidencias de una parada. Cambia el ID de entidad por el tuyo:

```yaml
type: markdown
content: |
  {% for incident in state_attr('sensor.cibeles_casa_de_america_incidencias', 'incidents') or [] %}
  - **{{ incident.lines | join(', ') }}**: [{{ incident.title }}]({{ incident.url }})
  {% else %}
  No hay incidencias.
  {% endfor %}
```

#### Incidencias nuevas

Cada parada tiene también una entidad `event` que anuncia una sola vez cada incidencia nueva, con los mismos datos como atributos: `incident_id`, `title`, `lines`, `cause`, `effect`, `start`, `end` y `url`. Su estado es la hora de la última.

- No se anuncian las incidencias que ya están activas cuando añades tu primera parada, ni las antiguas de las paradas o líneas que añadas después.
- Las incidencias publicadas mientras Home Assistant estaba parado se anuncian cuando arranca.
- Una incidencia prevista para otro día se anuncia cuando empieza.

Esta automatización te avisa de cada incidencia nueva. Cambia el ID de entidad por el tuyo y mantén `mode: queued`, porque pueden llegar varias incidencias a la vez:

```yaml
automation:
  - alias: "Incidencia nueva en mi parada"
    mode: queued
    triggers:
      - trigger: state
        entity_id: event.cibeles_casa_de_america_incidencia_nueva
        not_from: "unavailable"
        not_to: ["unavailable", "unknown"]
    actions:
      - action: notify.notify
        data:
          title: "EMT: líneas {{ trigger.to_state.attributes.lines | join(', ') }}"
          message: "{{ trigger.to_state.attributes.title }} {{ trigger.to_state.attributes.url or '' }}"
```

### BiciMAD

Cada estación es un dispositivo con dos sensores: bicis disponibles y huecos libres. Se actualizan cada 2 minutos y dejan de estar disponibles cuando la estación está fuera de servicio, así que 0 bicis siempre significa que la estación está vacía.

![Estación de BiciMAD con sus bicis disponibles y sus huecos libres](example_bicimad.png)

## Mapa

Las paradas y las estaciones de BiciMAD con **Mostrar en el mapa** activado tienen un sensor más, con su nombre. Su estado es la dirección, y sus atributos `latitude` y `longitude` lo sitúan en el panel **Mapa** y en las [tarjetas de mapa](https://www.home-assistant.io/dashboards/map/) a las que lo añadas.

La opción está desactivada por defecto, también en las paradas y estaciones que ya tenías. Si la EMT no publica la posición, el sensor no se crea.

![Parada de autobús y los próximos autobuses de sus líneas en el mapa](example_map.png)

Las paradas con **Mostrar sus autobuses en el mapa** activado tienen un `device_tracker` por cada línea que sigues, con la posición de su próximo autobús. Su marcador es el número de la línea. También está desactivado por defecto y no hace consultas adicionales. Tiene los atributos `line`, `destination` y `bus_id`.

El marcador sigue al próximo autobús de la línea, no a un vehículo concreto: cuando un autobús pasa por la parada, el marcador salta al siguiente. No aparece en el mapa cuando no vienen más autobuses, cuando la EMT no conoce la posición del próximo o cuando la EMT no responde.

## Acciones

### Consultar las llegadas de cualquier parada

La acción `emt_madrid.get_arrivals` devuelve los próximos autobuses de cualquier parada, aunque no esté configurada. Es útil en scripts y automatizaciones, y solo hace consultas cuando la llamas.

| Campo | Obligatorio | Descripción |
|-------|-------------|-------------|
| stop_id | Sí | Número de la parada. |
| lines | No | Líneas que incluir. Por defecto, todas. |
| config_entry_id | No | Cuenta que usar. Solo hace falta si tienes varias. |

```yaml
script:
  proximos_autobuses:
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
            No hay autobuses en {{ stop.stop_name }}
            {% endfor %}
```

La respuesta está ordenada por hora de llegada. `minutes` está vacío cuando el autobús está tan lejos que la EMT no estima su llegada, y `arrivals` es una lista vacía cuando no hay autobuses:

```yaml
stop_id: 72
stop_name: Cibeles-Casa de América
arrivals:
  - line: "27"
    destination: PLAZA CASTILLA
    minutes: 2
    distance: 250
```

Para escribir el número de una parada en tu dashboard y ver sus próximos autobuses, sigue el ejemplo [consultar cualquier parada desde el móvil](https://github.com/fermartv/emt_madrid/blob/master/docs/examples.md#look-up-any-stop-from-your-phone) (en inglés).

### Consultar las incidencias

La acción `emt_madrid.get_incidents` devuelve las incidencias de cualquier línea, con su texto completo. Cada llamada hace una consulta.

| Campo | Obligatorio | Descripción |
|-------|-------------|-------------|
| lines | No | Líneas que incluir. Por defecto, todas. |
| status | No | `active` (activas, por defecto), `upcoming` (futuras), `finished` (terminadas), `unknown` (con fechas erróneas o sin fechas) o `all` (todas). |
| config_entry_id | No | Cuenta que usar. Solo hace falta si tienes varias. |

```yaml
script:
  incidencias_futuras:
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
            No hay incidencias futuras
            {% endfor %}
```

La respuesta tiene los mismos datos que el sensor, más `status` y `description`. `incidents` es una lista vacía cuando no hay incidencias:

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

## Ejemplos

En la [página de ejemplos](https://github.com/fermartv/emt_madrid/blob/master/docs/examples.md) (en inglés) hay tarjetas y automatizaciones listas para copiar: un panel con todas las líneas de una parada, una vista para el móvil, avisos para salir de casa a tiempo o cuando quedan pocas bicis, y más.

## Instalación manual

1. Abre, con la herramienta que prefieras, la carpeta de configuración de tu Home Assistant (donde está `configuration.yaml`).
2. Si no hay una carpeta `custom_components`, créala.
3. Dentro de `custom_components`, crea una carpeta llamada `emt_madrid`.
4. Descarga _todos_ los ficheros de la carpeta `custom_components/emt_madrid/` de este repositorio.
5. Copia los ficheros descargados en la carpeta que has creado.
6. Reinicia Home Assistant.

## Desarrollo

Las instrucciones para ejecutar los tests están en la [versión en inglés](https://github.com/fermartv/emt_madrid/blob/master/README.en.md#development).

---

Gracias a [EMT Madrid MobilityLabs](https://mobilitylabs.emtmadrid.es/) por ofrecer los datos y la [documentación](https://apidocs.emtmadrid.es/).

Si esta integración te resulta útil, dale una ⭐ en [GitHub](https://github.com/fermartv/emt_madrid).
