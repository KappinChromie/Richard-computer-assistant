"""Richard - a lightweight, voice-activated PC assistant."""
import threading

from .paths import RESOURCES as ROOT    # where Richard's own files are (project folder or app bundle)

__version__ = "1.6.1"
REPO = "KappinChromie/Richard-computer-assistant"

# Set while Richard is talking, so the mic ignores his own voice.
speaking = threading.Event()
# Set while Richard works an app for you (richard/appcontrol.py): the mic listens for "stop".
busy = threading.Event()
# Set when you say "stop" during that: the task ends at its next step.
stop_task = threading.Event()
