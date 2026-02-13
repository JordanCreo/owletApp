import asyncio
import argparse
from datetime import datetime
import getpass
import sys
import winsound
from pyowletapi.api import OwletAPI
from pyowletapi.sock import Sock

POLL_SECONDS = 45
RETRY_SECONDS = 30
ALARM_COOLDOWN_SECONDS = 60
ALARM_FREQUENCY = 1000
ALARM_DURATION_MS = 3000
ALARM_REPEAT_COUNT = 4
ALARM_PAUSE_MS = 250


def now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def auth_regions(region: str) -> list[str]:
    region_value = (region or "").strip().lower()
    if region_value == "auto":
        return ["world", "europe"]
    return [region_value]


def print_auth_help() -> None:
    print(f"[{now()}] 🔎 Authentication troubleshooting:")
    print(f"[{now()}] 1) If your account is in UK/EU, use region='europe' (or keep auto).")
    print(f"[{now()}] 2) If you sign in via Apple/Google in the app, password auth may fail in API clients.")
    print(f"[{now()}] 3) Try an Owlet password reset, then use that email/password here.")
    print(f"[{now()}] 4) Ensure email is the Owlet login email (not a child profile).")


def sanitize_auth_text(text: str, email: str, password: str) -> str:
    safe = text or ""
    if email:
        safe = safe.replace(email, "<email>")
    if password:
        safe = safe.replace(password, "<password>")
    return safe


def extract_devices(devices: object) -> list[dict]:
    parsed_devices: list[dict] = []

    try:
        # Handle top-level shapes: dict with 'devices' or 'response', or a list
        if isinstance(devices, dict):
            # common shapes: {"devices": [...] } or {"response": [...] }
            candidates = devices.get("devices") or devices.get("response")
            if isinstance(candidates, list):
                devices = candidates
            else:
                devices = [devices]

        if isinstance(devices, str):
            return []

        if not isinstance(devices, list):
            return []

        for item in devices:
            if isinstance(item, str):
                # Bare strings are not enough for Sock; skip and let caller retry.
                continue

            if isinstance(item, dict):
                # item may be {'device': {...}} where the inner object is the payload Sock needs.
                inner = item.get("device") if isinstance(item.get("device"), dict) else item
                if isinstance(inner, dict):
                    parsed_devices.append(inner)

        return parsed_devices
    except Exception:
        # If the API returns an unexpected shape (e.g., intermittent string),
        # return empty so the caller logs the raw response instead of crashing.
        return []


async def authenticate_api(
    regions: list[str],
    email: str,
    password: str,
    debug_auth: bool = False,
) -> tuple[OwletAPI, str]:
    errors = []

    for candidate_region in regions:
        try:
            api = OwletAPI(candidate_region, email, password)
            print(f"[{now()}] Authenticating with Owlet (region={candidate_region})...")
            await api.authenticate()
            return api, candidate_region
        except Exception as e:
            # attempt to close underlying session to avoid aiohttp warnings
            safe_message = sanitize_auth_text(str(e), email, password)
            try:
                await close_api(api)
            except Exception:
                pass

            errors.append((candidate_region, e.__class__.__name__, safe_message))
            if debug_auth:
                print(
                    f"[{now()}] Auth debug: region={candidate_region}, "
                    f"error_type={e.__class__.__name__}, message={safe_message}"
                )

    details = "; ".join(
        [f"{region}: {error_type}: {message}" for region, error_type, message in errors]
    )
    raise RuntimeError(f"Authentication failed for all regions. {details}")
async def close_api(api: OwletAPI) -> None:
    if api is None:
        return
    try:
        close_fn = getattr(api, "close", None)
        if close_fn is not None:
            res = close_fn()
            if asyncio.iscoroutine(res):
                await res
            return
        sess = getattr(api, "session", None)
        if sess is not None:
            close_sess = getattr(sess, "close", None)
            if close_sess is not None:
                res = close_sess()
                if asyncio.iscoroutine(res):
                    await res
    except Exception:
        pass


def play_alarm(
    frequency: int,
    duration_ms: int,
    repeat_count: int,
    pause_ms: int,
) -> None:
    repeats = max(1, repeat_count)
    for _ in range(repeats):
        winsound.Beep(frequency, duration_ms)
        if pause_ms > 0:
            winsound.Beep(37, pause_ms)


async def monitor(
    region: str,
    email: str,
    password: str,
    target_bpm: int,
    poll_seconds: int = POLL_SECONDS,
    retry_seconds: int = RETRY_SECONDS,
    auth_backoff_max: int = 1800,
    debug_auth: bool = False,
    alarm_frequency: int = ALARM_FREQUENCY,
    alarm_duration_ms: int = ALARM_DURATION_MS,
    alarm_repeat_count: int = ALARM_REPEAT_COUNT,
    alarm_pause_ms: int = ALARM_PAUSE_MS,
):
    last_alarm_at = 0.0
    regions = auth_regions(region)
    auth_failure_count = 0
    api = None

    try:
        while True:
            try:
                api, active_region = await authenticate_api(regions, email, password, debug_auth=debug_auth)
                print(f"[{now()}] ✅ Authenticated in region '{active_region}'.")
                auth_failure_count = 0

                devices = await api.get_devices()
                if not devices:
                    print(f"[{now()}] ❌ No Owlet devices found. Retrying in {retry_seconds}s...")
                    await asyncio.sleep(retry_seconds)
                    continue

                try:
                    parsed_devices = extract_devices(devices)
                except Exception as ex:
                    print(f"[{now()}] ❌ Device parser error: {ex}. Retrying in {retry_seconds}s...")
                    if debug_auth:
                        print(f"[{now()}] Device parse debug: raw type={type(devices).__name__}, raw={devices}")
                    await asyncio.sleep(retry_seconds)
                    continue

                if not parsed_devices:
                    print(f"[{now()}] ❌ Could not parse Owlet device payload from API response. Retrying in {retry_seconds}s...")
                    if debug_auth:
                        print(f"[{now()}] Device parse debug: raw type={type(devices).__name__}, raw={devices}")
                    await asyncio.sleep(retry_seconds)
                    continue

                sock = Sock(api, parsed_devices[0])

                if debug_auth:
                    print(f"[{now()}] Device parse debug: using dsn={parsed_devices[0].get('dsn', '<unknown>')}")

                print(f"[{now()}] ✅ Connected to {sock.name}. Monitoring...")

                while True:
                    updated = await sock.update_properties()
                    bpm = updated.get("properties", {}).get("heart_rate")

                    if bpm is not None:
                        print(f"[{now()}] 💓 Owlet BPM: {bpm}")
                        if bpm >= target_bpm:
                            loop_time = asyncio.get_running_loop().time()
                            if loop_time - last_alarm_at >= ALARM_COOLDOWN_SECONDS:
                                print(f"[{now()}] 🚨 ALARM! HIGH HEART RATE!")
                                play_alarm(
                                    frequency=alarm_frequency,
                                    duration_ms=alarm_duration_ms,
                                    repeat_count=alarm_repeat_count,
                                    pause_ms=alarm_pause_ms,
                                )
                                last_alarm_at = loop_time
                            else:
                                remaining = int(ALARM_COOLDOWN_SECONDS - (loop_time - last_alarm_at))
                                print(f"[{now()}] ⚠️ Above threshold; alarm cooldown active ({remaining}s).")
                    else:
                        print(f"[{now()}] ☁️ Sock is offline or not reading...")

                    await asyncio.sleep(poll_seconds)

            except Exception as e:
                auth_failure_count += 1
                err_text = str(e).lower()
                # exponential backoff for repeated auth/connect failures
                sleep_time = min(retry_seconds * (2 ** (auth_failure_count - 1)), auth_backoff_max)
                # if server reports too many incorrect attempts, use a longer cooldown
                if "too many" in err_text and "incorrect" in err_text:
                    sleep_time = max(sleep_time, 900)

                print(f"[{now()}] ❌ Error: {e}. Reconnecting in {sleep_time}s...")
                if "invalid" in err_text and "credential" in err_text:
                    print_auth_help()
                try:
                    await close_api(api)
                    api = None
                except Exception:
                    pass
                await asyncio.sleep(sleep_time)
    finally:
        try:
            await close_api(api)
        except Exception:
            pass


async def auth_test(region: str, email: str, password: str, debug_auth: bool = False) -> int:
    regions = auth_regions(region)
    try:
        api, active_region = await authenticate_api(regions, email, password, debug_auth=debug_auth)
        devices = await api.get_devices()
        parsed_devices = extract_devices(devices)
        print(f"[{now()}] ✅ Auth test passed in region '{active_region}'.")
        print(f"[{now()}] Found {len(parsed_devices)} device(s) on this account.")
        try:
            await close_api(api)
        except Exception:
            pass
        return 0
    except Exception as e:
        print(f"[{now()}] ❌ Auth test failed: {e}")
        if "invalid" in str(e).lower() and "credential" in str(e).lower():
                print_auth_help()
        return 1


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Owlet monitor and auth tester")
    parser.add_argument("--mode", choices=["monitor", "auth"], default="monitor")
    parser.add_argument("--region", choices=["auto", "world", "europe"], default="auto")
    parser.add_argument("--target-bpm", type=int, default=110)
    parser.add_argument("--email", default="")
    parser.add_argument("--password", default="")
    parser.add_argument("--debug-auth", action="store_true")
    parser.add_argument("--poll-seconds", type=int, default=POLL_SECONDS,
                        help="Seconds between heart-rate polls (default: 45)")
    parser.add_argument("--retry-seconds", type=int, default=RETRY_SECONDS,
                        help="Base seconds to wait before retrying auth/connect (backoff applied)")
    parser.add_argument("--alarm-frequency", type=int, default=ALARM_FREQUENCY,
                        help="Alarm tone frequency in Hz (default: 1000)")
    parser.add_argument("--alarm-duration-ms", type=int, default=ALARM_DURATION_MS,
                        help="Single beep duration in milliseconds (default: 1000)")
    parser.add_argument("--alarm-repeat", type=int, default=ALARM_REPEAT_COUNT,
                        help="How many beeps per alarm trigger (default: 4)")
    parser.add_argument("--alarm-pause-ms", type=int, default=ALARM_PAUSE_MS,
                        help="Pause between alarm beeps in milliseconds (default: 250)")
    return parser.parse_args()

if __name__ == "__main__":
    args = parse_args()
    REGION = args.region
    TARGET_BPM = args.target_bpm
    EMAIL = args.email.strip() if args.email else input("Enter Owlet Email: ").strip()
    PASSWORD = args.password if args.password else getpass.getpass("Enter Owlet Password (hidden): ")

    try:
        if args.mode == "auth":
            exit_code = asyncio.run(auth_test(REGION, EMAIL, PASSWORD, debug_auth=args.debug_auth))
            sys.exit(exit_code)
        asyncio.run(
            monitor(
                REGION,
                EMAIL,
                PASSWORD,
                TARGET_BPM,
                poll_seconds=args.poll_seconds,
                retry_seconds=args.retry_seconds,
                debug_auth=args.debug_auth,
                alarm_frequency=args.alarm_frequency,
                alarm_duration_ms=args.alarm_duration_ms,
                alarm_repeat_count=args.alarm_repeat,
                alarm_pause_ms=args.alarm_pause_ms,
            )
        )
    except KeyboardInterrupt:
        print(f"\n[{now()}] Monitoring stopped by user.")