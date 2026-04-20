"""
RF Frontend Calibration

Calibration routines for correcting hardware impairments:
- DC offset (I/Q imbalance)
- IQ gain/phase mismatch
- Noise floor characterization

Senior Engineer Rationale:
    - RTL-SDR devices exhibit significant DC offset at center frequency
    - Proper calibration improves demodulation SNR by 3-6 dB
    - Calibration should be performed at operating temperature
"""

import numpy as np
from typing import Tuple, Optional
import logging
import time

from .device_interface import ISDRDevice, CalibrationParams, DeviceStatus

logger = logging.getLogger(__name__)


def calibrate_dc_offset(
    device: ISDRDevice,
    num_samples: int = 100000,
    timeout_sec: float = 5.0
) -> Tuple[float, float]:
    """
    Estimate DC offset by averaging samples with no signal.
    
    Args:
        device: SDR device to calibrate
        num_samples: Number of samples to average
        timeout_sec: Maximum time to wait for samples
        
    Returns:
        Tuple of (dc_offset_i, dc_offset_q)
        
    Note:
        Should be performed with antenna disconnected or in shielded enclosure
    """
    device.start()
    samples = device.read_samples(num_samples)
    device.stop()
    
    dc_i = np.mean(samples.real)
    dc_q = np.mean(samples.imag)
    
    logger.info(f"DC offset calibrated: I={dc_i:.6f}, Q={dc_q:.6f}")
    return dc_i, dc_q


def calibrate_iq_balance(
    device: ISDRDevice,
    tone_frequency_hz: float,
    num_samples: int = 100000
) -> Tuple[float, float]:
    """
    Estimate IQ gain and phase imbalance using a known tone.
    
    Uses the image rejection ratio method:
    1. Inject single tone
    2. Measure image frequency component
    3. Calculate correction factors
    
    Args:
        device: SDR device to calibrate
        tone_frequency_hz: Known test tone frequency offset
        num_samples: Number of samples for analysis
        
    Returns:
        Tuple of (gain_correction, phase_correction_rad)
    """
    device.start()
    samples = device.read_samples(num_samples)
    device.stop()
    
    # FFT analysis
    fft = np.fft.fft(samples)
    freqs = np.fft.fftfreq(len(samples), 1/device.config.sample_rate)
    
    # Find tone and image peaks
    tone_idx = np.argmax(np.abs(fft[freqs > 0]))
    image_idx = np.argmax(np.abs(fft[freqs < 0]))
    
    tone_power = np.abs(fft[tone_idx]) ** 2
    image_power = np.abs(fft[image_idx]) ** 2
    
    # Calculate image rejection ratio
    irr_db = 10 * np.log10(tone_power / (image_power + 1e-12))
    
    # Estimate corrections (simplified model)
    if irr_db < 30:  # Poor image rejection
        gain_corr = 1.0 + 0.01 * (30 - irr_db)
        phase_corr = 0.05 * (30 - irr_db) * np.pi / 180
    else:
        gain_corr = 1.0
        phase_corr = 0.0
    
    logger.info(f"IQ balance: gain={gain_corr:.4f}, phase={phase_corr:.6f} rad, IRR={irr_db:.1f} dB")
    return gain_corr, phase_corr


def measure_noise_floor(
    device: ISDRDevice,
    num_samples: int = 100000,
    percentile: float = 10.0
) -> float:
    """
    Measure receiver noise floor.
    
    Uses percentile method to reject occasional interference:
    
    Args:
        device: SDR device to calibrate
        num_samples: Number of samples
        percentile: Percentile for noise estimate (reject outliers)
        
    Returns:
        Noise floor in dBFS
    """
    device.start()
    samples = device.read_samples(num_samples)
    device.stop()
    
    # Calculate instantaneous power
    power = np.abs(samples) ** 2
    
    # Use lower percentile to avoid interference spikes
    noise_power = np.percentile(power, percentile)
    noise_floor_dbfs = 10 * np.log10(noise_power + 1e-12)
    
    logger.info(f"Noise floor: {noise_floor_dbfs:.2f} dBFS (@{percentile}th percentile)")
    return noise_floor_dbfs


def calibrate_device(
    device: ISDRDevice,
    perform_iq_balance: bool = False,
    test_tone_hz: Optional[float] = None
) -> CalibrationParams:
    """
    Perform full device calibration.
    
    Args:
        device: SDR device to calibrate
        perform_iq_balance: Whether to calibrate IQ balance (requires tone)
        test_tone_hz: Test tone frequency for IQ balance calibration
        
    Returns:
        CalibrationParams with all measured values
        
    Raises:
        ValueError: If IQ balance requested without test tone
    """
    logger.info("Starting device calibration...")
    device._status = DeviceStatus.CALIBRATING
    
    try:
        # DC offset calibration
        dc_i, dc_q = calibrate_dc_offset(device)
        
        # Noise floor measurement
        noise_floor = measure_noise_floor(device)
        
        # IQ balance (optional)
        iq_gain = 1.0
        iq_phase = 0.0
        if perform_iq_balance:
            if test_tone_hz is None:
                raise ValueError("Test tone frequency required for IQ balance")
            iq_gain, iq_phase = calibrate_iq_balance(device, test_tone_hz)
        
        params = CalibrationParams(
            dc_offset_i=dc_i,
            dc_offset_q=dc_q,
            iq_balance_gain=iq_gain,
            iq_balance_phase=iq_phase,
            noise_floor_db=noise_floor,
            calibration_timestamp=time.time()
        )
        
        device.apply_calibration(params)
        logger.info("Calibration complete")
        return params
        
    finally:
        device._status = DeviceStatus.IDLE
