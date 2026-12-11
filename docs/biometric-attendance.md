# Biometric Attendance

Fingerprint, face and card attendance devices on the office network can send punches to Frappe HR. Each punch becomes an **Employee Checkin**, and the Shift Type's auto attendance turns check-ins into **Attendance**.

```
attendance devices ── LAN, TCP 4370 ──> sync agent (office machine) ── HTTPS, API key ──> your site
```

The sync agent runs on any always-on Linux machine in the office, pulls new punches every minute and sends them to the site. The site never needs to reach the office network, so it works with a cloud-hosted site behind any office router.

The agent reads devices through the open source [pyzk](https://github.com/fananimi/pyzk) library. It works with devices that speak the common attendance protocol on TCP port 4370. If a device can export punches but not over this protocol, it is not supported yet.

## What the site does with each punch

Every punch is stored in **Attendance Device Log** with one of these statuses:

| Status | Meaning |
|---|---|
| Processed | An Employee Checkin was created |
| Duplicate | The same employee already has a check-in within the device's repeat window, e.g. someone pressed twice. Linked to that check-in |
| Unmapped | No employee has this Device User ID yet. Processed automatically once you set it on the employee |
| Failed | The check-in could not be created. The Error field says why |

Sending the same punch again is ignored, so re-running the agent or restoring its state never creates double check-ins.

HR Managers can select Unmapped or Failed logs and choose **Retry** after fixing the cause.

Processed and Duplicate logs older than 90 days are deleted every night; their check-ins and attendance stay. Change the number of days under **Punch Logs** in Biometric Settings, or set it to 0 to keep every log. Unmapped and Failed logs are never deleted automatically.

## Roles

| Role | Access |
|---|---|
| System Manager | Everything HR Manager can do, plus Create Agent User, Agent Config and new API keys |
| HR Manager | Biometric Settings; manage devices; read and retry punch logs; receive sync alerts |
| HR User | Read devices and punch logs |
| Attendance Device Agent | Send punches only. Give this role to the agent's API user and nothing else |

HR users limited to a company with a User Permission see only that company's devices and punch logs, and get alerts only for its devices. A punch log belongs to the employee's company, or to the device's company while it is Unmapped.

## Set up the site

The **Set Up Biometric Attendance** card on the Nepal Compliance workspace walks through these steps and ticks each one when it's done.

1. **Turn it on.** Open **Biometric Settings** from the Settings section of the Nepal Compliance workspace and tick **Enable Biometric Attendance**. While it's off, the site rejects punches and sends no sync alerts. The page also lists every device with its sync status.
2. **Employees.** On each Employee, set **Attendance Device ID (Biometric/RF tag ID)** to the user ID enrolled on the device. ERPNext keeps it unique.
3. **Device.** Create an **Attendance Device**:
   - **Device ID**: the number set on the device under its Comm. or PC Connection settings, e.g. `1`. Digits only and different on every device. To change it later, use **Rename** in the form's menu; its punch logs move with it. Change the number on the device and in the agent config too.
   - **Device Name**: a name staff recognise, e.g. Main Gate.
   - **Company**: the company the device belongs to.
   - **Serial Number**: filled in from the device on its first sync. After that, punches from a device with another serial number are refused, so a wrong IP in the agent config can't file punches under the wrong device. Clear it after replacing the device.
   - **Ignore Repeat Punches Within**: default 60 seconds.
   - **Alert After**: HR Managers are notified when the device hasn't synced for this long. Default 60 minutes.
   - **Latitude and Longitude**: only needed when **Allow Geolocation Tracking** is on in HR Settings.
   - **Shift Types**: the shifts whose staff punch on this device.
4. **Shift Types.** On each linked Shift Type, turn on **Enable Auto Attendance** and set **Process Attendance After**. The site keeps **Last Sync of Checkin** up to date for you. With several devices, it waits for the slowest one, so attendance is never marked before every device's punches have arrived.
5. **Agent user.** In Biometric Settings, a System Manager picks the user the agent signs in as:
   - **An existing user.** Select it in **Agent User** and save, for example a bot user that already has working API keys. It must be enabled and able to send punches, which needs the **Attendance Device Agent**, HR Manager or System Manager role. Its keys are left as they are. **Agent Config** shows a ready-made `attendance_agent.ini` with the site URL, the user's API key and secret, and a section per device. If the user has no API keys yet, they are generated.
   - **A new user.** Click **Create Agent User** and enter an email no other user has, e.g. `attendance-agent@yourcompany.com`. The site creates the user with only the **Attendance Device Agent** role, generates API keys and shows the config with the secret filled in. Copy it; the secret is shown only once.

   If the secret may have leaked, open **Agent Config** and click **Generate New Keys**. The old secret stops working, so anything still using it stops syncing until its config is updated.

If a shift uses **Strictly based on Log Type in Employee Checkin**, staff must press IN or OUT on the device and the agent must send it (see `use_device_direction` below). Otherwise those punches end up Failed.

## Set up the device

- Give the device a fixed IP address, or a DHCP reservation on the router.
- Under the device's Comm. or PC Connection settings, set a **Device ID** number that no other device uses, e.g. `1`, `2`. Use the same number in its Attendance Device record and in the agent config. Changing these settings usually needs an admin user on the device.
- Set the device clock and time zone to match the site's **System Settings → Time Zone**. Punches carry the device's local time. A punch more than 10 minutes ahead of the site's clock is marked Failed.
- Leave the communication password (comm key) at 0 unless you set one, and put the same value in the agent config.

## Install the agent

On an Ubuntu or Debian machine on the same network as the devices:

```bash
sudo useradd --system --create-home --home-dir /opt/attendance_agent attendance
```

```bash
sudo -u attendance git clone --depth 1 https://github.com/yarsa/nepal-compliance.git /tmp/nc
```

```bash
sudo -u attendance cp /tmp/nc/attendance_agent/* /opt/attendance_agent/
```

```bash
cd /opt/attendance_agent && sudo -u attendance python3 -m venv env && sudo -u attendance env/bin/pip install -r requirements.txt
```

Save the config from **Agent Config** or **Create Agent User** as `/opt/attendance_agent/attendance_agent.ini`, or start from `attendance_agent.example.ini`. Keep it readable only by the agent user, because it holds the API secret:

```bash
sudo chown attendance /opt/attendance_agent/attendance_agent.ini && sudo chmod 600 /opt/attendance_agent/attendance_agent.ini
```

Fill in each device's `host`, and check the other settings:

| Setting | Meaning |
|---|---|
| `url` | Your site, e.g. `https://erp.example.com`. Use HTTPS |
| `api_key`, `api_secret` | From the API user |
| `interval` | Seconds between pulls. Default 60 |
| `since` | The first sync sends punches from this time onward. After that the agent remembers where it stopped |
| `[device:1]` | One section per device. The number after `device:` is the Device ID set on the device and in its Attendance Device record |
| `host`, `port` | Device IP address and port. Default port 4370 |
| `password` | Device communication password. Default 0 |
| `use_device_direction` | `true` sends the IN/OUT key pressed on the device. Leave `false` if staff don't press it; HR then pairs check-ins by time |

Test once:

```bash
cd /opt/attendance_agent && sudo -u attendance env/bin/python attendance_agent.py --once
```

Each device prints a line like `1: sent 12 punches, {'received': 12, 'Processed': 11, 'Duplicate': 1}`. Then run it as a service, so it starts on boot and restarts after errors:

```bash
sudo cp /opt/attendance_agent/attendance-agent.service /etc/systemd/system/ && sudo systemctl enable --now attendance-agent
```

Logs:

```bash
journalctl -u attendance-agent -f
```

## Troubleshooting

| Agent log or status | Fix |
|---|---|
| `site returned 401` | Wrong API key or secret, or the API user is disabled |
| `site returned 403` | The API user doesn't have the Attendance Device Agent role |
| `site returned 417: Biometric attendance is turned off` | Tick Enable Biometric Attendance in Biometric Settings |
| `site returned 417: Attendance Device … is not registered or is disabled` | The number in the config's `[device:…]` section doesn't match an Attendance Device's Device ID, or the device is disabled |
| `site returned 417: Attendance Device … belongs to the device with serial number …` | The `host` in that `[device:…]` section points at another device. Fix the host, or clear the Serial Number if the device was replaced |
| `timed out` or `can't reach` for a device | Check the device's power, network cable and IP. The site alerts HR Managers after **Alert After** minutes |
| Many logs Unmapped | Set the Attendance Device ID on those employees. Their punches are processed when you save |
| Failed: Punch time is in the future | Fix the device clock or time zone, then Retry |
| Failed: Latitude and longitude values are required | Set Latitude and Longitude on the Attendance Device, then Retry |
| Failed: Log Type is required | The shift needs IN/OUT. Set `use_device_direction = true`, or change the shift's check-in rule |
