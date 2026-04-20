"""
ADALM-PLUTO Device Wrapper

Production wrapper for ADALM-PLUTO SDR using PyADI-IIO.
Implements the ISDRDevice interface for hardware abstraction.

Senior Engineer Rationale:
    - Pluto offers better dynamic range and TX capability vs RTL-SDR
    - Uses libiio backend for robust device communication
    - Supports higher sample rates (up to 61.44 MSPS)
"""

import numpy as np
from typing import Optional
import logging

from .device_interface import (
    ISDRDevice,
    DeviceConfig,
    DeviceStatus,
    DeviceType,
)

logger = logging.getLogger(__name__)

try:
    import adi  # type: ignore
    PLUTO_AVAILABLE = True
except ImportError:
    PLUTO_AVAILABLE = False
    logger.warning("PyADI-IIO not installed - Pluto device unavailable")


class PlutoDevice(ISDRDevice):
    """
    ADALM-PLUTO hardware device implementation.
    
    Provides superior performance compared to RTL-SDR:
        - Better noise figure (~5 dB vs ~15 dB)
        - Higher sample rates (up to 61.44 MSPS)
        - Full-duplex operation (TX + RX)
        - Better frequency stability
        
    Example usage:
        ```python
        config = DeviceConfig(
            device_type=DeviceType.PLUTO,
            sample_rate=2.4e6,
            center_frequency=137.625e6,
            gain=40.0
        )
        with PlutoDevice(config) as device:
            samples = device.read_samples(8192)
        ```
    """
    
    def __init__(self, config: DeviceConfig, uri: str = "ip:plutosdr.local") -> None:
        """
        Initialize Pluto device.
        
        Args:
            config: Device configuration parameters
            uri: Device URI (usb:, ip:, or serial)
            
        Raises:
            RuntimeError: If Pluto not found or initialization fails
        """
        if not PLUTO_AVAILABLE:
            raise RuntimeError("PyADI-IIO library not installed")
        
        super().__init__(config)
        self._uri = uri
        self._device: Optional[adi.Pluto] = None
    
    def _initialize_hardware(self) -> None:
        """Initialize Pluto hardware."""
        try:
            self._device = adi.Pluto(uri=self._uri)
            
            # Configure RX
            self._device.sample_rate = int(self._config.sample_rate)
            self._device.rx_rf_bandwidth = int(self._config.bandwidth or self._config.sample_rate)
            self._device.rx_lo = int(self._config.center_frequency)
            
            # Gain control
            if self._config.use_agc:
                self._device.gain_control_mode = "slow_attack"
            else:
                self._device.gain_control_mode = "manual"
                self._device.rx_hardwaregain = self._config.gain
            
            self._status = DeviceStatus.IDLE
            logger.info(f"Pluto initialized at {self._config.center_frequency/1e6:.3f} MHz")
            
        except Exception as e:
            logger.error(f"Failed to initialize Pluto: {e}")
            raise RuntimeError(f"Pluto initialization failed: {e}")
    
    def _cleanup_hardware(self) -> None:
        """Cleanup Pluto resources."""
        if self._device is not None:
            try:
                del self._device
            except Exception as e:
                logger.warning(f"Error releasing Pluto: {e}")
            finally:
                self._device = None
        self._status = DeviceStatus.IDLE
    
    def read_samples(self, num_samples: int) -> np.ndarray:
        """Read IQ samples from Pluto."""
        if self._device is None:
            raise RuntimeError("Pluto device not initialized")
        
        try:
            # Set buffer size
            self._device.rx_buffer_size = num_samples
            
            # Read samples (returns complex array)
            samples = self._device.rx().astype(np.complex64)
            
            # Apply calibration if available
            if self._calibration:
                samples = self._apply_calibration_correction(samples)
            
            return samples
            
        except Exception as e:
            logger.error(f"Pluto read error: {e}")
            raise RuntimeError(f"Sample read failed: {e}")
    
    def _apply_calibration_correction(self, samples: np.ndarray) -> np.ndarray:
        """Apply calibration corrections."""
        cal = self._calibration
        if cal is None:
            return samples
        
        samples -= (cal.dc_offset_i + 1j * cal.dc_offset_q)
        return samples
    
    def set_frequency(self, frequency_hz: float) -> None:
        """Set Pluto LO frequency."""
        if self._device is None:
            raise RuntimeError("Device not initialized")
        
        if not (325e6 <= frequency_hz <= 3800e6):
            raise ValueError(f"Frequency out of Pluto range: {frequency_hz}")
        
        self._device.rx_lo = int(frequency_hz)
        self._config.center_frequency = frequency_hz
    
    def set_gain(self, gain_db: float) -> None:
        """Set Pluto RX gain."""
        if self._device is None:
            raise RuntimeError("Device not initialized")
        
        self._device.gain_control_mode = "manual"
        self._device.rx_hardwaregain = gain_db
        self._config.gain = gain_db
    
    def set_sample_rate(self, sample_rate_hz: float) -> None:
        """Set Pluto sample rate."""
        if self._device is None:
            raise RuntimeError("Device not initialized")
        
        # Pluto supports 2.5 - 61.44 MSPS
        if not (2.5e6 <= sample_rate_hz <= 61.44e6):
            raise ValueError(f"Sample rate out of range: {sample_rate_hz}")
        
        self._device.sample_rate = int(sample_rate_hz)
        self._config.sample_rate = sample_rate_hz
        self._device.rx_rf_bandwidth = int(self._config.bandwidth or sample_rate_hz)
