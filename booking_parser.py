# parser for extracting library booking details from email text

import re
from datetime import datetime
from typing import Optional, Dict, List
import logging

logger = logging.getLogger(__name__)


class BookingDetails:
    # holds the parsed booking info
    
    def __init__(self, room: str, date: str, start_time: str, end_time: str,
                 start_datetime: str, end_datetime: str):
        # store all the booking details
        self.room = room
        self.date = date
        self.start_time = start_time
        self.end_time = end_time
        self.start_datetime = start_datetime
        self.end_datetime = end_datetime
    
    def to_dict(self) -> Dict[str, str]:
        # convert to dictionary for easy serialization
        return {
            "room": self.room,
            "date": self.date,
            "start_time": self.start_time,
            "end_time": self.end_time,
            "start_datetime": self.start_datetime,
            "end_datetime": self.end_datetime
        }
    
    def __repr__(self):
        return f"BookingDetails(room={self.room}, date={self.date}, {self.start_time}-{self.end_time})"


def parse_booking_email(email_text: str) -> Optional[BookingDetails]:
    # parse email text to extract room number, date, and time
    try:
        # find room number like LIB-861 or LIB-661B
        room_match = re.search(r'\b(LIB-\d+[A-Z]?)\b', email_text, re.IGNORECASE)
        if not room_match:
            logger.warning("Could not find room number in email")
            return None
        
        room = room_match.group(1).upper()
        logger.debug(f"Found room: {room}")
        
        # try to find date in format "on Month DD, YYYY"
        date_str = None
        date_match = re.search(r'\bon\s+(\w+)\s+(\d{1,2}),\s+(\d{4})', email_text, re.IGNORECASE)
        if date_match:
            month_name, day, year = date_match.groups()
            # map month names to numbers
            months = {
                'january': '01', 'jan': '01',
                'february': '02', 'feb': '02',
                'march': '03', 'mar': '03',
                'april': '04', 'apr': '04',
                'may': '05',
                'june': '06', 'jun': '06',
                'july': '07', 'jul': '07',
                'august': '08', 'aug': '08',
                'september': '09', 'sep': '09', 'sept': '09',
                'october': '10', 'oct': '10',
                'november': '11', 'nov': '11',
                'december': '12', 'dec': '12'
            }
            month_num = months.get(month_name.lower())
            if month_num:
                date_str = f"{year}-{month_num}-{day.zfill(2)}"
        
        # try dd/mm/yyyy format if above didn't work
        if not date_str:
            date_match = re.search(r'(\d{1,2})[/\-](\d{1,2})[/\-](\d{4})', email_text)
            if date_match:
                month, day, year = date_match.groups()
                date_str = f"{year}-{month.zfill(2)}-{day.zfill(2)}"
        
        if not date_str:
            logger.warning("Could not find date in email")
            return None
        
        logger.debug(f"Found date: {date_str}")
        
        # find time range like "10:00 AM - 11:30 AM" or "14:00-15:30"
        time_match = re.search(
            r'(\d{1,2}):(\d{2})\s*(a\.?m\.?|p\.?m\.?)?\s*[-–~]\s*(\d{1,2}):(\d{2})\s*(a\.?m\.?|p\.?m\.?)?',
            email_text,
            re.IGNORECASE
        )
        
        if not time_match:
            logger.warning("Could not find time range in email")
            return None
        
        # extract time parts
        start_hour = int(time_match.group(1))
        start_min = time_match.group(2)
        start_period = time_match.group(3)
        end_hour = int(time_match.group(4))
        end_min = time_match.group(5)
        end_period = time_match.group(6)
        
        # build time strings
        start_time = f"{start_hour:02d}:{start_min}"
        end_time = f"{end_hour:02d}:{end_min}"
        
        if start_period:
            start_time = convert_to_24_hour(start_time, start_period.upper().replace(".", ""))
        
        if end_period:
            end_time = convert_to_24_hour(end_time, end_period.upper().replace(".", ""))
        
        logger.debug(f"Found time: {start_time} - {end_time}")
        
        # combine date and time into iso format
        start_datetime = f"{date_str}T{start_time}:00"
        end_datetime = f"{date_str}T{end_time}:00"
        
        booking = BookingDetails(
            room=room,
            date=date_str,
            start_time=start_time,
            end_time=end_time,
            start_datetime=start_datetime,
            end_datetime=end_datetime
        )
        
        logger.info(f"Successfully parsed booking: {booking}")
        return booking
        
    except Exception as e:
        logger.error(f"Error parsing booking email: {e}")
        return None


def parse_booking_emails(email_text: str) -> List[BookingDetails]:
    # parse all booking slots in one email (handles forwarded bundles)
    bookings: List[BookingDetails] = []
    try:
        # pattern like: "booking LIB-859 between 02:00pm-02:30pm on January 12, 2026"
        pattern = re.compile(
            r"\b(LIB-\d+[A-Z]?)\b[^\n]*?between\s+(\d{1,2}:\d{2})\s*(a\.?(?:m)?|p\.?(?:m)?)?\s*[-–~]\s*(\d{1,2}:\d{2})\s*(a\.?(?:m)?|p\.?(?:m)?)?\s+on\s+([A-Za-z]+)\s+(\d{1,2}),\s+(\d{4})",
            re.IGNORECASE,
        )

        months = {
            'january': '01', 'jan': '01',
            'february': '02', 'feb': '02',
            'march': '03', 'mar': '03',
            'april': '04', 'apr': '04',
            'may': '05',
            'june': '06', 'jun': '06',
            'july': '07', 'jul': '07',
            'august': '08', 'aug': '08',
            'september': '09', 'sep': '09', 'sept': '09',
            'october': '10', 'oct': '10',
            'november': '11', 'nov': '11',
            'december': '12', 'dec': '12',
        }

        for m in pattern.finditer(email_text):
            room = m.group(1).upper()
            start_time_raw = m.group(2)
            start_period = m.group(3)
            end_time_raw = m.group(4)
            end_period = m.group(5)
            month_name = m.group(6)
            day = m.group(7)
            year = m.group(8)

            month_num = months.get(month_name.lower())
            if not month_num:
                continue

            date_str = f"{year}-{month_num}-{day.zfill(2)}"

            start_time = start_time_raw
            end_time = end_time_raw

            if start_period:
                start_time = convert_to_24_hour(start_time, start_period.upper().replace(".", ""))
            if end_period:
                end_time = convert_to_24_hour(end_time, end_period.upper().replace(".", ""))

            start_datetime = f"{date_str}T{start_time}:00"
            end_datetime = f"{date_str}T{end_time}:00"

            booking = BookingDetails(
                room=room,
                date=date_str,
                start_time=start_time,
                end_time=end_time,
                start_datetime=start_datetime,
                end_datetime=end_datetime,
            )
            bookings.append(booking)

        # fallback: if nothing matched, try the single-parser
        if not bookings:
            single = parse_booking_email(email_text)
            if single:
                bookings.append(single)

        if bookings:
            logger.info(f"parsed {len(bookings)} booking(s) from email")
        else:
            logger.warning("could not find any bookings in email")

        return bookings
    except Exception as e:
        logger.error(f"Error parsing bookings: {e}")
        return bookings


def convert_to_24_hour(time_str: str, period: str) -> str:
    # convert 12-hour time format to 24-hour
    hours, minutes = map(int, time_str.split(":"))
    
    if period == "PM" and hours != 12:
        hours += 12
    elif period == "AM" and hours == 12:
        hours = 0
    
    return f"{hours:02d}:{minutes:02d}"
