import asyncio
import winsound
from bleak import BleakScanner, BleakClient

# Standard Heart Rate UUID
HR_UUID = "00002a37-0000-1000-8000-00805f9b34fb"

async def run():
    print("--- 🩺 Beacon Hunter Mode ---")
    print("Scanning for fresh beacon... (Make sure you tapped 'Restart Beacon' on the watch)")
    
    # We scan for 10 seconds to give the beacon time to arrive
    devices = await BleakScanner.discover(timeout=10.0)
    
    target_addr = None
    for d in devices:
        # Looking for the app name or the watch
        if d.name and ("Heart" in d.name or "Watch" in d.name):
            print(f"✅ Beacon Found! Name: {d.name} | ID: {d.address}")
            target_addr = d.address
            break

    if not target_addr:
        print("❌ Beacon not caught. Try tapping 'Restart Beacon' again and re-running.")
        return

    try:
        async with BleakClient(target_addr, timeout=20.0) as client:
            print("Connected! Locating data handle...")
            
            # This logic fixes the 'Multiple Characteristics' error you had earlier
            hr_char = None
            for service in client.services:
                for char in service.characteristics:
                    if char.uuid == HR_UUID:
                        hr_char = char
                        break
            
            if hr_char:
                def callback(sender, data):
                    # Data[1] is the heart rate integer
                    print(f"💓 LIVE BPM: {data[1]}")
                    if data[1] >= 50:
                        winsound.Beep(1000, 500)

                await client.start_notify(hr_char.handle, callback)
                print("Streaming... (Don't close the watch app!)")
                while True:
                    await asyncio.sleep(1)
            else:
                print("❌ Connected, but no heart rate signal detected.")
    except Exception as e:
        print(f"❌ Connection failed: {e}")

if __name__ == "__main__":
    asyncio.run(run())