"""Minimal one-shot Linux status reader for Power Queen BHNA70, firmware 2.2.0.
No charge, discharge, reset or heating controls. No network transport.
"""
import argparse, asyncio, json, re, struct, sys
SERVICE='0000ffe0-0000-1000-8000-00805f9b34fb'
RX='0000ffe1-0000-1000-8000-00805f9b34fb'
STATUS=bytes.fromhex('000004011355aa17')
HEADER=bytes.fromhex('000065019355aa')
SIZE=105
class Hold(ValueError):pass
def decode(frame):
    if len(frame)!=SIZE or frame[:7]!=HEADER or sum(frame[:-1])&255!=frame[-1]:
        raise Hold('Invalid frame length, header or checksum')
    pack,voltage=struct.unpack_from('<II',frame,8)
    cells=struct.unpack_from('<16H',frame,16)
    current,temp=struct.unpack_from('<ih',frame,48)
    remaining,factory=struct.unpack_from('<HH',frame,62)
    soc=struct.unpack_from('<H',frame,90)[0]
    if not (4000<=pack<=16000 and 4000<=voltage<=16000 and
        all(1000<=v<=4300 for v in cells[:4]) and not any(cells[4:]) and
        abs(sum(cells[:4])-pack)<=800 and abs(voltage-pack)<=1500 and
        -150000<=current<=150000 and -40<=temp<=85 and
        8000<=factory<=13000 and 0<=remaining<=factory+500 and 0<=soc<=100):
        raise Hold('Implausible telemetry for 4S 100Ah pack')
    return {'soc_percent':soc,'voltage_v':voltage/1000,'current_a':current/1000,'temperature_c':temp}
class Assembly:
    def __init__(self):self.data=bytearray()
    def add(self,chunk):
        if not chunk or len(self.data)+len(chunk)>SIZE:raise Hold('Invalid fragment size')
        self.data.extend(chunk)
        n=min(len(self.data),len(HEADER))
        if self.data[:n]!=HEADER[:n]:raise Hold('Invalid response prefix')
        return decode(self.data) if len(self.data)==SIZE else None

async def query(address,name):
 from dbus_next.aio import MessageBus
 from dbus_next.constants import BusType
 from dbus_next import Variant
 bus=await MessageBus(bus_type=BusType.SYSTEM).connect()
 async def iface(path,name):
  node=await bus.introspect('org.bluez',path)
  return bus.get_proxy_object('org.bluez',path,node).get_interface(name)
 mgr=await iface('/','org.freedesktop.DBus.ObjectManager')
 async def objects():return await mgr.call_get_managed_objects()
 def prop(p,k,d=None):return p[k].value if k in p else d
 adapters=[(path,p['org.bluez.Adapter1']) for path,p in (await objects()).items() if 'org.bluez.Adapter1'in p and prop(p['org.bluez.Adapter1'],'Powered')]
 if len(adapters)!=1 or prop(adapters[0][1],'Discovering'):raise Hold('No unique idle Bluetooth adapter')
 ad=await iface(adapters[0][0],'org.bluez.Adapter1')
 device=None;connected=False;subscribed=False;rx=None
 try:
  await asyncio.wait_for(ad.call_start_discovery(),4)
  try:
   for _ in range(20):
    await asyncio.sleep(.5)
    found=[(path,p['org.bluez.Device1']) for path,p in (await objects()).items() if 'org.bluez.Device1'in p and prop(p['org.bluez.Device1'],'Name')==name and prop(p['org.bluez.Device1'],'Address')==address and 'RSSI' in p['org.bluez.Device1']]
    if len(found)==1:break
   else:raise Hold('Exact battery not freshly discovered')
   path,p=found[0]
   if prop(p,'Connected') or prop(p,'Paired') or prop(p,'Trusted') or SERVICE not in prop(p,'UUIDs',[]):raise Hold('Unexpected device state/profile')
   device=await iface(path,'org.bluez.Device1')
  finally:await asyncio.wait_for(ad.call_stop_discovery(),4)
  connected=True
  await asyncio.wait_for(device.call_connect(),8)
  for _ in range(20):
   obj=await objects();p=obj.get(path,{}).get('org.bluez.Device1',{})
   if prop(p,'ServicesResolved'):break
   await asyncio.sleep(.3)
  else:raise Hold('GATT resolution failure')
  if prop(p,'Paired') or prop(p,'Trusted'):raise Hold('Unexpected device pairing')
  svc=[k for k,v in obj.items() if 'org.bluez.GattService1' in v and prop(v['org.bluez.GattService1'],'Device')==path and prop(v['org.bluez.GattService1'],'UUID')==SERVICE]
  if len(svc)!=1:raise Hold('Unexpected GATT service')
  def match(uuid,flag):
   paths=[k for k,v in obj.items() if 'org.bluez.GattCharacteristic1' in v and prop(v['org.bluez.GattCharacteristic1'],'Service')==svc[0] and prop(v['org.bluez.GattCharacteristic1'],'UUID')==uuid and flag in prop(v['org.bluez.GattCharacteristic1'],'Flags',[])]
   if len(paths)!=1:raise Hold('Unexpected exact GATT characteristic')
   return paths[0]
  rxpath=match(RX,'notify');txpath=match('0000ffe2-0000-1000-8000-00805f9b34fb','write-without-response')
  rx=await iface(rxpath,'org.bluez.GattCharacteristic1');tx=await iface(txpath,'org.bluez.GattCharacteristic1')
  props=await iface(rxpath,'org.freedesktop.DBus.Properties')
  result=asyncio.get_running_loop().create_future();assembly=Assembly();active=False
  def changed(interface,changes,invalidated):
   if interface!='org.bluez.GattCharacteristic1' or 'Value' not in changes or result.done():return
   if not active:result.set_exception(Hold('Unexpected notification before query'));return
   try:
    value=assembly.add(bytes(changes['Value'].value))
    if value is not None:result.set_result(value)
   except Hold as e:result.set_exception(e)
  props.on_properties_changed(changed)
  await asyncio.wait_for(rx.call_start_notify(),4);subscribed=True
  if result.done():return result.result()
  active=True
  await asyncio.wait_for(tx.call_write_value(STATUS,{'type':Variant('s','command')}),4)
  metrics=await asyncio.wait_for(result,5)
  return metrics
 finally:
  if subscribed and rx:
   try:await asyncio.wait_for(rx.call_stop_notify(),4)
   except Exception:pass
  if connected and device:
   try:await asyncio.wait_for(device.call_disconnect(),5)
   except Exception:pass
   p=(await objects()).get(path,{}).get('org.bluez.Device1',{})
   if any(prop(p,k,True) for k in ('Connected','Paired','Trusted')):raise Hold('Bluetooth cleanup not verified')
  bus.disconnect()

def cli():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--address',required=True);p.add_argument('--name',required=True)
    p.add_argument('--firmware',required=True,choices=['2.2.0'])
    p.add_argument('--confirm-owned-device',action='store_true',required=True)
    a=p.parse_args();address=a.address.upper()
    if not re.fullmatch(r'(?:[0-9A-F]{2}:){5}[0-9A-F]{2}',address) or not re.fullmatch(r'P-12100BHNA70-[A-Za-z0-9]+',a.name):
        p.error('Exact owned battery name and address required')
    print(json.dumps(asyncio.run(asyncio.wait_for(query(address,a.name),35))))
if __name__=='__main__':
    try:cli()
    except Exception as e:
        print('HOLD:',str(e) if isinstance(e,Hold) else type(e).__name__,file=sys.stderr);sys.exit(2)
