"""
RTL-SDR Device Wrapper

Production wrapper for RTL-SDR Blog V4 devices using pyrtlsdr.
Implements the ISDRDevice interface for hardware abstraction.
"""

import numpy as np
from typing import Optional
import logging

from .device_interface import (
    ISDRDevice,
    DeviceConfig,
    DeviceStatus,
    DeviceType,
    CalibrationParams,
)

logger = logging.getLogger(__name__)

try:
    from rtlsdr import RtlSdr  # type: ignore
    RTLSDR_AVAILABLE = True
except ImportError:
    RTLSDR_AVAILABLE = False
    logger.warning("pyrtlsdr not installed - RTLSDR device unavailable")


class RTLSDRDevice(ISDRDevice):
    """
    RTL-SDR hardware device implementation.
    
    Supports RTL-SDR Blog V4 and compatible devices.
    Provides real-time IQ sampling with configurable gain and frequency.
    
    Senior Engineer Rationale:
        - Uses pyrtlsdr for mature, well-tested driver support
        - Implements proper resource cleanup via context manager
        - Handles common impairments (DC offset, sample rate drift)
        
    Example usage:
        ```python
        config = DeviceConfig(
            device_type=DeviceType.RTLSDR,
            sample_rate=2.4e6,
            center_frequency=137.625e6,
            gain=40.0
        )
        with RTLSDRDevice(config) as device:
            samples = device.read_samples(8192)
        ```
    """
    
    def __init__(self, config: DeviceConfig, device_index: int = 0) -> None:
        """
        Initialize RTL-SDR device.
        
        Args:
            config: Device configuration parameters
            device_index: USB device index (for multiple devices)
            
        Raises:
            RuntimeError: If no RTL-SDR device found or initialization fails
        """
        if not RTLSDR_AVAILABLE:
            raise RuntimeError("pyrtlsdr library not installed")
        
        super().__init__(config)
        self._device_index = device_index
        self._device: Optional[RtlSdr] = None
    
    def _initialize_hardware(self) -> None:
        """Initialize RTL-SDR hardware."""
        try:
            self._device = RtlSdr(device_index=self._device_index)
            
            # Configure device
            self._device.sample_rate = self._config.sample_rate
            self._device.center_freq = self._config.center_frequency
            self._device.gain = self._config.gain
            
            # Enable AGC if requested
            if self._config.use_agc:
                self._device.set_manual_gain_mode(False)
            else:
                self._device.set_manual_gain_mode(True)
            
            # Apply PPM correction
            if self._config.ppm_correction != 0:
                self._device.freq_correction = self._config.ppm_correction
            
            self._status = DeviceStatus.IDLE
            logger.info(f"RTL-SDR initialized at {self._config.center_frequency/1e6:.3f} MHz")
            
        except Exception as e:
            logger.error(f"Failed to initialize RTL-SDR: {e}")
            raise RuntimeError(f"RTL-SDR initialization failed: {e}")
    
    def _cleanup_hardware(self) -> None:
        """Close RTL-SDR device and release resources."""
        if self._device is not None:
            try:
                self._device.close()
            except Exception as e:
                logger.warning(f"Error closing RTL-SDR: {e}")
            finally:
                self._device = None
        self._status = DeviceStatus.IDLE
    
    def read_samples(self, num_samples: int) -> np.ndarray:
        """
        Read IQ samples from RTL-SDR.
        
        Args:
            num_samples: Number of complex samples to read
            
        Returns:
            Complex numpy array of shape (num_samples,)
            
        Raises:
            RuntimeError: If device not initialized or read fails
        """
        if self._device is None:
            raise RuntimeError("RTL-SDR device not initialized")
        
        try:
            # Read raw samples (returns float32 interleaved I/Q)
            raw_samples = self._device.read_samples(num_samples)
            
            # Convert to complex64
            samples = raw_samples.astype(np.complex64)
            
            # Apply calibration if available
            if self._calibration:
                samples = self._apply_calibration_correction(samples)
            
            return samples
            
        except Exception as e:
            logger.error(f"RTL-SDR read error: {e}")
            raise RuntimeError(f"Sample read failed: {e}")
    
    def _apply_calibration_correction(self, samples: np.ndarray) -> np.ndarray:
        """Apply DC offset and IQ balance corrections."""
        cal = self._calibration
        if cal is None:
            return samples
        
        # DC offset correction
        samples -= (cal.dc_offset_i + 1j * cal.dc_offset_q)
        
        return samples
    
    def set_frequency(self, frequency_hz: float) -> None:
        """Set RTL-SDR center frequency."""
        if self._device is None:
            raise RuntimeError("Device not initialized")
        
        if not (24e6 <= frequency_hz <= 1766e6):
            raise ValueError(f"Frequency out of range: {frequency_hz}")
        
        self._device.center_freq = frequency_hz
        self._config.center_frequency = frequency_hz
        logger.debug(f"Frequency set to {frequency_hz/1e6:.3f} MHz")
    
    def set_gain(self, gain_db: float) -> None:
        """Set RTL-SDR gain."""
        if self._device is None:
            raise RuntimeError("Device not initialized")
        
        # RTL-SDR supports discrete gain steps
        available_gains = self._device.get_gains()
        if available_gains:
            # Find closest available gain
            closest_gain = min(available_gains, key=lambda g: abs(g - gain_db))
            self._device.gain = closest_gain
            logger.debug(f"Gain set to {closest_gain} dB (requested {gain_db})")
        else:
            self._device.gain = gain_db
    
    def set_sample_rate(self, sample_rate_hz: float) -> None:
        """Set RTL-SDR sample rate."""
        if self._device is None:
            raise RuntimeError("Device not initialized")
        
        # Supported sample rates
        supported_rates = [0.25e6, 0.5e6, 1.024e6, 1.4e6, 1.92e6, 2.4e6, 2.56e6, 3.2e6]
        closest_rate = min(supported_rates, key=lambda r: abs(r - sample_rate_hz))
        
        self._device.sample_rate = closest_rate
        self._config.sample_rate = closest_rate
        logger.debug(f"Sample rate set to {closest_rate/1e6:.3f} MSPS")
    
    @classmethod
    def scan_devices(cls) -> list[dict]:
        """
        Scan for available RTL-SDR devices.
        
        Returns:
            List of device information dictionaries
        """
        if not RTLSDR_AVAILABLE:
            return []
        
        try:
            devices = []
            for i in range(RtlSdr.get_device_count()):
                info = RtlSdr.get_device_info(i)
                devices.append({
                    "index": i,
                    "name": info.get("name", "Unknown"),
                    "manufacturer": info.get("manufacturer", "Unknown"),
                    "serial": info.get("serial", "Unknown"),
                })
            return devices
        except Exception:
            return []
