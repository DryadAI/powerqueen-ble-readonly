# Power Queen BLE read-only status reader

A small Linux/BlueZ example for **Power Queen P-12100BHNA70, battery firmware 2.2.0** (12 V 100 Ah dual-mode self-heating Group 24). Unofficial and not endorsed by Power Queen.

## Evidence

On December 29, 2026, we observed 16 identical status requests and 16 checksum-valid 105-byte responses from the official mobile app on one owned battery reporting firmware 2.2.0. A separate Linux BlueZ connection sent the same single request and decoded charge, voltage, current and temperature; it disconnected without pairing or trusting the device. No battery settings were changed. The generic standard Battery Level characteristic returned a misleading zero and is not used. This confirms the protocol on that one model/firmware, not all devices. The generalized CLI here is source-reviewed and tested with synthetic frames; its specific generalized argument path has not been hardware tested. Example data are synthetic, not a captured customer log.

- Service FFE0
- TX FFE2 (write without response)
- RX FFE1 (notification)
- Status query (hex): 00 00 04 01 13 55 AA 17
- Response header: 00 00 65 01 93 55 AA. Length 105 bytes; final byte equals sum of preceding bytes modulo 256.
- Decoded little-endian fields: summed cell voltage at 12 (u32 mV), current at 48 (i32 mA; sign convention from community docs, not tested under load here), cell temperature at 52 (i16 °C), state of charge at 90 (u16 %). Pack voltage and four cell voltages are sanity-checked too.

## Run on Linux

Requires BlueZ, a powered Bluetooth adapter, Python 3.10+, and dbus-next.

```sh
python3 -m venv .venv
. .venv/bin/activate
pip install dbus-next==0.2.3
python -m unittest -v
```

Use a battery you own and have verified in the official app as firmware 2.2.0. Close the phone app, discover the battery's exact advertised name and MAC using your local Bluetooth tool, then substitute them below. The firmware argument is your confirmation, not a firmware probe.

```sh
python powerqueen_read.py --address 'AA:BB:CC:DD:EE:FF' --name 'P-12100BHNA70-EXAMPLE' --firmware 2.2.0 --confirm-owned-device
```

One status request, one result, no pairing, no retries, no upload. A nonmatching device, invalid frame, or failure is rejected. There are **no charge, discharge, heating, reset, or firmware commands**. This is an experimental monitor, not a BMS or safety controller. Do not use its outputs alone for charging, heating, or protection decisions. Maintain the manufacturer's required charger and BMS safeguards.

Prior community work: [aiobmsble](https://github.com/patman15/aiobmsble), [caravan-ble protocol notes](https://github.com/tehisain/caravan-ble/blob/main/docs/protocols/powerqueen_bms.md), and [pq_bms_bluetooth](https://github.com/dmytro-tsepilov/pq_bms_bluetooth). They documented related Beken-family protocols. Our code is independently written, using the exact on-device observation above and publicly documented field layout.

MIT license. No private device addresses, serials, diagnostics or captured battery readings are included.
