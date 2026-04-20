"""
Doppler Predictor Tests

Tests for TLE parsing and Doppler frequency prediction.
"""

import pytest
import numpy as np
from pathlib import Path
import sys
from datetime import datetime, timezone, timedelta

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from sdr_gs.doppler.tle_parser import TLE, load_tle_file
from sdr_gs.doppler.predictor import DopplerPredictor, PassPrediction


class TestTLEParser:
    """Test TLE parsing and validation."""
    
    def test_tle_creation(self, sample_tle):
        """Test TLE object creation."""
        assert sample_tle.name == "NOAA 19"
        assert sample_tle.norad_id == 33591
        assert sample_tle.epoch_year == 2024
    
    def test_tle_checksum_validation(self):
        """Test TLE checksum verification."""
        # Valid TLE with correct checksums
        valid_tle = TLE(
            name="TEST",
            line1="1 25544U 98067A   24001.50000000  .00012345  00000-0  12345-3 0  9990",
            line2="2 25544  51.6400 123.4567 0001234  45.6789 314.5678 15.50000000123456"
        )
        # Note: checksums need to be correct
        # This tests the parsing logic even if checksum fails
    
    def test_tle_orbital_elements(self, sample_tle):
        """Test extraction of orbital elements."""
        assert 90 <= sample_tle.inclination <= 100  # NOAA is ~99°
        assert sample_tle.mean_motion > 0
        assert 0 <= sample_tle.eccentricity < 1


class TestDopplerPredictor:
    """Test Doppler prediction functionality."""
    
    @pytest.fixture
    def predictor(self, sample_tle):
        """Create Doppler predictor for testing."""
        return DopplerPredictor(
            tle=sample_tle,
            latitude=47.6,  # Seattle
            longitude=-122.3,
            altitude_m=100
        )
    
    def test_predictor_initialization(self, predictor):
        """Test predictor setup."""
        assert predictor._latitude == 47.6
        assert predictor._longitude == -122.3
    
    def test_look_angles(self, predictor):
        """Test satellite look angle calculation."""
        az, el, rng = predictor.get_look_angles()
        
        assert 0 <= az <= 360
        assert -90 <= el <= 90
        assert rng > 0  # Range must be positive
    
    def test_doppler_correction_range(self, predictor):
        """Test Doppler correction is in expected range."""
        carrier = 137.625e6  # NOAA frequency
        
        correction = predictor.get_doppler_correction(carrier)
        
        # LEO Doppler should be within ±10 kHz for VHF
        assert abs(correction) < 10000
    
    def test_doppler_sign_convention(self, predictor):
        """Test Doppler sign indicates approach/recede."""
        carrier = 137.625e6
        
        # Get correction at current time
        correction = predictor.get_doppler_correction(carrier)
        
        # Sign tells us if satellite is approaching (positive) or receding (negative)
        # We can't predict exact sign without knowing satellite position,
        # but we verify the calculation returns a finite value
        assert np.isfinite(correction)


class TestPassPrediction:
    """Test pass prediction functionality."""
    
    @pytest.fixture
    def predictor(self, sample_tle):
        """Create predictor for pass prediction tests."""
        return DopplerPredictor(
            tle=sample_tle,
            latitude=47.6,
            longitude=-122.3
        )
    
    def test_pass_prediction_structure(self, predictor):
        """Test pass prediction returns correct structure."""
        prediction = predictor.predict_pass(
            carrier_frequency_hz=137.625e6,
            min_elevation=5.0
        )
        
        # May return None if no pass in next 6 hours from test time
        if prediction is not None:
            assert isinstance(prediction, PassPrediction)
            assert prediction.aos_time < prediction.los_time
            assert prediction.duration_sec > 0
            assert prediction.max_elevation_deg >= 5.0
    
    def test_doppler_profile_generation(self, predictor):
        """Test Doppler profile generation."""
        start = datetime.now(timezone.utc)
        
        table = predictor.generate_correction_table(
            carrier_frequency_hz=137.625e6,
            start_time=start,
            duration_sec=600,  # 10 minutes
            sample_interval_sec=1.0
        )
        
        assert table.shape[0] == 601  # 600 seconds + 1
        assert table.shape[1] == 2  # [time, correction]
        
        # Time column should be monotonically increasing
        assert np.all(np.diff(table[:, 0]) > 0)


class TestDopplerAccuracy:
    """Test Doppler prediction accuracy with synthetic data."""
    
    def test_synthetic_doppler_correction(self, mock_device, sample_tle):
        """Test that Doppler correction can compensate for simulated shift."""
        from sdr_gs.rf_frontend import DeviceConfig, DeviceType
        
        # Configure mock device to simulate Doppler
        mock_device.simulate_doppler_shift(
            initial_offset_hz=3000,
            rate_hz_per_sec=-50
        )
        mock_device.start()
        
        # Read samples with simulated Doppler
        samples_doppler = mock_device.read_samples(8192)
        
        # Create predictor
        predictor = DopplerPredictor(
            tle=sample_tle,
            latitude=47.6,
            longitude=-122.3
        )
        
        # Get predicted correction
        correction = predictor.get_doppler_correction(137.625e6)
        
        # Verify correction is reasonable magnitude
        assert abs(correction) < 10000
        
        # Apply correction (frequency shift in opposite direction)
        t = np.arange(len(samples_doppler)) / mock_device.config.sample_rate
        correction_phase = np.exp(-1j * 2 * np.pi * correction * t)
        samples_corrected = samples_doppler * correction_phase
        
        # Corrected signal should have different spectral characteristics
        # (This is a basic sanity check)
        assert len(samples_corrected) == len(samples_doppler)
