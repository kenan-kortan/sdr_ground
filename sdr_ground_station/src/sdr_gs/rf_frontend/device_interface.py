"""
Device Interface Definitions

Abstract base classes and dataclasses defining the contract for SDR hardware devices.
Enables swapping between RTL-SDR, Pluto, and mock devices without code changes.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum, auto
from typing import Optional, Tuple
import numpy as np


class DeviceType(Enum):
    """Supported SDR device types."""
    RTLSDR = auto()
    PLUTO = auto()
    MOCK = auto()


class DeviceStatus(Enum):
    """Device operational status."""
    IDLE = auto()
    RUNNING = auto()
    ERROR = auto()
    CALIBRATING = auto()


@dataclass
class DeviceConfig:
    """
    Configuration parameters for SDR device initialization.
    
    Attributes:
        device_type: Type of SDR device to use
        sample_rate: Sample rate in Hz (e.g., 2.4e6 for RTL-SDR)
        center_frequency: Center frequency in Hz (e.g., 137.625e6 for NOAA)
        gain: RF gain in dB (device-dependent range)
        bandwidth: Baseband bandwidth in Hz (0 for auto)
        ppm_correction: Frequency correction in PPM for crystal drift
        buffer_size: Number of samples per read batch
        use_agc: Enable automatic gain control if available
    """
    device_type: DeviceType
    sample_rate: float = 2.4e6
    center_frequency: float = 137.625e6
    gain: float = 40.0
    bandwidth: float = 0.0
    ppm_correction: float = 0.0
    buffer_size: int = 8192
    use_agc: bool = False
    
    def __post_init__(self) -> None:
        """Validate configuration parameters."""
        if self.sample_rate <= 0:
            raise ValueError(f"Sample rate must be positive, got {self.sample_rate}")
        if self.center_frequency <= 0:
            raise ValueError(f"Frequency must be positive, got {self.center_frequency}")
        if not (0 <= self.gain <= 100):
            raise ValueError(f"Gain must be between 0-100 dB, got {self.gain}")


@dataclass
class CalibrationParams:
    """
    Calibration parameters for correcting hardware impairments.
    
    Attributes:
        dc_offset_i: DC offset correction for I channel
        dc_offset_q: DC offset correction for Q channel
        iq_balance_gain: Gain imbalance correction factor
        iq_balance_phase: Phase imbalance correction in radians
        noise_floor_db: Measured noise floor in dBFS
        calibration_timestamp: Unix timestamp of calibration
    """
    dc_offset_i: float = 0.0
    dc_offset_q: float = 0.0
    iq_balance_gain: float = 1.0
    iq_balance_phase: float = 0.0
    noise_floor_db: float = -90.0
    calibration_timestamp: float = 0.0


class ISDRDevice(ABC):
    """
    Abstract base class for SDR hardware devices.
    
    This interface defines the contract that all SDR device implementations
    must follow, enabling hardware-agnostic signal processing pipelines.
    
    Example usage:
        ```python
        config = DeviceConfig(device_type=DeviceType.RTLSDR)
        with RTLSDRDevice(config) as device:
            device.set_frequency(137.625e6)
            samples = device.read_samples(8192)
        ```
    """
    
    def __init__(self, config: DeviceConfig) -> None:
        """
        Initialize SDR device with given configuration.
        
        Args:
            config: Device configuration parameters
            
        Raises:
            RuntimeError: If device initialization fails
        """
        self._config = config
        self._status = DeviceStatus.IDLE
        self._calibration: Optional[CalibrationParams] = None
    
    @abstractmethod
    def _initialize_hardware(self) -> None:
        """
        Initialize the underlying hardware device.
        
        This method should handle device-specific initialization logic
        such as USB connection, FPGA configuration, or driver setup.
        
        Raises:
            RuntimeError: If hardware initialization fails
        """
        pass
    
    @abstractmethod
    def _cleanup_hardware(self) -> None:
        """
        Release hardware resources and close device connection.
        
        This method should ensure proper cleanup even if errors occurred
        during operation.
        """
        pass
    
    @abstractmethod
    def read_samples(self, num_samples: int) -> np.ndarray:
        """
        Read complex IQ samples from the device.
        
        Args:
            num_samples: Number of complex samples to read
            
        Returns:
            Complex numpy array of shape (num_samples,) with dtype=np.complex64
            
        Raises:
            RuntimeError: If device is not running or read fails
            TimeoutError: If read operation times out
        """
        pass
    
    @abstractmethod
    def set_frequency(self, frequency_hz: float) -> None:
        """
        Set the device center frequency.
        
        Args:
            frequency_hz: New center frequency in Hz
            
        Raises:
            ValueError: If frequency is out of device range
            RuntimeError: If device is not initialized
        """
        pass
    
    @abstractmethod
    def set_gain(self, gain_db: float) -> None:
        """
        Set the device RF gain.
        
        Args:
            gain_db: New gain value in dB
            
        Raises:
            ValueError: If gain is out of device range
            RuntimeError: If device is not initialized
        """
        pass
    
    @abstractmethod
    def set_sample_rate(self, sample_rate_hz: float) -> None:
        """
        Set the device sample rate.
        
        Args:
            sample_rate_hz: New sample rate in Hz
            
        Raises:
            ValueError: If sample rate is unsupported
            RuntimeError: If device is not initialized
        """
        pass
    
    @property
    def config(self) -> DeviceConfig:
        """Get current device configuration."""
        return self._config
    
    @property
    def status(self) -> DeviceStatus:
        """Get current device status."""
        return self._status
    
    @property
    def calibration(self) -> Optional[CalibrationParams]:
        """Get calibration parameters if available."""
        return self._calibration
    
    def apply_calibration(self, params: CalibrationParams) -> None:
        """
        Apply calibration parameters to correct hardware impairments.
        
        Args:
            params: Calibration parameters to apply
        """
        self._calibration = params
    
    def start(self) -> None:
        """Start the device streaming."""
        if self._status == DeviceStatus.RUNNING:
            return
        self._status = DeviceStatus.RUNNING
    
    def stop(self) -> None:
        """Stop the device streaming."""
        if self._status != DeviceStatus.RUNNING:
            return
        self._status = DeviceStatus.IDLE
    
    def __enter__(self) -> "ISDRDevice":
        """Context manager entry - initialize device."""
        self._initialize_hardware()
        return self
    
    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        """Context manager exit - cleanup device."""
        self.stop()
        self._cleanup_hardware()
    
    def calibrate_noise_floor(self, num_samples: int = 100000) -> float:
        """
        Measure the device noise floor for AGC and SNR estimation.
        
        Args:
            num_samples: Number of samples to average
            
        Returns:
            Noise floor estimate in dBFS
        """
        samples = self.read_samples(num_samples)
        power = np.mean(np.abs(samples) ** 2)
        noise_floor_dbfs = 10 * np.log10(power + 1e-12)
        
        if self._calibration:
            self._calibration.noise_floor_db = noise_floor_dbfs
        
        return noise_floor_dbfs
