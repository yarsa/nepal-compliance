# Biometric Attendance

Set up biometric attendance devices with Nepal Compliance for Auto Attendance based on employee check-in and check-out logs. Each punch log becomes an **Employee Checkin**, and Auto Attendance turns check-ins into **Attendance**.

```
attendance devices ── LAN, TCP 4370 ──> sync tool (office computer) ── HTTPS, API Key ──> your ERPNext
```

The sync tool is a Python script that polls the devices every minute and pushes their punch logs to the site, so the site never needs to reach the office network. It reads devices with [pyzk](https://github.com/fananimi/pyzk) by Fanani M. Ihsan (GPL-2.0) and works with attendance devices on the common protocol over TCP 4370.

## What happens to each punch log

Every punch is saved as an **Attendance Device Log**:

| Status | Meaning |
|---|---|
| Processed | An Employee Checkin was created |
| Duplicate | The employee already has a check-in within the device's repeat window |
| Unmapped | No employee has this device User ID yet. Processed automatically once you set it, or within the hour |
| Failed | The check-in couldn't be created. The Error field says why. Fix it, then **Retry** |

Resent punch logs are ignored, so check-ins are never doubled. Processed and Duplicate logs are deleted after 90 days (set under **Punch Logs** in Biometric Settings; 0 keeps them); their check-ins stay.

<img src="images/punch-logs.png" alt="Attendance Device Log list" width="800">

## Roles

| Role | Access |
|---|---|
| System Manager | Everything below, plus choosing or creating the API User, Sync Tool Config and a new API Key and API Secret |
| HR Manager | Biometric Settings, devices, retry punch logs, sync alerts |
| HR User | Read devices and punch logs |
| Biometric Sync Tool | Send punch logs only. For the sync tool's API User |

HR users limited to a company see only that company's devices, punch logs and alerts.

## Set up the site

The **Set Up Biometric Attendance** card on the Nepal Compliance workspace follows these steps.

<img src="images/biometric-onboarding.png" alt="Set Up Biometric Attendance card" width="800">

### Turn it on

In **Biometric Settings** (workspace → Settings), tick **Enable Biometric Attendance** and save. The page then shows device and punch log counts, and the device list.

<img src="images/biometric-settings.png" alt="Biometric Settings with device health" width="800">

### Add the devices

Create an **Attendance Device** for each device:

- **Device ID**: the number set on the device under PC Connection, e.g. `1`. Must be unique. Use **Rename** to change it later.
- **IP**, **Port** (default 4370) and **Comm Key** (empty if 0). The IP must be the device's private IPv4 address on the office network, e.g. `192.168.1.201`. The sync tool reads these from the site on every run, so a new IP needs no change on the sync tool's computer, unless it is outside `allowed_networks`; then add its network there too.
- **Punch Direction**: **Auto** uses the IN or OUT key staff press; **IN** or **OUT** marks every punch on that device, e.g. separate entry and exit devices; empty pairs check-ins by time.
- **Company** and the **Shift Types** whose staff punch on it.
- **Alert After**: HR Managers are alerted when it hasn't synced for this long. Default 60 minutes.
- **Latitude and Longitude**: only if **Allow Geolocation Tracking** is on in HR Settings.

**Serial Number** fills in on the first sync; punch logs from another device are then refused. Clear it after replacing the device; the next sync then reads the new device from `import_start_date` again. Its shifts wait for that read before Auto Attendance runs.

<img src="images/attendance-device.png" alt="Attendance Device form" width="800">

### Map employees

On each Employee, set the Biometric ID, the **Attendance Device ID (Biometric/RF tag ID)** field, to the User ID enrolled on the device.

### Turn on auto attendance

On each Shift Type listed on a device, tick **Enable Auto Attendance** and set **Process Attendance After**. The site keeps **Last Sync of Checkin** up to date.

### Set up the API User

In **Sync Tool**, a System Manager either selects an existing user with an API Key and API Secret in **API User**, or clicks **Create API User** to make one with only the Biometric Sync Tool role.

**Sync Tool Config** gives a ready `local_config.ini` with the site URL, API Key and API Secret. **Generate New Keys** there replaces a leaked API Secret.

Only the selected API User can sync. Selecting another one removes the Biometric Sync Tool role from the former account straight away; its API keys are left alone, so other integrations using it keep working. Comm Keys the former account already received can't be taken back, so change them on the devices and in the site if that account can't be trusted.

## Set up the device

- Give it a static IP.
- Set its **Device ID** under PC Connection, unique on every device.
- Match its clock and time zone to the site's **System Settings → Time Zone**.

## Install the sync tool

On an Ubuntu or Debian computer on the devices' network:

```bash
sudo useradd --system --create-home --home-dir /opt/biometric_sync_tool biometric-sync
sudo -u biometric-sync git clone --depth 1 https://github.com/yarsa/nepal-compliance.git /tmp/nc
sudo -u biometric-sync cp /tmp/nc/biometric_sync_tool/* /opt/biometric_sync_tool/
cd /opt/biometric_sync_tool && sudo -u biometric-sync python3 -m venv env && sudo -u biometric-sync env/bin/pip install -r requirements.txt
```

Save **Sync Tool Config** as `/opt/biometric_sync_tool/local_config.ini` and keep it private. It holds the site URL, API Key and API Secret, `pull_frequency` (minutes) and `import_start_date` (the first sync sends punch logs from this date on); the devices come from the site. The URL must start with `https://`, so the keys aren't sent in plain text.

The sync tool only connects to devices in `allowed_networks`, which defaults to the private IPv4 ranges. Set it to the office subnet, e.g. `allowed_networks = 192.168.1.0/24`, so a device record can't point it anywhere else.

The sync tool remembers each device's position in `sync_state.json`, but reads from the site's latest punch for that device when that is earlier. After restoring the site from a backup, the next sync sends the missing punches again, as long as the devices still hold them. Punches dated in the future don't count as the site's latest punch. To check, open **Punch Logs** for each device and look for punches from the time of the backup up to the restore.

```bash
sudo chown biometric-sync /opt/biometric_sync_tool/local_config.ini && sudo chmod 600 /opt/biometric_sync_tool/local_config.ini
```

Test, then run it as a service:

```bash
cd /opt/biometric_sync_tool && sudo -u biometric-sync env/bin/python biometric_sync.py --once
sudo cp biometric-sync.service /etc/systemd/system/ && sudo systemctl enable --now biometric-sync
```

Punch on a device, wait a minute and open **Punch Logs**. A Processed log means it works. Sync tool logs: `journalctl -u biometric-sync -f`.

## Troubleshooting

Start with Biometric Settings. **Sync Tool Last Seen** shows when the sync tool last reached the site, and each device's **Last Error** shows what the sync tool saw when it couldn't read that device. The error clears on the next good sync.

| Problem | Fix |
|---|---|
| Sync Tool Last Seen is old or Never | The sync tool or its computer is off, or it can't reach the site. Check `journalctl -u biometric-sync` |
| `401` | Wrong API Key or API Secret, or the API User is disabled |
| `403` | The API User lacks the Biometric Sync Tool role, or another user is selected as API User in Biometric Settings |
| `417: … turned off` | Enable Biometric Attendance |
| `no enabled Attendance Devices` | Add a device, or enable it |
| `417: … belongs to the device with serial number …` | Wrong IP on that Attendance Device, or clear its Serial Number after a replacement |
| `417: … couldn't read the serial number …` | The sync tool tries again on the next sync. If it keeps failing, check the device's connection |
| `url must start with https://` or `the site redirected to …` | Set `url` to the site's `https://` address |
| `timed out` or `… not connected` | The device can't be reached. Check its power, Ethernet cable and its IP in the site |
| `Unauthenticated` | Wrong Comm Key on the Attendance Device |
| `… is outside allowed_networks` or `… isn't an IP address` | Fix the device's IP in the site, or add its network to `allowed_networks` in `local_config.ini` |
| Unmapped | Set the employee's Biometric ID |
| Failed: punch time is in the future | Fix the device clock. Those punches keep their wrong time, so don't retry them. Delete them from the device before deleting their Failed logs, or the next sync sends them again. Otherwise keep the Failed logs. The sync tool picks up new punches by itself |
| Failed: Log Type is required | Set **Punch Direction** on the device for new punches. Logs that already failed keep their empty Log Type, so set the shift's **Determine Check-in and Check-out** to **Alternating entries as IN and OUT during the same shift**, then Retry |
| Auto Attendance doesn't run for a shift | An enabled device on that shift has never synced. Fix that device, or disable it. An employee's Failed punch on that shift's devices also holds it back from that punch on, so its day isn't marked Absent. Fix it and Retry, or delete it |
