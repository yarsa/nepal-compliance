# Biometric Attendance

Fingerprint, face and card devices on the office network send punches to Frappe HR. Each punch becomes an **Employee Checkin**, and auto attendance turns check-ins into **Attendance**.

```
devices ── LAN, TCP 4370 ──> sync agent (office machine) ── HTTPS, API key ──> your site
```

The agent pulls punches every minute and sends them to the site, so the site never needs to reach the office network. It reads devices with [pyzk](https://github.com/fananimi/pyzk) by Fanani M. Ihsan (GPL-2.0) and works with devices that speak the common attendance protocol on TCP 4370.

## What happens to each punch

Every punch is saved as an **Attendance Device Log**:

| Status | Meaning |
|---|---|
| Processed | An Employee Checkin was created |
| Duplicate | The employee already has a check-in within the device's repeat window |
| Unmapped | No employee has this Device User ID yet. Processed automatically once you set it |
| Failed | The check-in couldn't be created. The Error field says why. Fix it, then **Retry** |

Resent punches are ignored, so check-ins are never doubled. Processed and Duplicate logs are deleted after 90 days (set under **Punch Logs** in Biometric Settings; 0 keeps them); their check-ins stay.

## Roles

| Role | Access |
|---|---|
| System Manager | Everything below, plus Create Agent User, Agent Config and new API keys |
| HR Manager | Biometric Settings, devices, retry punch logs, sync alerts |
| HR User | Read devices and punch logs |
| Attendance Device Agent | Send punches only. For the agent's API user |

HR users limited to a company see only that company's devices, punch logs and alerts.

## Set up the site

The **Set Up Biometric Attendance** card on the Nepal Compliance workspace follows these steps.

### Turn it on

In **Biometric Settings** (workspace → Settings), tick **Enable Biometric Attendance** and save. The page then shows device and punch counts, and the device list.

### Add the devices

Create an **Attendance Device** for each device:

- **Device ID**: the number set on the device under Comm. or PC Connection, e.g. `1`. Use **Rename** to change it later.
- **IP Address**, **Port** (default 4370) and **Communication Password** (empty if none). The agent reads these from the site on every run, so a new IP needs no change on the agent's computer.
- **Use IN/OUT Keys**: tick if staff press IN or OUT when they punch.
- **Company** and the **Shift Types** whose staff punch on it.
- **Alert After**: HR Managers are alerted when it hasn't synced for this long. Default 60 minutes.
- **Latitude and Longitude**: only if **Allow Geolocation Tracking** is on in HR Settings.

**Serial Number** fills in on the first sync; punches from another device are then refused. Clear it after replacing the device.

### Map employees

On each Employee, set **Attendance Device ID (Biometric/RF tag ID)** to the user ID enrolled on the device.

### Turn on auto attendance

On each Shift Type listed on a device, tick **Enable Auto Attendance** and set **Process Attendance After**. The site keeps **Last Sync of Checkin** up to date.

### Set up the agent user

In **Sync Agent**, a System Manager either selects an existing user with API keys in **Agent User**, or clicks **Create Agent User** to make one with only the Attendance Device Agent role.

**Agent Config** gives a ready `attendance_agent.ini` with the site URL, API key and secret. **Generate New Keys** there replaces a leaked secret.

## Set up the device

- Give it a fixed IP address.
- Set its **Device ID** under Comm. or PC Connection, different on every device.
- Match its clock and time zone to the site's **System Settings → Time Zone**.

## Install the agent

On an Ubuntu or Debian machine on the devices' network:

```bash
sudo useradd --system --create-home --home-dir /opt/attendance_agent attendance
sudo -u attendance git clone --depth 1 https://github.com/yarsa/nepal-compliance.git /tmp/nc
sudo -u attendance cp /tmp/nc/attendance_agent/* /opt/attendance_agent/
cd /opt/attendance_agent && sudo -u attendance python3 -m venv env && sudo -u attendance env/bin/pip install -r requirements.txt
```

Save **Agent Config** as `/opt/attendance_agent/attendance_agent.ini` and keep it private. It holds only the site URL, API key and secret, `interval` and `since` (the first sync sends punches from this time on); the devices come from the site.

```bash
sudo chown attendance /opt/attendance_agent/attendance_agent.ini && sudo chmod 600 /opt/attendance_agent/attendance_agent.ini
```

Test, then run it as a service:

```bash
cd /opt/attendance_agent && sudo -u attendance env/bin/python attendance_agent.py --once
sudo cp attendance-agent.service /etc/systemd/system/ && sudo systemctl enable --now attendance-agent
```

Punch on a device, wait a minute and open **Punch Logs**. A Processed log means it works. Agent logs: `journalctl -u attendance-agent -f`.

## Troubleshooting

| Problem | Fix |
|---|---|
| `401` | Wrong API key or secret, or the user is disabled |
| `403` | The user lacks the Attendance Device Agent role |
| `417: … turned off` | Enable Biometric Attendance |
| `no enabled Attendance Devices` | Add a device, or enable it |
| `417: … belongs to the device with serial number …` | Wrong IP Address on that Attendance Device, or clear its Serial Number after a replacement |
| `timed out` | Check the device's power, cable and its IP Address in the site |
| Unmapped | Set the employee's Attendance Device ID |
| Failed: punch time is in the future | Fix the device clock, then Retry |
| Failed: Log Type is required | Tick **Use IN/OUT Keys** on the device, or change the shift's check-in rule |
