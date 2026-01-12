# google calendar client for managing library booking events

from google.oauth2.credentials import Credentials
from google.oauth2 import service_account
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from typing import Optional, List, Dict, Any
import logging

from booking_parser import BookingDetails

logger = logging.getLogger(__name__)


class CalendarClient:
    # handles calendar api calls and event merging logic
    
    def __init__(self, client_id: str, client_secret: str, refresh_token: str,
                 calendar_id: str, timezone: str = "America/Toronto",
                 use_service_account: bool = False, service_account_key_file: Optional[str] = None):
        # set up oauth credentials and calendar service
        self.calendar_id = calendar_id
        self.timezone = timezone
        
        self.use_service_account = use_service_account and bool(service_account_key_file)

        if self.use_service_account:
            # use service account (requires calendar sharing to the svc account email)
            self.credentials = service_account.Credentials.from_service_account_file(
                service_account_key_file,
                scopes=['https://www.googleapis.com/auth/calendar']
            )
            logger.info("Using service account credentials")
            logger.info(f"Service account email: {self.credentials.service_account_email}")
        else:
            # create oauth credentials (refresh token flow)
            self.credentials = Credentials(
                None,
                refresh_token=refresh_token,
                token_uri="https://oauth2.googleapis.com/token",
                client_id=client_id,
                client_secret=client_secret
            )
            logger.info("Using user OAuth credentials (refresh token)")
        
        # build the calendar api service
        self.service = build('calendar', 'v3', credentials=self.credentials)
        logger.info(f"Calendar client initialized for calendar: {calendar_id}")

        # sanity check calendar access early to surface 404s with guidance
        self._assert_calendar_access()
    
    def add_or_merge_booking(self, booking: BookingDetails) -> Dict[str, Any]:
        # add booking to calendar or merge with existing events
        # merges overlapping bookings and extends adjacent ones
        try:
            tz = ZoneInfo(self.timezone)
            # Parse booking datetimes
            start_dt = datetime.fromisoformat(booking.start_datetime)
            end_dt = datetime.fromisoformat(booking.end_datetime)

            # ensure timezone-aware datetimes for API
            if start_dt.tzinfo is None:
                start_dt = start_dt.replace(tzinfo=tz)
            if end_dt.tzinfo is None:
                end_dt = end_dt.replace(tzinfo=tz)
            
            # add padding to search window to catch adjacent events
            pad_minutes = 15
            search_start = (start_dt - timedelta(minutes=pad_minutes)).isoformat()
            search_end = (end_dt + timedelta(minutes=pad_minutes)).isoformat()
            
            logger.info(f"Searching for existing events for room {booking.room} "
                       f"between {search_start} and {search_end}")
            
            # look for events in the time window
            events_result = self.service.events().list(
                calendarId=self.calendar_id,
                timeMin=search_start,
                timeMax=search_end,
                singleEvents=True,
                orderBy='startTime'
            ).execute()
            
            events = events_result.get('items', [])
            
            # only look at events for the same room
            same_room_events = [e for e in events if e.get('summary') == booking.room]
            
            logger.info(f"Found {len(same_room_events)} same-room event(s)")
            
            # check for overlapping/adjacent events and merge accordingly
            overlapping = self._find_overlapping_event(same_room_events, start_dt, end_dt)
            if overlapping:
                return self._merge_with_overlapping(overlapping, booking, start_dt, end_dt)
            
            # check if an event ends exactly when new booking starts
            ends_at_start = self._find_adjacent_end(same_room_events, start_dt)
            if ends_at_start:
                return self._extend_previous_event(ends_at_start, booking, end_dt)
            
            # check if an event starts exactly when new booking ends
            starts_at_end = self._find_adjacent_start(same_room_events, end_dt)
            if starts_at_end:
                return self._extend_next_event(starts_at_end, booking, start_dt)
            
            # no conflicts found, create new event
            return self._create_new_event(booking, start_dt, end_dt)
            
        except HttpError as e:
            logger.error(f"Google Calendar API error: {e}")
            return {
                "success": False,
                "error": f"Calendar API error: {str(e)}"
            }
        except Exception as e:
            logger.error(f"Error adding/merging booking: {e}")
            return {
                "success": False,
                "error": str(e)
            }

    def _assert_calendar_access(self) -> None:
        """Validate that the calendar is reachable with current credentials."""
        try:
            self.service.calendars().get(calendarId=self.calendar_id).execute()
        except HttpError as e:
            # Provide clearer guidance for 404/403
            status = getattr(e, 'status_code', None) or getattr(e.resp, 'status', None)
            if status in (403, 404):
                if self.use_service_account:
                    msg = (
                        "Calendar not reachable (service account). "
                        "Share the calendar with the service account email and grant 'Make changes' access."
                    )
                else:
                    msg = (
                        "Calendar not reachable with user OAuth credentials. "
                        "Check calendar ID and permissions."
                    )
                logger.error(msg)
            raise
    
    def _find_overlapping_event(self, events: List[Dict], start_dt: datetime,
                                end_dt: datetime) -> Optional[Dict]:
        # find any event that overlaps with the given time range
        for event in events:
            event_start_str = event.get('start', {}).get('dateTime')
            event_end_str = event.get('end', {}).get('dateTime')
            
            if not event_start_str or not event_end_str:
                continue
            
            event_start = datetime.fromisoformat(event_start_str.replace('Z', '+00:00'))
            event_end = datetime.fromisoformat(event_end_str.replace('Z', '+00:00'))
            
            # check if times overlap
            if event_start < end_dt and event_end > start_dt:
                logger.info(f"Found overlapping event: {event.get('id')}")
                return event
        
        return None
    
    def _find_adjacent_end(self, events: List[Dict], start_dt: datetime) -> Optional[Dict]:
        # find event that ends exactly when new booking starts
        for event in events:
            event_end_str = event.get('end', {}).get('dateTime')
            if not event_end_str:
                continue
            
            event_end = datetime.fromisoformat(event_end_str.replace('Z', '+00:00'))
            
            # remove timezone info for comparison
            if start_dt.tzinfo:
                start_dt = start_dt.replace(tzinfo=None)
            if event_end.tzinfo:
                event_end = event_end.replace(tzinfo=None)
            
            if event_end == start_dt:
                logger.info(f"Found adjacent event ending at start: {event.get('id')}")
                return event
        
        return None
    
    def _find_adjacent_start(self, events: List[Dict], end_dt: datetime) -> Optional[Dict]:
        # find event that starts exactly when new booking ends
        for event in events:
            event_start_str = event.get('start', {}).get('dateTime')
            if not event_start_str:
                continue
            
            event_start = datetime.fromisoformat(event_start_str.replace('Z', '+00:00'))
            
            # Remove timezone info for comparison if present
            if end_dt.tzinfo:
                end_dt = end_dt.replace(tzinfo=None)
            if event_start.tzinfo:
                event_start = event_start.replace(tzinfo=None)
            
            if event_start == end_dt:
                logger.info(f"Found adjacent event starting at end: {event.get('id')}")
                return event
        
        return None
    
    def _merge_with_overlapping(self, event: Dict, booking: BookingDetails,
                               start_dt: datetime, end_dt: datetime) -> Dict[str, Any]:
        # merge new booking with overlapping event by expanding the time range
        event_start_str = event.get('start', {}).get('dateTime')
        event_end_str = event.get('end', {}).get('dateTime')
        
        event_start = datetime.fromisoformat(event_start_str.replace('Z', '+00:00'))
        event_end = datetime.fromisoformat(event_end_str.replace('Z', '+00:00'))
        
        # Remove timezone for comparison
        if event_start.tzinfo:
            event_start = event_start.replace(tzinfo=None)
        if event_end.tzinfo:
            event_end = event_end.replace(tzinfo=None)
        if start_dt.tzinfo:
            start_dt = start_dt.replace(tzinfo=None)
        if end_dt.tzinfo:
            end_dt = end_dt.replace(tzinfo=None)
        
        # expand to cover both time ranges
        merged_start = min(event_start, start_dt)
        merged_end = max(event_end, end_dt)
        
        logger.info(f"Merging with overlapping event: {merged_start} to {merged_end}")
        
        updated_event = self.service.events().patch(
            calendarId=self.calendar_id,
            eventId=event['id'],
            body={
                'start': {
                    'dateTime': merged_start.isoformat(),
                    'timeZone': self.timezone
                },
                'end': {
                    'dateTime': merged_end.isoformat(),
                    'timeZone': self.timezone
                }
            }
        ).execute()
        
        return {
            "success": True,
            "message": f"Extended existing booking for {booking.room}",
            "event": self._format_event(updated_event),
            "booking": booking.to_dict()
        }
    
    def _extend_previous_event(self, event: Dict, booking: BookingDetails,
                              end_dt: datetime) -> Dict[str, Any]:
        # extend the end time of the previous event
        if end_dt.tzinfo:
            end_dt = end_dt.replace(tzinfo=None)
        
        logger.info(f"Extending previous event to {end_dt}")
        
        updated_event = self.service.events().patch(
            calendarId=self.calendar_id,
            eventId=event['id'],
            body={
                'end': {
                    'dateTime': end_dt.isoformat(),
                    'timeZone': self.timezone
                }
            }
        ).execute()
        
        return {
            "success": True,
            "message": f"Extended previous booking for {booking.room} to {booking.end_time}",
            "event": self._format_event(updated_event),
            "booking": booking.to_dict()
        }
    
    def _extend_next_event(self, event: Dict, booking: BookingDetails,
                          start_dt: datetime) -> Dict[str, Any]:
        # extend the start time of the next event
        if start_dt.tzinfo:
            start_dt = start_dt.replace(tzinfo=None)
        
        logger.info(f"Extending next event to start at {start_dt}")
        
        updated_event = self.service.events().patch(
            calendarId=self.calendar_id,
            eventId=event['id'],
            body={
                'start': {
                    'dateTime': start_dt.isoformat(),
                    'timeZone': self.timezone
                }
            }
        ).execute()
        
        return {
            "success": True,
            "message": f"Extended next booking for {booking.room} to start at {booking.start_time}",
            "event": self._format_event(updated_event),
            "booking": booking.to_dict()
        }
    
    def _create_new_event(self, booking: BookingDetails, start_dt: datetime,
                         end_dt: datetime) -> Dict[str, Any]:
        # create a brand new calendar event
        if start_dt.tzinfo:
            start_dt = start_dt.replace(tzinfo=None)
        if end_dt.tzinfo:
            end_dt = end_dt.replace(tzinfo=None)
        
        logger.info(f"Creating new event for {booking.room}")
        
        event_body = {
            'summary': booking.room,
            'description': f'Library room booking for {booking.room}',
            'start': {
                'dateTime': start_dt.isoformat(),
                'timeZone': self.timezone
            },
            'end': {
                'dateTime': end_dt.isoformat(),
                'timeZone': self.timezone
            }
        }
        
        new_event = self.service.events().insert(
            calendarId=self.calendar_id,
            body=event_body
        ).execute()
        
        return {
            "success": True,
            "message": f"Successfully added booking for {booking.room}",
            "event": self._format_event(new_event),
            "booking": booking.to_dict()
        }
    
    def _format_event(self, event: Dict) -> Dict[str, Any]:
        # format event data for the response
        return {
            "id": event.get('id'),
            "summary": event.get('summary'),
            "start": event.get('start', {}).get('dateTime'),
            "end": event.get('end', {}).get('dateTime'),
            "htmlLink": event.get('htmlLink')
        }
