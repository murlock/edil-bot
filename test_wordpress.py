#!/usr/bin/env python3
"""Simple command-line test script for WordPress event creation."""

import asyncio
import datetime
import sys
from dotenv import load_dotenv
import os

from bot.wordpress import EventData, Wordpress, WordPressAPIError, WordPressConnectionError


async def test_create_event():
    """Test creating a WordPress event."""
    load_dotenv(verbose=True)
    
    url = os.getenv("WP_URL", "")
    username = os.getenv("WP_USERNAME", "")
    app_password = os.getenv("WP_APP_PASSWORD", "")
    
    if not all([url, username, app_password]):
        print("❌ Error: Missing required environment variables:")
        print(f"   WP_URL: {'✓' if url else '✗'}")
        print(f"   WP_USERNAME: {'✓' if username else '✗'}")
        print(f"   WP_APP_PASSWORD: {'✓' if app_password else '✗'}")
        print("\nPlease set these in your .env file or environment.")
        return 1
    
    print("🔧 Initializing WordPress client...")
    print(f"   URL: {url}")
    print(f"   Username: {username}")
    print()
    
    wp = Wordpress(url, username=username, app_password=app_password, verbose=True)
    
    # Create test event data
    now = datetime.datetime.now()
    tomorrow = now + datetime.timedelta(days=1)
    start_date = tomorrow.strftime("%Y-%m-%d") + "T10:00"
    end_date = tomorrow.strftime("%Y-%m-%d") + "T12:00"
    
    event_data = EventData(
        title="Test Event from CLI",
        start_date=start_date,
        end_date=end_date,
        description="This is a test event created from the command line.",
        location=152,
    )
    
    print("📅 Creating event...")
    print(f"   Title: {event_data.title}")
    print(f"   Start: {event_data.start_date}")
    print(f"   End: {event_data.end_date}")
    print(f"   Location ID: {event_data.location}")
    print()
    
    try:
        event = await wp.create_calendar_event(event_data)
        print("✅ Event created successfully!")
        print(f"   Event ID: {event.id}")
        print(f"   Event URL: {event.url}")
        print()
        
        # Ask if user wants to delete it
        response = input("🗑️  Delete this event? (y/N): ").strip().lower()
        if response == "y":
            print("Deleting event...")
            await wp.delete_calendar_event(event.id)
            print("✅ Event deleted successfully!")
        else:
            print("Event left in WordPress. You can delete it manually.")
        
        return 0
        
    except WordPressConnectionError as e:
        print(f"❌ Connection Error: {e.user_message}")
        print(f"   Technical: {e}")
        return 1
    except WordPressAPIError as e:
        print(f"❌ API Error: {e.user_message}")
        print(f"   Status Code: {e.status_code}")
        print(f"   Technical: {e}")
        return 1
    except Exception as e:
        print(f"❌ Unexpected Error: {e}")
        import traceback
        traceback.print_exc()
        return 1


if __name__ == "__main__":
    print("=" * 60)
    print("WordPress Event Creation Test")
    print("=" * 60)
    print()
    
    exit_code = asyncio.run(test_create_event())
    sys.exit(exit_code)
