import os
from app import create_app

# Read FLASK_ENV from your .env file.
# If it's not set, default to "development".
config_name = os.getenv("FLASK_ENV", "development")

# Create the app using the factory function
app = create_app(config_name)

if __name__ == "__main__":
    # debug=True means Flask auto-restarts when you save a file
    # so you never have to manually stop and start the server
    # while developing.
    # host="0.0.0.0" makes it accessible on your local network
    # port=5000 is the standard Flask port
    app.run(debug=True, host="0.0.0.0", port=5000)