"""
Pytest Configuration and Shared Fixtures

Provides common fixtures for testing SDR ground station components.
"""

import pytest
import numpy as np
from datetime import datetime, timezone
from pathlib import Path

# Add src to path
import sys
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from sdr_gs.rf_frontend import MockSDRDevice, DeviceConfig, DeviceType
from sdr_gs.doppler.tle_parser import TLE


@pytest.fixture
def mock_device_config() -> DeviceConfig:
    """Create a standard mock device configuration."""
    return DeviceConfig(
        device_type=DeviceType.MOCK,
        sample_rate=2.4e6,
        center_frequency=137.625e6,
        gain=40.0,
        buffer_size=8192
    )


@pytest.fixture
def mock_device(mock_device_config: DeviceConfig) -> MockSDRDevice:
    """Create a mock SDR device for testing."""
    return MockSDRDevice(mock_device_config)


@pytest.fixture
def sample_tle() -> TLE:
    """Sample NOAA 19 TLE for testing."""
    # Epoch year 24 = 2024 (>=57 means 20xx)
    return TLE(
        name="NOAA 19",
        line1="1 33591U 09005A   24001.50000000  .00000500  00000-0  70000-3 0  9999",
        line2="2 33591  99.1234 123.4567 0012345  45.6789 314.5678 14.12345678123456"
    )


@pytest.fixture
def synthetic_fm_signal() -> np.ndarray:
    """Generate a synthetic FM-modulated signal for testing demodulation."""
    sample_rate = 60000  # 60 kSPS after decimation
    duration = 1.0  # 1 second
    num_samples = int(sample_rate * duration)
    
    t = np.arange(num_samples) / sample_rate
    
    # Baseband message (2 kHz tone)
    message_freq = 2000
    message = 0.5 * np.sin(2 * np.pi * message_freq * t)
    
    # FM modulation (2 kHz deviation)
    deviation = 2000
    phase = 2 * np.pi * deviation * np.cumsum(message) / sample_rate
    fm_signal = np.exp(1j * phase)
    
    # Add noise
    noise = 0.1 * (np.random.randn(num_samples) + 1j * np.random.randn(num_samples))
    
    return (fm_signal + noise).astype(np.complex64)


@pytest.fixture
def tmp_data_dir(tmp_path: Path) -> Path:
    """Create temporary data directory for test outputs."""
    data_dir = tmp_path / "data" / "raw"
    data_dir.mkdir(parents=True)
    return data_dir
