"""
SDR Ground Station - RF Frontend Module

Hardware abstraction layer for RTL-SDR and ADALM-PLUTO devices.
Provides mock device support for CI testing without hardware.
"""

from .device_interface import ISDRDevice, DeviceConfig, DeviceStatus, DeviceType
from .rtl_sdr_wrapper import RTLSDRDevice
from .pluto_wrapper import PlutoDevice
from .mock_device import MockSDRDevice
from .calibration import CalibrationParams, calibrate_device

__all__ = [
    "ISDRDevice",
    "DeviceConfig",
    "DeviceStatus",
    "DeviceType",
    "RTLSDRDevice",
    "PlutoDevice",
    "MockSDRDevice",
    "CalibrationParams",
    "calibrate_device",
]
