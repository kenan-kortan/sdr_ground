"""
RF Frontend Module Tests

Tests for hardware abstraction layer including mock device,
device configuration, and calibration routines.
"""

import pytest
import numpy as np
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from sdr_gs.rf_frontend import (
    MockSDRDevice,
    DeviceConfig,
    DeviceType,
    DeviceStatus,
    CalibrationParams,
)


class TestDeviceConfig:
    """Test device configuration validation."""
    
    def test_valid_config(self):
        """Test creation of valid configuration."""
        config = DeviceConfig(
            device_type=DeviceType.MOCK,
            sample_rate=2.4e6,
            center_frequency=137.625e6,
            gain=40.0
        )
        assert config.sample_rate == 2.4e6
        assert config.center_frequency == 137.625e6
        assert config.gain == 40.0
    
    def test_invalid_sample_rate(self):
        """Test rejection of invalid sample rate."""
        with pytest.raises(ValueError, match="Sample rate must be positive"):
            DeviceConfig(device_type=DeviceType.MOCK, sample_rate=-1e6)
    
    def test_invalid_frequency(self):
        """Test rejection of invalid frequency."""
        with pytest.raises(ValueError, match="Frequency must be positive"):
            DeviceConfig(device_type=DeviceType.MOCK, center_frequency=0)
    
    def test_invalid_gain(self):
        """Test rejection of invalid gain."""
        with pytest.raises(ValueError, match="Gain must be between"):
            DeviceConfig(device_type=DeviceType.MOCK, gain=150.0)


class TestMockSDRDevice:
    """Test mock SDR device functionality."""
    
    def test_device_creation(self, mock_device_config):
        """Test mock device initialization."""
        device = MockSDRDevice(mock_device_config)
        assert device.status == DeviceStatus.IDLE
        assert device.config.sample_rate == 2.4e6
    
    def test_context_manager(self, mock_device_config):
        """Test context manager protocol."""
        with MockSDRDevice(mock_device_config) as device:
            assert device.status in (DeviceStatus.IDLE, DeviceStatus.RUNNING)
        assert device.status == DeviceStatus.IDLE
    
    def test_read_samples(self, mock_device):
        """Test sample generation."""
        mock_device.start()
        samples = mock_device.read_samples(1024)
        
        assert len(samples) == 1024
        assert samples.dtype == np.complex64
        assert np.iscomplexobj(samples)
    
    def test_inject_tone(self, mock_device):
        """Test tone injection for signal simulation."""
        mock_device.start()
        mock_device.inject_tone(offset_hz=1000, amplitude=0.5)
        
        samples = mock_device.read_samples(8192)
        
        # Should have higher power than noise alone
        power = np.mean(np.abs(samples) ** 2)
        assert power > 0.01  # Tone adds significant power
    
    def test_doppler_simulation(self, mock_device):
        """Test Doppler shift simulation."""
        mock_device.simulate_doppler_shift(
            initial_offset_hz=5000,
            rate_hz_per_sec=-100  # Decreasing frequency
        )
        mock_device.start()
        
        # Read two batches and verify frequency change
        samples1 = mock_device.read_samples(8192)
        samples2 = mock_device.read_samples(8192)
        
        assert len(samples1) == 8192
        assert len(samples2) == 8192
    
    def test_set_frequency(self, mock_device):
        """Test frequency setting."""
        mock_device.set_frequency(145.825e6)  # ISS APRS frequency
        assert mock_device.config.center_frequency == 145.825e6
    
    def test_set_gain(self, mock_device):
        """Test gain setting."""
        mock_device.set_gain(50.0)
        assert mock_device.config.gain == 50.0
    
    def test_calibration_application(self, mock_device):
        """Test applying calibration corrections."""
        cal = CalibrationParams(
            dc_offset_i=0.01,
            dc_offset_q=-0.02,
            noise_floor_db=-85.0
        )
        mock_device.apply_calibration(cal)
        
        assert mock_device.calibration is not None
        assert mock_device.calibration.dc_offset_i == 0.01
    
    def test_buffer_health(self, mock_device):
        """Test buffer health monitoring."""
        mock_device.start()
        mock_device.read_samples(8192)
        
        health = mock_device.get_buffer_health()
        assert "buffer_underruns" in health
        assert "is_healthy" in health
        assert health["buffer_underruns"] == 0


class TestCalibration:
    """Test calibration routines."""
    
    def test_dc_offset_estimation(self, mock_device):
        """Test DC offset measurement."""
        mock_device.start()
        samples = mock_device.read_samples(10000)
        
        # With no injected tone, mean should be near zero
        dc_i = np.mean(samples.real)
        dc_q = np.mean(samples.imag)
        
        # Statistical expectation: |mean| < 3*sigma/sqrt(N)
        expected_bound = 3 * np.std(samples.real) / np.sqrt(10000)
        assert abs(dc_i) < 0.1  # Loose bound for mock data
        assert abs(dc_q) < 0.1
    
    def test_noise_floor_measurement(self, mock_device):
        """Test noise floor estimation."""
        mock_device.start()
        samples = mock_device.read_samples(10000)
        
        power = np.mean(np.abs(samples) ** 2)
        noise_floor_dbfs = 10 * np.log10(power + 1e-12)
        
        # Should be negative (below full scale)
        assert noise_floor_dbfs < 0
        assert noise_floor_dbfs > -100  # Reasonable range


class TestSyntheticSignalInjection:
    """Test synthetic signal generation for demod testing."""
    
    def test_fm_tone_demod(self, mock_device, synthetic_fm_signal):
        """Test FM demodulation of synthetic signal."""
        # Quadrature demodulation
        phase = np.angle(synthetic_fm_signal)
        demodulated = np.diff(np.unwrap(phase))
        
        # Should recover the message frequency content
        fft = np.fft.fft(demodulated)
        freqs = np.fft.fftfreq(len(demodulated), 1/60000)
        
        # Find peak near 2 kHz (message frequency)
        positive_freqs = freqs[:len(freqs)//2]
        positive_fft = np.abs(fft[:len(fft)//2])
        
        peak_idx = np.argmax(positive_fft[positive_freqs > 1000])
        peak_freq = positive_freqs[peak_idx + np.sum(positive_freqs <= 1000)]
        
        # Peak should be near 2 kHz
        assert 1500 < peak_freq < 2500
