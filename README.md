# tmu library booking bot

monitors gmail for forwarded library booking emails and automatically adds them to a shared google calendar. merges bookings for the same room when they overlap or are adjacent.

## setup

1. install dependencies:
   ```bash
   pip install -r requirements.txt
   ```

2. configure `.env` file with your credentials (already set up)

## run

just run the script:
```bash
python3 main.py
```

it will:
- check gmail every 60 seconds for forwarded booking emails
- parse room number, date, and time from each email
- add or merge events to your google calendar
- log everything to console and `booking_bot.log`

press `ctrl+c` to stop.

## how it works

1. **email detection**: looks for emails with "fwd" in subject from last 30 days
2. **parsing**: extracts room (LIB-XXX), date, and time from email text
3. **calendar merge**: 
   - if same room booking overlaps → expand existing event
   - if same room booking is adjacent → extend existing event
   - otherwise → create new event

## files

- `main.py` - main script
- `gmail_client.py` - gmail imap connection
- `booking_parser.py` - email text parsing
- `calendar_client.py` - google calendar api
- `.env` - your credentials
- `keyfile.json` - google service account

## troubleshooting

**gmail errors**: make sure you're using an app password from https://myaccount.google.com/apppasswords

**calendar errors**: verify oauth credentials in `.env` file

**no emails found**: check that forwarded emails have "fwd" in the subject
