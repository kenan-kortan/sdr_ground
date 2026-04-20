"""
TLE Parser and Validator

Two-Line Element set parsing and validation for satellite orbit data.
"""

import re
from dataclasses import dataclass
from typing import Optional
import logging

logger = logging.getLogger(__name__)


@dataclass
class TLE:
    """
    Two-Line Element set representation.
    
    Attributes:
        name: Satellite name/common designation
        line1: First TLE line (ephemeris reference epoch, mean motion, etc.)
        line2: Second TLE line (inclination, RAAN, eccentricity, etc.)
        norad_id: NORAD catalog number
        classification: Classification (U=Unclassified, C=Classified, S=Secret)
        epoch_year: Reference epoch year
        epoch_day: Reference epoch day of year
        mean_motion: Revolutions per day
        inclination: Orbital inclination (degrees)
        raan: Right Ascension of Ascending Node (degrees)
        eccentricity: Orbital eccentricity (decimal point assumed)
        arg_perigee: Argument of perigee (degrees)
        mean_anomaly: Mean anomaly at epoch (degrees)
    """
    name: str
    line1: str
    line2: str
    norad_id: int = 0
    classification: str = "U"
    epoch_year: int = 0
    epoch_day: float = 0.0
    mean_motion: float = 0.0
    inclination: float = 0.0
    raan: float = 0.0
    eccentricity: float = 0.0
    arg_perigee: float = 0.0
    mean_anomaly: float = 0.0
    
    def __post_init__(self) -> None:
        """Parse TLE lines to extract orbital elements."""
        self._parse_line1()
        self._parse_line2()
    
    def _parse_line1(self) -> None:
        """Parse TLE line 1."""
        line = self.line1.strip()
        if len(line) < 69:
            logger.warning(f"TLE line 1 too short: {line}")
            return
        
        try:
            self.norad_id = int(line[2:7])
            self.classification = line[7]
            
            # Epoch year (two digits)
            # TLE standard: years 57-99 are 1957-1999, years 00-56 are 2000-2056
            year_two = int(line[18:20])
            self.epoch_year = 1900 + year_two if year_two >= 57 else 2000 + year_two
            
            self.epoch_day = float(line[20:32])
            self.mean_motion = float(line[33:43])
            
        except (ValueError, IndexError) as e:
            logger.warning(f"Error parsing TLE line 1: {e}")
    
    def _parse_line2(self) -> None:
        """Parse TLE line 2."""
        line = self.line2.strip()
        if len(line) < 69:
            logger.warning(f"TLE line 2 too short: {line}")
            return
        
        try:
            self.inclination = float(line[8:16])
            self.raan = float(line[17:25])
            
            # Eccentricity (decimal point assumed at start)
            ecc_str = line[26:33].strip()
            self.eccentricity = float("0." + ecc_str) if ecc_str else 0.0
            
            self.arg_perigee = float(line[34:42])
            self.mean_anomaly = float(line[43:51])
            
        except (ValueError, IndexError) as e:
            logger.warning(f"Error parsing TLE line 2: {e}")
    
    def validate(self) -> bool:
        """
        Validate TLE format and checksums.
        
        Returns:
            True if TLE is valid, False otherwise
        """
        # Check line lengths
        if len(self.line1.strip()) < 69 or len(self.line2.strip()) < 69:
            return False
        
        # Verify checksums (column 69)
        if not self._verify_checksum(self.line1):
            logger.warning(f"TLE line 1 checksum mismatch")
            return False
        if not self._verify_checksum(self.line2):
            logger.warning(f"TLE line 2 checksum mismatch")
            return False
        
        # Basic sanity checks
        if not (0 <= self.inclination <= 180):
            logger.warning(f"Invalid inclination: {self.inclination}")
            return False
        if not (0 <= self.eccentricity < 1):
            logger.warning(f"Invalid eccentricity: {self.eccentricity}")
            return False
        if self.mean_motion <= 0:
            logger.warning(f"Invalid mean motion: {self.mean_motion}")
            return False
        
        return True
    
    @staticmethod
    def _verify_checksum(line: str) -> bool:
        """Verify TLE line checksum."""
        if len(line) < 69:
            return False
        
        checksum_char = line[68]
        if not checksum_char.isdigit():
            return False
        
        calculated = 0
        for char in line[:68]:
            if char.isdigit():
                calculated += int(char)
            elif char == '-':
                calculated += 1
            # Letters and other characters count as 0
        
        return (calculated % 10) == int(checksum_char)
    
    def __str__(self) -> str:
        """Return formatted TLE string."""
        return f"{self.name}\n{self.line1.strip()}\n{self.line2.strip()}"


def load_tle_file(filepath: str) -> list[TLE]:
    """
    Load TLEs from a file.
    
    Supports standard 3-line format (name + 2 TLE lines) or
    2-line format (just the TLE lines).
    
    Args:
        filepath: Path to TLE file
        
    Returns:
        List of parsed TLE objects
        
    Raises:
        FileNotFoundError: If file doesn't exist
        ValueError: If TLE format is invalid
    """
    tles = []
    
    with open(filepath, 'r') as f:
        lines = [line.strip() for line in f.readlines() if line.strip()]
    
    i = 0
    while i < len(lines):
        # Check if this is a name line or TLE line 1
        if lines[i].startswith('1 '):
            # 2-line format (no name)
            if i + 1 >= len(lines) or not lines[i+1].startswith('2 '):
                logger.warning(f"Incomplete TLE at line {i}")
                i += 1
                continue
            
            tle = TLE(
                name=f"Satellite_{i}",
                line1=lines[i],
                line2=lines[i+1]
            )
            if tle.validate():
                tles.append(tle)
            i += 2
            
        elif lines[i].startswith('2 '):
            # Orphaned line 2, skip
            logger.warning(f"Orphaned TLE line 2 at {i}")
            i += 1
            
        else:
            # Name line - expect 2 TLE lines following
            if i + 2 >= len(lines):
                break
            
            name = lines[i]
            line1 = lines[i+1]
            line2 = lines[i+2]
            
            if line1.startswith('1 ') and line2.startswith('2 '):
                tle = TLE(name=name, line1=line1, line2=line2)
                if tle.validate():
                    tles.append(tle)
                i += 3
            else:
                i += 1
    
    logger.info(f"Loaded {len(tles)} valid TLEs from {filepath}")
    return tles


# Common NOAA satellite TLEs (example - should be updated regularly)
NOAA_SATELLITES = {
    "NOAA 15": 25338,
    "NOAA 18": 28654,
    "NOAA 19": 33591,
    "METEOR-M 2": 40069,
    "METEOR-M 2-2": 43689,
}
