"""
Mock SDR Device for Testing

Provides a simulated SDR device for CI/CD testing and development
without requiring physical hardware. Generates synthetic IQ data
with configurable signal characteristics.
"""

import numpy as np
from typing import Optional
import time

from .device_interface import (
    ISDRDevice,
    DeviceConfig,
    DeviceStatus,
    DeviceType,
    CalibrationParams,
)


class MockSDRDevice(ISDRDevice):
    """
    Mock SDR device for testing without hardware.
    
    This class simulates an SDR device by generating synthetic IQ data
    with optional signal injection for testing demodulation pipelines.
    
    Features:
        - Configurable sample rate and frequency
        - Synthetic noise generation
        - Optional tone/signal injection for testing
        - Simulated Doppler shift for validation
        
    Example usage:
        ```python
        config = DeviceConfig(
            device_type=DeviceType.MOCK,
            sample_rate=2.4e6,
            center_frequency=137.625e6
        )
        with MockSDRDevice(config) as device:
            device.inject_tone(offset_hz=1000, amplitude=0.5)
            samples = device.read_samples(8192)
        ```
    """
    
    def __init__(self, config: DeviceConfig) -> None:
        """
        Initialize mock SDR device.
        
        Args:
            config: Device configuration parameters
        """
        super().__init__(config)
        self._rng = np.random.default_rng(seed=42)  # Reproducible noise
        self._injected_tones: list[dict] = []
        self._phase_accumulator: complex = 1.0 + 0j
        self._last_read_time: float = 0.0
    
    def _initialize_hardware(self) -> None:
        """Initialize mock device (no-op, just sets status)."""
        self._status = DeviceStatus.IDLE
        self._last_read_time = time.time()
    
    def _cleanup_hardware(self) -> None:
        """Cleanup mock device resources."""
        self._injected_tones.clear()
        self._phase_accumulator = 1.0 + 0j
        self._status = DeviceStatus.IDLE
    
    def read_samples(self, num_samples: int) -> np.ndarray:
        """
        Read synthetic IQ samples from mock device.
        
        Generates white Gaussian noise with optional injected tones
        for testing demodulation and synchronization algorithms.
        
        Args:
            num_samples: Number of complex samples to generate
            
        Returns:
            Complex numpy array of shape (num_samples,) with dtype=np.complex64
            
        Raises:
            RuntimeError: If device is not started
        """
        if self._status not in (DeviceStatus.RUNNING, DeviceStatus.IDLE):
            raise RuntimeError("Device not initialized")
        
        # Generate base noise (thermal noise floor)
        noise_power = 10 ** (self._config.gain / 20 - 10)  # Scale with gain
        noise = (self._rng.standard_normal(num_samples) + 
                 1j * self._rng.standard_normal(num_samples))
        samples = noise * np.sqrt(noise_power / 2)
        
        # Add injected tones (simulating signals)
        t = np.arange(num_samples) / self._config.sample_rate
        for tone in self._injected_tones:
            freq = tone["offset_hz"]
            amp = tone["amplitude"]
            phase = tone.get("phase", 0.0)
            
            # Apply Doppler shift if configured
            if "doppler_rate" in tone:
                freq += tone["doppler_rate"] * t
            
            tone_signal = amp * np.exp(1j * (2 * np.pi * freq * t + phase))
            samples += tone_signal
        
        # Maintain phase continuity between reads
        samples = samples * self._phase_accumulator
        self._phase_accumulator *= np.exp(1j * 2 * np.pi * 
                                          sum(t["offset_hz"] for t in self._injected_tones) *
                                          num_samples / self._config.sample_rate)
        
        # Apply calibration corrections if available
        if self._calibration:
            samples = self._apply_calibration_correction(samples)
        
        self._last_read_time = time.time()
        return samples.astype(np.complex64)
    
    def _apply_calibration_correction(self, samples: np.ndarray) -> np.ndarray:
        """Apply calibration corrections to samples."""
        cal = self._calibration
        if cal is None:
            return samples
        
        # DC offset correction
        samples -= (cal.dc_offset_i + 1j * cal.dc_offset_q)
        
        # IQ balance correction (simplified)
        if cal.iq_balance_gain != 1.0 or cal.iq_balance_phase != 0.0:
            i_corr = samples.real * cal.iq_balance_gain
            q_corr = samples.imag * np.cos(cal.iq_balance_phase)
            samples = i_corr + 1j * q_corr
        
        return samples
    
    def set_frequency(self, frequency_hz: float) -> None:
        """
        Set mock device center frequency.
        
        Args:
            frequency_hz: New center frequency in Hz
            
        Raises:
            ValueError: If frequency is invalid
        """
        if frequency_hz <= 0:
            raise ValueError(f"Frequency must be positive, got {frequency_hz}")
        self._config.center_frequency = frequency_hz
    
    def set_gain(self, gain_db: float) -> None:
        """
        Set mock device gain.
        
        Args:
            gain_db: New gain value in dB
            
        Raises:
            ValueError: If gain is out of range
        """
        if not (0 <= gain_db <= 100):
            raise ValueError(f"Gain must be between 0-100 dB, got {gain_db}")
        self._config.gain = gain_db
    
    def set_sample_rate(self, sample_rate_hz: float) -> None:
        """
        Set mock device sample rate.
        
        Args:
            sample_rate_hz: New sample rate in Hz
            
        Raises:
            ValueError: If sample rate is invalid
        """
        if sample_rate_hz <= 0:
            raise ValueError(f"Sample rate must be positive, got {sample_rate_hz}")
        self._config.sample_rate = sample_rate_hz
    
    def inject_tone(
        self,
        offset_hz: float,
        amplitude: float = 0.5,
        phase: float = 0.0,
        doppler_rate: Optional[float] = None
    ) -> None:
        """
        Inject a synthetic tone into the mock signal for testing.
        
        Args:
            offset_hz: Frequency offset from center frequency in Hz
            amplitude: Tone amplitude (0-1, relative to full scale)
            phase: Initial phase in radians
            doppler_rate: Optional frequency drift rate in Hz/sec
            
        Raises:
            ValueError: If amplitude is out of range
        """
        if not (0 <= amplitude <= 1):
            raise ValueError(f"Amplitude must be between 0-1, got {amplitude}")
        
        tone = {
            "offset_hz": offset_hz,
            "amplitude": amplitude,
            "phase": phase,
        }
        if doppler_rate is not None:
            tone["doppler_rate"] = doppler_rate
        
        self._injected_tones.append(tone)
    
    def clear_injected_tones(self) -> None:
        """Remove all injected tones."""
        self._injected_tones.clear()
    
    def simulate_doppler_shift(
        self,
        initial_offset_hz: float,
        rate_hz_per_sec: float
    ) -> None:
        """
        Configure mock device to simulate Doppler shift.
        
        Args:
            initial_offset_hz: Initial frequency offset at t=0
            rate_hz_per_sec: Rate of frequency change in Hz/sec
        """
        self.clear_injected_tones()
        self.inject_tone(
            offset_hz=initial_offset_hz,
            amplitude=0.3,
            doppler_rate=rate_hz_per_sec
        )
    
    def get_buffer_health(self) -> dict:
        """
        Get mock buffer health metrics.
        
        Returns:
            Dictionary with buffer statistics
        """
        elapsed = time.time() - self._last_read_time
        expected_interval = self._config.buffer_size / self._config.sample_rate
        
        return {
            "buffer_underruns": 0,
            "buffer_overruns": 0,
            "last_read_latency_ms": elapsed * 1000,
            "expected_interval_ms": expected_interval * 1000,
            "is_healthy": elapsed < expected_interval * 2,
        }
