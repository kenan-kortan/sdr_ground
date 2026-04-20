"""
Doppler Frequency Predictor

TLE-based satellite orbit propagation using skyfield for precise
Doppler shift prediction during satellite passes.

Senior Engineer Rationale:
    - Predictive Doppler correction is preferred over PLL for LEO satellites
      due to rapid frequency changes (>1 kHz/sec at AOS/LOS)
    - Skyfield provides high-precision SGP4 propagation with proper
      atmospheric refraction corrections
    - Open-loop correction avoids PLL lock acquisition delays
"""

from dataclasses import dataclass, field
from typing import Optional, Tuple, List
import numpy as np
import logging
from datetime import datetime, timezone

try:
    from skyfield.api import load, EarthSatellite, wgs84  # type: ignore
    SKYFIELD_AVAILABLE = True
except ImportError:
    SKYFIELD_AVAILABLE = False
    logging.warning("Skyfield not installed - Doppler prediction unavailable")

from .tle_parser import TLE

logger = logging.getLogger(__name__)


@dataclass
class PassPrediction:
    """
    Satellite pass prediction data.
    
    Attributes:
        aos_time: Acquisition of Signal time (UTC)
        los_time: Loss of Signal time (UTC)
        max_elevation_time: Time of maximum elevation
        max_elevation_deg: Maximum elevation angle in degrees
        duration_sec: Pass duration in seconds
        doppler_profile: Array of (timestamp, freq_offset_hz) tuples
    """
    aos_time: datetime
    los_time: datetime
    max_elevation_time: datetime
    max_elevation_deg: float
    duration_sec: float
    doppler_profile: List[Tuple[datetime, float]] = field(default_factory=list)
    
    @property
    def max_doppler_hz(self) -> float:
        """Maximum absolute Doppler shift during pass."""
        if not self.doppler_profile:
            return 0.0
        return max(abs(offset) for _, offset in self.doppler_profile)


class DopplerPredictor:
    """
    Predict Doppler shift for satellite passes using TLE data.
    
    This class uses the SGP4 propagator via skyfield to compute precise
    satellite positions and velocities, then calculates the expected
    Doppler frequency shift at the observer's location.
    
    The Doppler shift is calculated as:
        f_doppler = -f_carrier * (v_radial / c)
    
    where v_radial is the radial velocity component along the line-of-sight.
    
    Example usage:
        ```python
        tle = TLE(name="NOAA 19", line1=line1, line2=line2)
        predictor = DopplerPredictor(tle, latitude=47.6, longitude=-122.3)
        
        # Get frequency correction at current time
        correction_hz = predictor.get_doppler_correction(137.625e6)
        
        # Predict full pass
        prediction = predictor.predict_pass(137.625e6, min_elevation=10.0)
        ```
    """
    
    # Speed of light (m/s)
    C = 299_792_458.0
    
    def __init__(
        self,
        tle: TLE,
        latitude: float,
        longitude: float,
        altitude_m: float = 0.0
    ) -> None:
        """
        Initialize Doppler predictor.
        
        Args:
            tle: Satellite TLE data
            latitude: Observer latitude in degrees (-90 to 90)
            longitude: Observer longitude in degrees (-180 to 180)
            altitude_m: Observer altitude in meters
            
        Raises:
            ValueError: If coordinates are invalid
            ImportError: If skyfield is not available
        """
        if not SKYFIELD_AVAILABLE:
            raise ImportError("skyfield package required for Doppler prediction")
        
        if not (-90 <= latitude <= 90):
            raise ValueError(f"Invalid latitude: {latitude}")
        if not (-180 <= longitude <= 180):
            raise ValueError(f"Invalid longitude: {longitude}")
        
        self._tle = tle
        self._latitude = latitude
        self._longitude = longitude
        self._altitude_m = altitude_m
        
        # Create skyfield objects
        self._satellite = EarthSatellite(tle.line1, tle.line2, tle.name)
        self._observer = wgs84.latlon(latitude, longitude, altitude_m)
        
        # Load timescale
        self._ts = load.timescale()
        
        logger.info(
            f"Doppler predictor initialized for {tle.name} "
            f"at ({latitude:.2f}, {longitude:.2f})"
        )
    
    def get_doppler_correction(
        self,
        carrier_frequency_hz: float,
        at_time: Optional[datetime] = None
    ) -> float:
        """
        Calculate Doppler frequency correction at given time.
        
        Args:
            carrier_frequency_hz: Carrier frequency in Hz (e.g., 137.625e6)
            at_time: Time for calculation (defaults to now)
            
        Returns:
            Frequency correction in Hz (add to LO to compensate)
            
        Note:
            Positive correction means satellite is approaching (blue shift)
            Negative correction means satellite is receding (red shift)
        """
        if at_time is None:
            at_time = datetime.now(timezone.utc)
        
        # Convert to skyfield time
        t = self._ts.from_datetime(at_time)
        
        # Get satellite position relative to observer
        difference = self._satellite - self._observer
        geometry = difference.at(t)
        
        # Get range rate (radial velocity in km/s)
        # Skyfield 1.46+ uses .velocity.km_per_s attribute
        try:
            # Try newer skyfield API first
            range_rate_km_s = geometry.velocity.km_per_s
            # Project onto line-of-sight unit vector
            pos = geometry.position.km
            range_km = np.sqrt(pos[0]**2 + pos[1]**2 + pos[2]**2)
            los_unit = pos / range_km
            range_rate_km_s = np.dot(range_rate_km_s, los_unit)
        except AttributeError:
            # Fallback for older skyfield versions
            try:
                range_rate_km_s = geometry.range_rate().km_per_s
            except AttributeError:
                # If no range_rate method, estimate from position change
                logger.warning("Using approximate Doppler calculation")
                dt = 0.1  # 100ms delta
                t2 = self._ts.from_datetime(at_time + timedelta(seconds=dt))
                geom2 = difference.at(t2)
                r1 = geometry.position.km
                r2 = geom2.position.km
                range_rate_km_s = (np.linalg.norm(r2) - np.linalg.norm(r1)) / dt
        
        # Calculate Doppler shift
        # f_observed = f_carrier * (1 - v_radial/c)
        # correction = f_carrier - f_observed = f_carrier * v_radial / c
        doppler_hz = carrier_frequency_hz * (range_rate_km_s * 1000) / self.C
        
        return doppler_hz
    
    def get_look_angles(
        self,
        at_time: Optional[datetime] = None
    ) -> Tuple[float, float, float]:
        """
        Get satellite look angles (azimuth, elevation, range).
        
        Args:
            at_time: Time for calculation (defaults to now)
            
        Returns:
            Tuple of (azimuth_deg, elevation_deg, range_km)
        """
        if at_time is None:
            at_time = datetime.now(timezone.utc)
        
        t = self._ts.from_datetime(at_time)
        difference = self._satellite - self._observer
        geometry = difference.at(t)
        
        alt, az, distance = geometry.altaz()
        
        return (
            az.degrees % 360,
            alt.degrees,
            distance.km
        )
    
    def predict_pass(
        self,
        carrier_frequency_hz: float,
        start_time: Optional[datetime] = None,
        end_time: Optional[datetime] = None,
        min_elevation: float = 5.0,
        time_step_sec: float = 1.0
    ) -> Optional[PassPrediction]:
        """
        Predict a complete satellite pass with Doppler profile.
        
        Args:
            carrier_frequency_hz: Carrier frequency in Hz
            start_time: Search start time (defaults to now)
            end_time: Search end time (defaults to +6 hours)
            min_elevation: Minimum elevation for AOS/LOS in degrees
            time_step_sec: Time step for Doppler profile in seconds
            
        Returns:
            PassPrediction object or None if no pass found
        """
        from datetime import timedelta
        
        if start_time is None:
            start_time = datetime.now(timezone.utc)
        if end_time is None:
            end_time = start_time + timedelta(hours=6)
        
        # Find AOS/LOS times using skyfield's find_events
        t_start = self._ts.from_datetime(start_time)
        t_end = self._ts.from_datetime(end_time)
        
        # Find rise/set times
        events = self._satellite.find_events(
            self._observer, t_start, t_end, min_elevation
        )
        
        # Skyfield returns tuple of (times_array, event_types_array)
        if len(events) < 2 or len(events[0]) == 0:
            logger.warning("No satellite pass found in time window")
            return None
        
        times_array, types_array = events[0], events[1]
        
        if len(times_array) == 0:
            logger.warning("No satellite pass found in time window")
            return None
        
        # First event should be rise (AOS), type 0 = rise, 1 = culminate, 2 = set
        aos_time = None
        los_time = None
        max_el_time = None
        max_el = 0.0
        
        for i, (event_time, event_type) in enumerate(zip(times_array, types_array)):
            t_dt = event_time.utc_datetime()
            
            if event_type == 0:  # Rise
                if aos_time is None:
                    aos_time = t_dt
            elif event_type == 1:  # Culmination (max elevation)
                el = self.get_look_angles(t_dt)[1]
                if el > max_el:
                    max_el = el
                    max_el_time = t_dt
            elif event_type == 2:  # Set
                if aos_time is not None and los_time is None:
                    los_time = t_dt
                    break
        
        if aos_time is None or los_time is None:
            return None
        
        duration = (los_time - aos_time).total_seconds()
        
        # Generate Doppler profile
        doppler_profile = []
        current = aos_time
        while current <= los_time:
            offset = self.get_doppler_correction(carrier_frequency_hz, current)
            doppler_profile.append((current, offset))
            current += timedelta(seconds=time_step_sec)
        
        prediction = PassPrediction(
            aos_time=aos_time,
            los_time=los_time,
            max_elevation_time=max_el_time or aos_time,
            max_elevation_deg=max_el,
            duration_sec=duration,
            doppler_profile=doppler_profile
        )
        
        logger.info(
            f"Pass predicted: AOS={aos_time}, LOS={los_time}, "
            f"MaxEl={max_el:.1f}°, Duration={duration:.0f}s"
        )
        
        return prediction
    
    def generate_correction_table(
        self,
        carrier_frequency_hz: float,
        start_time: datetime,
        duration_sec: float,
        sample_interval_sec: float = 0.1
    ) -> np.ndarray:
        """
        Generate time-indexed Doppler correction table.
        
        Useful for real-time lookup during signal processing.
        
        Args:
            carrier_frequency_hz: Carrier frequency in Hz
            start_time: Start time for corrections
            duration_sec: Duration in seconds
            sample_interval_sec: Time between samples
            
        Returns:
            Numpy array of shape (N, 2) with columns [time_offset_sec, correction_hz]
        """
        from datetime import timedelta
        
        num_samples = int(duration_sec / sample_interval_sec) + 1
        corrections = np.zeros((num_samples, 2))
        
        for i in range(num_samples):
            t = start_time + timedelta(seconds=i * sample_interval_sec)
            corrections[i, 0] = i * sample_interval_sec
            corrections[i, 1] = self.get_doppler_correction(carrier_frequency_hz, t)
        
        return corrections
