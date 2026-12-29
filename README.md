# Event Loop Profiler for Home Assistant

Find out which integration freezes Home Assistant, down to the file, function and line.

Home Assistant does most of its work in one queue, the event loop. When one integration holds it, everything else waits: automations, dashboards and device updates. This custom integration watches the event loop from its own page in the sidebar. Press **Start**, use Home Assistant as usual, press **Stop**, and the report names what froze it.

![A report that names the main culprit and ranks the top 7 integrations](docs/screenshot.png)

*The screenshot shows test integrations that were made slow on purpose.*

## Features

- **Main culprit:** the integration, file, function and line, with a short explanation and what to try next.
- **Top 7 ranking:** the integrations that froze the event loop the longest, with an impact from 0% to 100%.
- **Delay level:** you choose how long a freeze must be to count. Each one is graded low, medium or critical.
- **Start, Pause and Stop:** live counters refresh every 5 seconds.
- **Light and deep mode:** light mode can stay on. Deep mode looks closer, for up to 30 minutes.
- **Verbose:** also records the events below your delay level.
- **Startup (optional):** a second tab lists how many seconds each integration took to set up when Home Assistant last started, slowest first, and compares it with earlier startups.
- **Reports:** save them as text or JSON, copy them into a bug report, or reopen any of the last 20.

## Requirements

- Home Assistant 2026.11 or newer
- An administrator account, because only administrators can see the page

It has been tested with Home Assistant 2026.12.1 in Docker & HAOS

## Installation

### From the Marketplace

HACS is built into Home Assistant as the Marketplace since version 2026.11.

1. Go to **Settings > Marketplace** and select **Add from link**.
2. Enter `https://github.com/adrgumula/Event-Loop-Analyser` and select **Add**. Home Assistant may ask you to connect a GitHub account.
3. Open **Event Loop Profiler** in the list and install it.
4. Restart Home Assistant if it asks you to.

### By hand

1. Copy the folder `custom_components/event_loop_profiler` from this repository into the `custom_components` folder of your Home Assistant configuration. In Docker, that is the folder mapped to `/config`.
2. Restart Home Assistant.

### Then add it

1. Go to **Settings > Devices & services > Add integration**.
2. Pick **Event Loop Profiler**.
3. Open **Loop Profiler** in the sidebar.

## How to use it

1. Leave the mode on **Light** and the delay level on 100 ms.
2. Press **Start** and use Home Assistant as usual. A day gives a good picture.
3. Press **Stop** and read the report.
4. If a freeze is listed as "Unattributed", run a second scan in **Deep** mode while the problem happens.

### Settings

| Setting | Default | What it does |
| --- | --- | --- |
| Mode | Light | Deep also times every task on the event loop. It returns to light mode after 30 minutes. |
| Delay level | 100 ms | The shortest freeze that counts. |
| Medium from | 500 ms | Freezes from this length are medium. |
| Critical from | 2000 ms | Freezes from this length are critical. |
| Verbose | Off | Also records events below the delay level. |
| Continue after a restart | On | Saves the report when Home Assistant stops, and starts a new light scan when it is back. |

### Reading the report

- **Impact** is the share of the watched time, without pauses, in which that code kept the event loop busy. At 100%, nothing else could run.
- **Type** says whether an integration is custom or built-in, or was probably waiting on an add-on or another container.
- **Likely** means the integration was worked out from indirect signs, not seen directly.
- **Unattributed** freezes could not be linked to an integration.
- **Skipped** is the number of events below the delay level. It is shown when Verbose is on.
- **Whole computer paused or busy** means Home Assistant itself got no time to run, so no integration is blamed.

In Verbose, every short event is counted and grouped by source. The latest 500 of 1 ms or longer are also listed one by one. For these events, the line number is where the function starts.

A scan with no freezes is kept under **Earlier reports** only if Verbose was on.

### Startup times

Tick **Show startup times** in the **Startup** tab. It shows the times that Home Assistant measures itself, from before the first integration loads, so the last startup is there right away. Integrations start side by side, so the times add up to more than the whole startup. A long time is often spent waiting for a device or the internet, which does not freeze Home Assistant. Integrations that you add or reload later are not timed. The length of the whole startup and the progress while it runs need a Home Assistant version newer than 2026.11.

While the box is ticked, the last 20 startups are saved. The list shows how much slower or faster each integration was than at the startup before. Choose **Compare** under **Earlier startups** to use another one.

Add-ons on Home Assistant OS are not timed. They start outside Home Assistant, and it is not told how long they took.

## How it works

A separate thread checks the event loop five times per delay level. When the loop is busy, the thread asks it to answer and notes which code is running until it does. The time is then assigned to the integration found in that code.

Deep mode and Verbose also time each task on the event loop. They do this by wrapping an internal function of Python, and put it back when the scan stops.

## Limits

- Add-ons and other containers run outside the event loop. The report names the integration that was waiting for one, not the add-on itself.
- In light mode without Verbose, freezes just above the delay level can be missed.
- If several integrations share one long freeze, its time is split between them.
- Freezes during startup are not watched. Scans begin when you press Start, or once Home Assistant has started.

## Privacy

Nothing leaves your Home Assistant. Reports contain integration names, code locations and one line of code for each location. They do not contain device states. A line of code can include something its author wrote into it, so look through a report before you post it in public.

## Troubleshooting

- **The page looks old after an update:** reload it in the browser, and clear the browser cache if that does not help.
- **Loop Profiler is missing from the sidebar:** check that you added the integration, and that you are signed in as an administrator.
- **The report blames an integration:** update it first. If it still happens, use **Copy report** and open an issue with that integration's developer.

## Removing it

1. Delete the integration under **Settings > Devices & services**. This also deletes its saved reports.
2. Uninstall it in the Marketplace, or delete the folder `custom_components/event_loop_profiler`.
3. Restart Home Assistant.

## Development

The tests need Python 3.14 with `homeassistant`, `pytest` and `pytest-asyncio`:

```bash
pip install homeassistant pytest pytest-asyncio
pytest
```

Found a problem? [Open an issue](https://github.com/adrgumula/Event-Loop-Analyser/issues), with your Home Assistant version and a saved report.

## License

Released under the [MIT License](LICENSE).
