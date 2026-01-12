# gmail client for fetching forwarded booking emails

import imaplib
import email
from email.header import decode_header
from datetime import datetime, timedelta
import os
from typing import List, Dict, Optional
import logging

logger = logging.getLogger(__name__)


class GmailClient:
    # connects to gmail via imap and fetches emails
    
    def __init__(self, email_address: str, app_password: str):
        # set up gmail credentials
        self.email_address = email_address
        self.app_password = app_password
        self.imap = None
    
    def connect(self) -> bool:
        # connect to gmail via imap
        try:
            self.imap = imaplib.IMAP4_SSL("imap.gmail.com")
            self.imap.login(self.email_address, self.app_password)
            logger.info(f"Successfully connected to Gmail as {self.email_address}")
            return True
        except Exception as e:
            logger.error(f"Failed to connect to Gmail: {e}")
            return False
    
    def disconnect(self):
        # close the imap connection
        if self.imap:
            try:
                self.imap.close()
                self.imap.logout()
                logger.info("Disconnected from Gmail")
            except Exception as e:
                logger.error(f"Error disconnecting from Gmail: {e}")
    
    def fetch_forwarded_emails(self, days_back: int = 30) -> List[Dict[str, str]]:
        # fetch emails with "fwd" in subject from the last N days
        if not self.imap:
            logger.error("Not connected to Gmail")
            return []
        
        emails = []
        
        try:
            # select inbox and search for forwarded emails
            self.imap.select("INBOX")
            since_date = (datetime.now() - timedelta(days=days_back)).strftime("%d-%b-%Y")
            search_criteria = f'(SUBJECT "fwd" SINCE {since_date})'
            
            logger.info(f"Searching for forwarded emails since {since_date}")
            _, message_numbers = self.imap.search(None, search_criteria)
            
            if not message_numbers[0]:
                logger.info("No forwarded emails found")
                return []
            
            # get message ids and limit to last 20 to avoid overload
            msg_ids = message_numbers[0].split()
            logger.info(f"Found {len(msg_ids)} potential forwarded email(s)")
            msg_ids_to_fetch = msg_ids[-20:] if len(msg_ids) > 20 else msg_ids
            
            for msg_id in msg_ids_to_fetch:
                try:
                    # fetch and parse the email
                    _, msg_data = self.imap.fetch(msg_id, "(RFC822)")
                    
                    if not msg_data or not msg_data[0]:
                        continue
                    
                    email_body = msg_data[0][1]
                    email_message = email.message_from_bytes(email_body)
                    
                    # extract headers
                    subject = self._decode_header(email_message.get("Subject", ""))
                    
                    # skip if not forwarded
                    if "fwd" not in subject.lower():
                        continue
                    
                    from_header = self._decode_header(email_message.get("From", ""))
                    date_str = email_message.get("Date", "")
                    try:
                        email_date = email.utils.parsedate_to_datetime(date_str)
                        date_iso = email_date.isoformat()
                    except:
                        date_iso = datetime.now().isoformat()
                    
                    # get the email body text
                    email_text = self._get_email_text(email_message)
                    
                    emails.append({
                        "id": msg_id.decode(),
                        "subject": subject,
                        "from": from_header,
                        "date": date_iso,
                        "text": email_text[:500],
                        "full_text": email_text
                    })
                    
                except Exception as e:
                    logger.error(f"Error processing email {msg_id}: {e}")
                    continue
            
            logger.info(f"Successfully fetched {len(emails)} forwarded email(s)")
            return emails
            
        except Exception as e:
            logger.error(f"Error fetching emails: {e}")
            return []
    
    def _decode_header(self, header: str) -> str:
        # decode email headers that might be encoded
        if not header:
            return ""
        
        decoded_parts = decode_header(header)
        decoded_str = ""
        
        for part, encoding in decoded_parts:
            if isinstance(part, bytes):
                try:
                    decoded_str += part.decode(encoding or "utf-8")
                except:
                    decoded_str += part.decode("utf-8", errors="ignore")
            else:
                decoded_str += str(part)
        
        return decoded_str
    
    def _get_email_text(self, email_message) -> str:
        # extract text from email (handles multipart)
        text = ""
        
        if email_message.is_multipart():
            for part in email_message.walk():
                content_type = part.get_content_type()
                content_disposition = str(part.get("Content-Disposition", ""))
                
                # skip attachments, only get text
                if "attachment" in content_disposition:
                    continue
                
                if content_type == "text/plain":
                    try:
                        text += part.get_payload(decode=True).decode("utf-8", errors="ignore")
                    except:
                        pass
                elif content_type == "text/html" and not text:
                    try:
                        text += part.get_payload(decode=True).decode("utf-8", errors="ignore")
                    except:
                        pass
        else:
            # simple email, not multipart
            try:
                text = email_message.get_payload(decode=True).decode("utf-8", errors="ignore")
            except:
                text = str(email_message.get_payload())
        
        return text
