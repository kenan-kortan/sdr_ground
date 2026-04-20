# SDR Ground Station Architecture

## Overview

This document describes the software architecture for a senior-level, portfolio-ready SDR ground station designed to receive and process signals from NOAA/Meteor-M weather satellites and ISS APRS packets.

## System Context

```mermaid
C4Context
    title System Context Diagram
    
    Person(operator, "Ground Station Operator", "Runs the ground station software")
    System(sdr_gs, "SDR Ground Station", "Receives and processes satellite signals")
    
    System_Ext(noaa, "NOAA Satellites", "Weather satellites transmitting APT at 137-138 MHz")
    System_Ext(iss, "ISS", "Transmits APRS packets at 145.825 MHz")
    System_Ext(meteor, "Meteor-M Satellites", "Weather satellites transmitting LRPT QPSK")
    
    Rel(operator, sdr_gs, "Operates")
    Rel(noaa, sdr_gs, "Transmits APT signal")
    Rel(iss, sdr_gs, "Transmits APRS packets")
    Rel(meteor, sdr_gs, "Transmits LRPT signal")
```

## High-Level Component Diagram

```mermaid
flowchart TD
    subgraph Control_Plane ["Control Plane (Async/Event-Driven)"]
        Scheduler["Pass Scheduler<br/>TLE + SGP4"]
        ConfigMgr["Config Manager<br/>YAML/JSON"]
        Monitor["System Monitor<br/>SNR, Buffer Health"]
        UI["CLI/GUI Interface"]
    end

    subgraph Data_Plane ["Data Plane (Sync/Real-Time Stream)"]
        direction TB
        
        subgraph RF_Layer ["RF Abstraction Layer"]
            HW["Hardware Driver<br/>RTL-SDR/Pluto"]
            Calib["Calibration Module<br/>DC/IQ Imbalance"]
        end

        subgraph DSP_Core ["DSP Core"]
            FrontEnd["Front-End Processing<br/>Decimation, Filtering"]
            Doppler["Doppler Corrector<br/>Time-Varying Freq Shift"]
            
            subgraph Demod_Factory ["Demodulator Factory"]
                FM_DEM["FM Demod<br/>NOAA APT"]
                AFSK_DEM["AFSK Demod<br/>APRS"]
                QPSK_DEM["QPSK Demod<br/>Meteor - Future"]
            end
            
            Sync["Frame Synchronizer<br/>Correlators/State Machines"]
        end

        subgraph App_Layer ["Application Logic"]
            APT_Dec["APT Image Reconstructor"]
            APRS_Parse["AX.25 Packet Parser"]
            Recorder["IQ Recorder<br/>Raw Archive"]
        end
    end

    subgraph Storage ["Persistence Layer"]
        RawIQ["Raw IQ Files"]
        Products["Output Products<br/>PNG, WAV, KML"]
        Logs["Telemetry Logs"]
    end

    UI --> ConfigMgr
    UI --> Monitor
    ConfigMgr --> RF_Layer
    ConfigMgr --> DSP_Core
    Scheduler --> Doppler
    
    HW --> Calib
    Calib --> FrontEnd
    FrontEnd --> Doppler
    Doppler --> Demod_Factory
    FM_DEM --> Sync
    AFSK_DEM --> Sync
    Sync --> APT_Dec
    Sync --> APRS_Parse
    
    APT_Dec --> Products
    APRS_Parse --> Products
    Recorder --> RawIQ
    Monitor --> Logs
```

## Module Decomposition

### rf_frontend/
Hardware abstraction layer providing uniform interface to SDR devices.

| Component | Responsibility |
|-----------|---------------|
| `device_interface.py` | Abstract base class `ISDRDevice` with contracts |
| `rtl_sdr_wrapper.py` | RTL-SDR Blog V4 implementation |
| `pluto_wrapper.py` | ADALM-PLUTO implementation |
| `mock_device.py` | Mock device for CI/testing |
| `calibration.py` | DC offset, IQ balance calibration routines |

**Senior Engineer Rationale:** The hardware abstraction enables swapping devices without modifying signal processing code. Mock device support allows CI testing without physical hardware.

### doppler/
TLE-based orbit propagation and Doppler frequency prediction.

| Component | Responsibility |
|-----------|---------------|
| `tle_parser.py` | TLE parsing, validation, checksum verification |
| `predictor.py` | SGP4 propagation, Doppler calculation, pass prediction |

**Senior Engineer Rationale:** Predictive Doppler correction is preferred over PLL for LEO satellites due to rapid frequency changes (>1 kHz/sec at AOS/LOS). Open-loop correction avoids PLL lock acquisition delays.

### demod/
Pluggable demodulators with common interface.

| Component | Responsibility |
|-----------|---------------|
| `base.py` | `IDemodulator` interface definition |
| `fm_demod.py` | Quadrature FM demodulation for NOAA APT |
| `afsk_demod.py` | Goertzel-based AFSK for APRS |
| `qpsk_demod.py` | QPSK demodulation for Meteor-M (future) |

### decoder/
Protocol-specific decoding logic.

| Component | Responsibility |
|-----------|---------------|
| `apt_decoder.py` | APT frame sync, line buffering, image reconstruction |
| `ax25_decoder.py` | AX.25 frame parsing, CRC validation |

## Data Flow: NOAA APT Reception

```mermaid
sequenceDiagram
    participant HW as SDR Hardware
    participant FE as Front-End
    participant DOP as Doppler Corrector
    participant DEM as FM Demodulator
    participant SYNC as Frame Sync
    participant APT as APT Decoder
    participant OUT as Output

    HW->>FE: IQ samples @ 2.4 MSPS
    FE->>FE: Decimate to 60 kSPS
    FE->>DOP: Filtered IQ
    
    loop Every sample batch
        DOP->>DOP: Apply time-varying freq correction
        DOP->>DEM: Corrected IQ
        DEM->>DEM: Quadrature demodulation
        DEM->>SYNC: Baseband audio
    end
    
    SYNC->>SYNC: Correlate with sync word
    SYNC->>APT: Valid frame detected
    APT->>APT: Buffer scan lines
    APT->>OUT: Reconstructed image
```

## Extension Points

### Adding New Signal Types

1. Implement `IDemodulator` interface in `demod/new_signal.py`
2. Register demodulator in factory pattern
3. Add decoder in `decoder/` module
4. Update configuration schema

### Adding New Hardware

1. Implement `ISDRDevice` interface
2. Handle device-specific initialization
3. Ensure proper resource cleanup
4. Add mock device variant for testing

## Configuration Management

Configuration via YAML with schema validation:

```yaml
hardware:
  device: rtlsdr  # or pluto, mock
  sample_rate: 2.4e6
  gain: 40.0
  ppm_correction: 12.5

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

## Performance Considerations

### Threading Model
- **Data plane**: High-priority real-time thread for sample processing
- **Control plane**: Event-driven async loop for UI and scheduling
- **I/O**: Background threads for disk writing

### Buffer Strategy
- Double-buffering between hardware read and DSP processing
- Ring buffer with drop policy for backpressure
- Target: <1% buffer underrun rate

### Bottleneck Analysis
| Block | Expected Load | Optimization |
|-------|--------------|--------------|
| FFT/Spectrum | Medium | Numba JIT |
| FM Demod | Low | Native NumPy |
| Doppler Correction | Low | Vectorized ops |
| Image Reconstruction | High | Chunked processing |

## Error Handling & Resilience

| Failure Mode | Mitigation |
|-------------|------------|
| Hardware disconnect | Retry with exponential backoff |
| Buffer underrun | Log event, continue processing |
| Doppler prediction fail | Fall back to fixed frequency + wider filter |
| Sync loss | Re-acquisition timeout, widen search window |
| Disk I/O stall | Drop frames, log warning, continue |

## Testing Strategy

### Unit Tests
- Mock device injection for hardware-independent testing
- Synthetic signal generation for demod validation
- TLE parsing with known-good test vectors

### Integration Tests
- End-to-end with recorded IQ files
- Hardware-in-the-loop with signal generator

### Validation Metrics
- Doppler accuracy: <100 Hz RMS
- Sync acquisition: <2 sec @ 10° elevation
- Decode success: >80% @ >15° elevation
