#!/usr/bin/env python3
"""Simple command-line test script for WordPress event creation using requests library."""

import datetime
import sys
import os
from dotenv import load_dotenv
import requests
from requests.auth import HTTPBasicAuth
import logging

# Configure logging
logging.basicConfig(
    level=logging.DEBUG,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)

# Enable requests debug logging
logging.getLogger("requests").setLevel(logging.DEBUG)
logging.getLogger("urllib3").setLevel(logging.DEBUG)
logging.getLogger("urllib3.connectionpool").setLevel(logging.DEBUG)


def test_create_event():
    """Test creating a WordPress event using requests."""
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
    
    print("🔧 Initializing WordPress client (using requests)...")
    print(f"   URL: {url}")
    print(f"   Username: {username}")
    print()
    
    base_url = f"{url}/wp-json"
    api_url = f"{base_url}/tribe/events/v1/events"
    auth = HTTPBasicAuth(username, app_password)
    
    # Create test event data
    now = datetime.datetime.now()
    tomorrow = now + datetime.timedelta(days=1)
    start_date = tomorrow.strftime("%Y-%m-%d") + "T10:00"
    end_date = tomorrow.strftime("%Y-%m-%d") + "T12:00"
    
    event_data = {
        "title": "Test Event from CLI (requests)",
        "start_date": start_date,
        "end_date": end_date,
        "description": "This is a test event created from the command line using requests library.",
        "venue": 152,
        "status": "publish",
        "show_map": True,
        "show_map_link": True,
    }
    
    print("📅 Creating event...")
    print(f"   Title: {event_data['title']}")
    print(f"   Start: {event_data['start_date']}")
    print(f"   End: {event_data['end_date']}")
    print(f"   Location ID: {event_data['venue']}")
    print()
    
    try:
        print("📤 Sending POST request...")
        response = requests.post(
            api_url,
            json=event_data,
            auth=auth,
            timeout=30,
            allow_redirects=True,
        )
        
        print(f"📥 Response received:")
        print(f"   Status Code: {response.status_code}")
        print(f"   Headers: {dict(response.headers)}")
        print(f"   Content Length: {len(response.content)} bytes")
        print()
        
        if response.status_code == 201:
            print("✅ Event created successfully!")
            
            # Try to parse JSON response
            try:
                response_data = response.json()
                event_id = response_data.get("id")
                event_url = response_data.get("url", "")
                print(f"   Event ID: {event_id}")
                print(f"   Event URL: {event_url}")
                print(f"   Full Response: {response_data}")
                print()
                
                # Ask if user wants to delete it
                response_input = input("🗑️  Delete this event? (y/N): ").strip().lower()
                if response_input == "y":
                    print("Deleting event...")
                    delete_url = f"{base_url}/tribe/events/v1/events/{event_id}"
                    delete_response = requests.delete(
                        delete_url,
                        auth=auth,
                        timeout=30,
                    )
                    if delete_response.status_code == 200:
                        print("✅ Event deleted successfully!")
                    else:
                        print(f"⚠️  Delete returned status {delete_response.status_code}")
                        print(f"   Response: {delete_response.text[:200]}")
                else:
                    print("Event left in WordPress. You can delete it manually.")
                
                return 0
            except ValueError as json_error:
                # JSON parsing failed, but status is 201
                print("⚠️  Status 201 but could not parse JSON response")
                print(f"   Response text: {response.text[:500]}")
                print(f"   JSON Error: {json_error}")
                
                # Try to get event ID from Location header
                location = response.headers.get("Location", "")
                if location:
                    print(f"   Location header: {location}")
                    try:
                        event_id = int(location.rstrip("/").split("/")[-1])
                        print(f"   Extracted Event ID from Location: {event_id}")
                    except (ValueError, IndexError):
                        print("   Could not extract ID from Location header")
                
                return 0  # Still consider it a success if status is 201
        else:
            print(f"❌ Failed to create event. Status: {response.status_code}")
            print(f"   Response: {response.text[:500]}")
            return 1
            
    except requests.exceptions.ConnectionError as e:
        print(f"❌ Connection Error: {e}")
        print("   Unable to connect to WordPress server.")
        return 1
    except requests.exceptions.Timeout as e:
        print(f"❌ Timeout Error: {e}")
        print("   Request timed out after 30 seconds.")
        return 1
    except requests.exceptions.RequestException as e:
        print(f"❌ Request Error: {e}")
        import traceback
        traceback.print_exc()
        return 1
    except Exception as e:
        print(f"❌ Unexpected Error: {e}")
        import traceback
        traceback.print_exc()
        return 1


if __name__ == "__main__":
    print("=" * 60)
    print("WordPress Event Creation Test (using requests)")
    print("=" * 60)
    print()
    
    exit_code = test_create_event()
    sys.exit(exit_code)
