# Owlet Heart Rate Monitor & Alarm

This script monitors your Owlet sock's heart rate and triggers a PC alarm if the BPM exceeds a threshold.

## Features
- Region fallback and robust authentication
- Customizable alarm (sound, duration, repeat)
- Configurable polling interval and BPM threshold
- Command-line interface for all options
- Windows PC alarm using winsound

## Usage

1. Install dependencies:
   - Python 3.8+
   - `pyowletapi` (install via pip)

2. Run the script:

```
python alarm.py --mode monitor --target-bpm 120
```

See all options:
```
python alarm.py --help
```

## Configuration
You can set options via command-line arguments. (Optional: add config file support if needed.)

## Example
```
python alarm.py --mode monitor --target-bpm 120 --alarm-frequency 1500 --alarm-duration-ms 2000 --alarm-repeat 2 --alarm-pause-ms 100 --poll-seconds 10 --retry-seconds 5
```

## License
MIT
