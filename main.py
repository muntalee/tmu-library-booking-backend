#!/usr/bin/env python3
# tmu library booking bot - monitors gmail and adds bookings to google calendar
#
# usage: python3 main.py
# stop: ctrl+c

import os
import time
import logging
from datetime import datetime
from typing import Set
from dotenv import load_dotenv

from gmail_client import GmailClient
from booking_parser import parse_booking_emails
from calendar_client import CalendarClient

# set up logging to console and file
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler('booking_bot.log')
    ]
)

logger = logging.getLogger(__name__)


class BookingBot:
    # main bot that processes library bookings
    
    def __init__(self):
        # load config and set up clients
        load_dotenv()
        
        # get credentials from environment
        self.gmail_email = os.getenv('GMAIL_USER_EMAIL')
        self.gmail_password = os.getenv('GMAIL_APP_PASSWORD')
        
        self.google_client_id = os.getenv('GOOGLE_CLIENT_ID')
        self.google_client_secret = os.getenv('GOOGLE_CLIENT_SECRET')
        self.google_refresh_token = os.getenv('GOOGLE_REFRESH_TOKEN')
        self.calendar_id = os.getenv('TARGET_CALENDAR_ID')
        self.timezone = os.getenv('TIMEZONE', 'America/Toronto')
        self.poll_interval = int(os.getenv('POLL_INTERVAL_SECONDS', '60'))
        
        # make sure we have all required credentials
        self._validate_config()
        
        # create the gmail and calendar clients
        self.gmail_client = GmailClient(self.gmail_email, self.gmail_password)
        use_service_account = os.getenv('USE_SERVICE_ACCOUNT', 'false').lower() == 'true'
        service_account_key_file = os.getenv('SERVICE_ACCOUNT_KEY_FILE')

        self.calendar_client = CalendarClient(
            self.google_client_id,
            self.google_client_secret,
            self.google_refresh_token,
            self.calendar_id,
            self.timezone,
            use_service_account=use_service_account,
            service_account_key_file=service_account_key_file,
        )
        
        # keep track of emails we've already processed
        self.processed_email_ids: Set[str] = set()
        
        logger.info("Booking bot initialized")
        logger.info(f"Monitoring: {self.gmail_email}")
        logger.info(f"Target calendar: {self.calendar_id}")
        logger.info(f"Poll interval: {self.poll_interval} seconds")
    
    def _validate_config(self):
        # check that all required environment variables are set
        use_service_account = os.getenv('USE_SERVICE_ACCOUNT', 'false').lower() == 'true'

        if use_service_account:
            required_vars = [
                'GMAIL_USER_EMAIL',
                'GMAIL_APP_PASSWORD',
                'SERVICE_ACCOUNT_KEY_FILE',
                'TARGET_CALENDAR_ID'
            ]
        else:
            required_vars = [
                'GMAIL_USER_EMAIL',
                'GMAIL_APP_PASSWORD',
                'GOOGLE_CLIENT_ID',
                'GOOGLE_CLIENT_SECRET',
                'GOOGLE_REFRESH_TOKEN',
                'TARGET_CALENDAR_ID'
            ]

        missing = [var for var in required_vars if not os.getenv(var)]
        
        if missing:
            raise ValueError(f"Missing required environment variables: {', '.join(missing)}")
    
    def process_emails(self) -> int:
        # fetch emails from gmail and add bookings to calendar
        try:
            # connect and fetch emails
            if not self.gmail_client.connect():
                logger.error("Failed to connect to Gmail")
                return 0
            
            emails = self.gmail_client.fetch_forwarded_emails(days_back=30)
            
            self.gmail_client.disconnect()
            
            if not emails:
                logger.debug("No forwarded emails found")
                return 0
            
            # process each email and add to calendar
            processed_count = 0
            for email in emails:
                email_id = email['id']
                
                # skip if we already processed this one
                if email_id in self.processed_email_ids:
                    logger.debug(f"Skipping already processed email: {email_id}")
                    continue
                
                logger.info(f"Processing email: {email['subject']}")
                
                # parse all bookings in this email
                bookings = parse_booking_emails(email['full_text'])

                if not bookings:
                    logger.warning(f"Could not parse booking from email: {email['subject']}")
                    self.processed_email_ids.add(email_id)
                    continue

                # add each booking
                any_success = False
                for booking in bookings:
                    result = self.calendar_client.add_or_merge_booking(booking)
                    if result.get('success'):
                        logger.info(f"✓ {result['message']}")
                        processed_count += 1
                        any_success = True
                    else:
                        logger.error(f"✗ Failed to add booking: {result.get('error')}")

                # mark email processed after attempting all bookings
                self.processed_email_ids.add(email_id)
            
            return processed_count
            
        except Exception as e:
            logger.error(f"Error processing emails: {e}")
            return 0
    
    def run(self):
        # run the bot continuously in a loop
        logger.info("=" * 60)
        logger.info("TMU Library Booking Bot Started")
        logger.info("=" * 60)
        logger.info("Press Ctrl+C to stop")
        logger.info("")
        
        try:
            while True:
                try:
                    start_time = time.time()
                    
                    logger.info("Checking for new booking emails...")
                    processed_count = self.process_emails()
                    
                    if processed_count > 0:
                        logger.info(f"Processed {processed_count} new booking(s)")
                    else:
                        logger.info("No new bookings to process")
                    
                    # wait until next check
                    elapsed = time.time() - start_time
                    sleep_time = max(0, self.poll_interval - elapsed)
                    
                    if sleep_time > 0:
                        logger.info(f"Waiting {sleep_time:.1f} seconds until next check...")
                        time.sleep(sleep_time)
                    
                except KeyboardInterrupt:
                    raise
                except Exception as e:
                    logger.error(f"Error in main loop: {e}")
                    logger.info(f"Waiting {self.poll_interval} seconds before retry...")
                    time.sleep(self.poll_interval)
        
        except KeyboardInterrupt:
            logger.info("")
            logger.info("=" * 60)
            logger.info("Shutting down booking bot...")
            logger.info("=" * 60)
    
    def run_once(self):
        # run the bot just once for testing
        logger.info("Running bot once...")
        processed_count = self.process_emails()
        logger.info(f"Processed {processed_count} booking(s)")
        return processed_count


def main():
    # entry point for the script
    try:
        bot = BookingBot()
        bot.run()
    except ValueError as e:
        logger.error(f"Configuration error: {e}")
        logger.error("Please check your .env file")
        return 1
    except Exception as e:
        logger.error(f"Fatal error: {e}")
        return 1
    
    return 0


if __name__ == "__main__":
    exit(main())
