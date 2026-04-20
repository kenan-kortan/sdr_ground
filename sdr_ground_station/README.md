# SDR Ground Station

A senior-level, portfolio-ready Software-Defined Radio ground station for receiving and processing signals from NOAA/Meteor-M weather satellites and ISS APRS packets.

## 🎯 Overview

This project demonstrates systems-engineering-grade architecture for aerospace ground segment software, featuring:

- **NOAA APT**: FM-modulated weather satellite image reception (137-138 MHz)
- **ISS APRS**: AFSK packet decoding at 145.825 MHz
- **Meteor-M LRPT**: QPSK demodulation (stretch goal)

## 🏗️ Architecture

See [ARCHITECTURE.md](docs/ARCHITECTURE.md) for detailed component diagrams and design decisions.

### Signal Support Matrix

| Signal | Frequency | Modulation | Status | Notes |
|--------|-----------|------------|--------|-------|
| NOAA APT | 137.1-137.9 MHz | FM (4 kHz BW) | ✅ Production | Real-time demod + image reconstruction |
| ISS APRS | 145.825 MHz | AFSK (1200/2200 Hz) | ✅ Production | AX.25 frame parsing |
| Meteor-M LRPT | 137.1-137.9 MHz | QPSK (72 kbps) | 🚧 Planned | Packetized image data |

## 🚀 Quickstart

### Prerequisites

```bash
# Ubuntu 22.04
sudo apt-get install python3-dev python3-pip libusb-1.0-0-dev
pip install -r requirements.txt
```

### Demo Mode (No Hardware Required)

```bash
# Run with pre-recorded IQ sample
python demo.py --input data/raw/noaa_pass_sample.iq --config config/demo.yaml
```

Expected output: Decoded NOAA image in `<30 seconds`.

### Live Reception

```bash
# Start real-time reception with RTL-SDR
python main.py --device rtlsdr --frequency 137.625e6 --duration 600
```

## 📁 Project Structure

```
sdr_ground_station/
├── src/sdr_gs/          # Main source code
│   ├── rf_frontend/     # Hardware abstraction (RTL-SDR, Pluto)
│   ├── doppler/         # TLE-based frequency prediction
│   ├── demod/           # Pluggable demodulators (FM, AFSK, QPSK)
│   ├── decoder/         # Protocol decoders (APT, AX.25)
│   └── utils/           # Logging, metrics, configuration
├── tests/               # Unit and integration tests
├── data/raw/            # Recorded IQ samples for testing
├── docs/                # Architecture docs, ADRs, API reference
├── config/              # YAML configuration files
├── demo.py              # Demo script for reviewers
└── README.md            # This file
```

## 🧪 Validation & Metrics

See [VALIDATION.md](docs/VALIDATION.md) for test methodology and performance metrics.

### Key Performance Indicators

| Metric | Target | Measurement |
|--------|--------|-------------|
| Doppler accuracy | <100 Hz RMS | Predicted vs. observed frequency offset |
| Sync acquisition time | <2 sec @ 10° elevation | Samples to first valid sync |
| Decode success rate | >80% @ >15° elevation | Usable images per pass |
| CPU utilization | <70% on Pi 4 | `psutil` monitoring |
| Buffer underruns | 0 (nominal) | Overflow/underflow event count |

## 🛠️ Configuration

Example `config/noaa.yaml`:

```yaml
hardware:
  device: rtlsdr
  sample_rate: 2.4e6
  gain: 40.0
  
signal:
  center_frequency: 137.625e6
  modulation: fm
  bandwidth: 4000
  
processing:
  decimation_factor: 40
  doppler_correction: true
  tle_file: data/tle/noaa.txt
  
output:
  format: png
  metadata: true
  directory: output/
```

## 📊 Demo Outputs

After running a pass, expect:

- `output/apt_image_<timestamp>.png` - Reconstructed satellite image
- `output/pass_summary_<timestamp>.md` - SNR plot, decode statistics, thumbnail
- `logs/pass_<timestamp>.json` - Structured logs with metrics

## 🔧 Development

### Running Tests

```bash
pytest tests/ -v --cov=src/sdr_gs
```

### Type Checking

```bash
mypy src/sdr_gs/
```

### Code Style

```bash
black src/sdr_gs/ tests/
flake8 src/sdr_gs/
```

## 📖 Documentation

- [Architecture Overview](docs/ARCHITECTURE.md)
- [Validation Strategy](docs/VALIDATION.md)
- [API Reference](docs/api/) (auto-generated via `pdoc`)
- [Architecture Decision Records](docs/adrs/)

## 🎓 Portfolio Artifacts

This project is designed to demonstrate:

- **Signal Processing Expertise**: Real-time DSP pipelines, filter design, synchronization
- **Systems Engineering**: Modular architecture, error handling, graceful degradation
- **RF Knowledge**: Doppler compensation, link budget considerations, front-end calibration
- **Software Craftsmanship**: Type hints, comprehensive testing, documentation

## 🤝 Contributing

Contributions welcome! Please read our contributing guidelines before submitting PRs.

## 📄 License

MIT License - see LICENSE file for details.

## 🙏 Acknowledgments

- RTL-SDR Blog for affordable hardware
- GNU Radio community for excellent DSP blocks
- Celestrak for TLE data
- Amateur satellite community for protocol documentation
