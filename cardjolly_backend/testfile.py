# Check 3 — read the .env file directly using that path
from pathlib import Path
from dotenv import dotenv_values

# Build the .env path relative to config.py location
config_path = Path(config_path)
env_path = config_path.parent.parent / ".env"
print("Looking for .env at:", env_path)
print("File exists:", env_path.exists())

values = dotenv_values(env_path)
print("Value in .env file:", repr(values.get("CLOUDINARY_CLOUD_NAME")))