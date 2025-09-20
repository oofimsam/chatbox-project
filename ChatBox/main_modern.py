"""
ChatBox - Modern Secure Encrypted Chat Client
====================
A beautiful, modern chat application with end-to-end encryption
Built with CustomTkinter for an elegant, native-like experience
"""

import customtkinter as ctk
import tkinter as tk
from tkinter import filedialog, messagebox
import threading
import requests
import socketio
from datetime import datetime
from cryptography.fernet import Fernet
import os
import tempfile
import time
from PIL import Image, ImageTk
import atexit
import uuid
import json
from typing import Dict, List, Optional, Callable, Any
import logging
from pathlib import Path

# Optional audio libraries with graceful degradation
try:
    import sounddevice as sd
    import soundfile as sf
    AUDIO_RECORDING_AVAILABLE = True
except ImportError:
    sd = None
    sf = None
    AUDIO_RECORDING_AVAILABLE = False

try:
    import pygame
    pygame.mixer.pre_init(frequency=22050, size=-16, channels=2, buffer=512)
    pygame.mixer.init()
    AUDIO_PLAYBACK_AVAILABLE = True
except ImportError:
    pygame = None
    AUDIO_PLAYBACK_AVAILABLE = False

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# Import configuration from config module
from config import Config as ServerConfig

# Configuration with environment variable support
class Config:
    """Application configuration with environment variable fallbacks"""

    # Server Configuration
    HTTP_SERVER_URL = f"http://{ServerConfig.SERVER_HOST}:{ServerConfig.SERVER_PORT}"
    WS_SERVER_URL = f"http://{ServerConfig.SERVER_HOST}:{ServerConfig.SERVER_PORT}"

    # UI Configuration
    WINDOW_SIZE = "1000x700"
    MIN_WINDOW_SIZE = (800, 600)

    # Paths
    UPLOAD_ENDPOINT = f"{HTTP_SERVER_URL}/upload"
    MEDIA_BASE = f"{HTTP_SERVER_URL}/media"

    # Audio Settings
    AUDIO_SAMPLE_RATE = 16000
    AUDIO_CHANNELS = 1
    MAX_RECORDING_DURATION = 60  # seconds

    # File size limit from server config
    MAX_FILE_SIZE = ServerConfig.MAX_FILE_SIZE

    # UI Themes
    THEMES = {
        "dark": {
            "mode": "dark",
            "primary": "#1f538d",
            "primary_hover": "#14375e",
            "success": "#2fa572",
            "warning": "#ff9f40",
            "error": "#e74c3c",
            "text": "#ffffff",
            "text_secondary": "#b0b3b8",
            "background": "#212121",
            "surface": "#2f2f2f",
            "border": "#404040"
        },
        "light": {
            "mode": "light",
            "primary": "#1f538d",
            "primary_hover": "#14375e",
            "success": "#2fa572",
            "warning": "#ff9f40",
            "error": "#e74c3c",
            "text": "#000000",
            "text_secondary": "#666666",
            "background": "#ffffff",
            "surface": "#f0f0f0",
            "border": "#cccccc"
        }
    }

# Set CustomTkinter appearance
ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")

def cleanup_temp_files():
    """Clean up temporary files on application exit"""
    try:
        temp_dir = Path(tempfile.gettempdir())
        for file_path in temp_dir.glob("chatbox_media_*"):
            try:
                file_path.unlink()
                logger.debug(f"Cleaned up temp file: {file_path}")
            except Exception as e:
                logger.warning(f"Failed to clean temp file {file_path}: {e}")
    except Exception as e:
        logger.error(f"Cleanup error: {e}")

atexit.register(cleanup_temp_files)

def iso_to_local_time(iso_str: Optional[str]) -> str:
    """Convert ISO 8601 string to local time string (HH:MM:S) - handles both client and server timestamps"""
    try:
        if iso_str:
            # Remove Z suffix and handle timezone info
            iso_clean = iso_str.replace('Z', '+00:00')

            # Try parsing as datetime with timezone info
            if '+' in iso_clean or iso_clean.endswith('Z'):
                dt = datetime.fromisoformat(iso_clean)
                if dt.tzinfo is None:
                    # Assume UTC if no timezone
                    from datetime import timezone
                    dt = dt.replace(tzinfo=timezone.utc)
                return dt.astimezone().strftime("%H:%M:%S")
            else:
                # Client timestamp - assume it's already local time
                dt = datetime.fromisoformat(iso_clean)
                return dt.strftime("%H:%M:%S")
    except (ValueError, TypeError) as e:
        logger.warning(f"Time conversion error: {e}")
    return datetime.now().strftime("%H:%M:%S")

class MessageType:
    """Message type constants"""
    TEXT = "text"
    IMAGE = "image"
    VOICE = "voice"
    ANNOUNCEMENT = "announcement"
    SYSTEM = "system"

class VoiceMessageWidget(ctk.CTkFrame):
    """Custom widget for voice messages with play/pause functionality"""

    def __init__(self, parent, file_path: str, duration: float = 0, on_play: Optional[Callable] = None):
        super().__init__(parent)

        self.file_path = file_path
        self.duration = duration
        self.on_play = on_play
        self.is_playing = False

        # Configure grid
        self.grid_columnconfigure(1, weight=1)

        # Play button
        self.play_btn = ctk.CTkButton(
            self,
            text="▶️",
            width=40,
            height=30,
            command=self.toggle_play,
            font=ctk.CTkFont(size=16)
        )
        self.play_btn.grid(row=0, column=0, padx=(5, 10), pady=5)

        # Waveform visualization (simplified)
        self.waveform_canvas = tk.Canvas(
            self,
            height=30,
            bg="#2f2f2f",
            highlightthickness=0
        )
        self.waveform_canvas.grid(row=0, column=1, sticky="ew", padx=(0, 10), pady=5)

        # Duration label
        duration_text = f"{int(duration)}s" if duration > 0 else "Voice"
        self.duration_label = ctk.CTkLabel(
            self,
            text=duration_text,
            font=ctk.CTkFont(size=12)
        )
        self.duration_label.grid(row=0, column=2, padx=(0, 5), pady=5)

        self._draw_waveform()

    def _draw_waveform(self):
        """Draw a simple waveform visualization"""
        self.waveform_canvas.delete("all")

        width = self.waveform_canvas.winfo_reqwidth() or 200
        height = 30

        # Simple waveform bars
        import random
        bar_width = 3
        spacing = 1
        num_bars = width // (bar_width + spacing)

        for i in range(num_bars):
            x = i * (bar_width + spacing)
            bar_height = random.randint(5, height - 5)
            y1 = (height - bar_height) // 2
            y2 = y1 + bar_height

            self.waveform_canvas.create_rectangle(
                x, y1, x + bar_width, y2,
                fill="#1f538d",
                outline=""
            )

    def toggle_play(self):
        """Toggle play/pause state"""
        if not AUDIO_PLAYBACK_AVAILABLE:
            messagebox.showwarning("Audio Unavailable", "Audio playback is not available")
            return

        if self.is_playing:
            self.stop_playback()
        else:
            self.start_playback()

    def start_playback(self):
        """Start audio playback"""
        self.is_playing = True
        self.play_btn.configure(text="⏸️")

        if self.on_play:
            self.on_play(self.file_path, self._on_playback_complete)

    def stop_playback(self):
        """Stop audio playback"""
        self.is_playing = False
        self.play_btn.configure(text="▶️")

        if AUDIO_PLAYBACK_AVAILABLE and pygame:
            pygame.mixer.stop()

    def _on_playback_complete(self):
        """Called when playback completes"""
        self.is_playing = False
        self.play_btn.configure(text="▶️")

class ChatMessage(ctk.CTkFrame):
    """Individual chat message widget"""

    def __init__(self, parent, username: str, content: str, timestamp: str,
                 message_type: str = MessageType.TEXT, is_own: bool = False,
                 message_id: Optional[str] = None, can_delete: bool = False,
                 media_path: Optional[str] = None):
        super().__init__(parent, corner_radius=10)

        self.username = username
        self.content = content
        self.timestamp = timestamp
        self.message_type = message_type
        self.is_own = is_own
        self.message_id = message_id
        self.can_delete = can_delete
        self.media_path = media_path

        # Configure appearance based on message type
        if self.is_own:
            self.configure(fg_color="#1f538d")
        elif message_type == MessageType.SYSTEM:
            self.configure(fg_color="#2f2f2f")
        elif message_type == MessageType.ANNOUNCEMENT:
            self.configure(fg_color="#ff9f40")
        else:
            self.configure(fg_color="#404040")

        self._build_message()

        # Bind right-click for deletion if allowed
        if can_delete:
            self.bind("<Button-3>", self._show_context_menu)

    def _build_message(self):
        """Build the message content"""
        # Header with username and timestamp
        header_frame = ctk.CTkFrame(self, fg_color="transparent")
        header_frame.pack(fill="x", padx=10, pady=(10, 5))

        # Username
        username_color = "#ffffff" if self.is_own else "#b0b3b8"
        username_label = ctk.CTkLabel(
            header_frame,
            text=self.username,
            font=ctk.CTkFont(weight="bold"),
            text_color=username_color
        )
        username_label.pack(side="left")

        # Timestamp
        timestamp_label = ctk.CTkLabel(
            header_frame,
            text=self.timestamp,
            font=ctk.CTkFont(size=10),
            text_color="#888888"
        )
        timestamp_label.pack(side="right")

        # Content based on message type
        content_frame = ctk.CTkFrame(self, fg_color="transparent")
        content_frame.pack(fill="both", expand=True, padx=10, pady=(0, 10))

        if self.message_type == MessageType.TEXT:
            self._build_text_content(content_frame)
        elif self.message_type == MessageType.IMAGE:
            self._build_image_content(content_frame)
        elif self.message_type == MessageType.VOICE:
            self._build_voice_content(content_frame)
        else:
            self._build_text_content(content_frame)

    def _build_text_content(self, parent):
        """Build text message content"""
        text_label = ctk.CTkLabel(
            parent,
            text=self.content,
            font=ctk.CTkFont(size=13),
            wraplength=400,
            justify="left"
        )
        text_label.pack(anchor="w")

    def _build_image_content(self, parent):
        """Build image message content"""
        if self.media_path and os.path.exists(self.media_path):
            try:
                # Load and resize image
                image = Image.open(self.media_path)
                image.thumbnail((300, 300), Image.Resampling.LANCZOS)

                # Create CTk image
                ctk_image = ctk.CTkImage(
                    light_image=image,
                    dark_image=image,
                    size=image.size
                )

                # Image button for zoom functionality
                image_btn = ctk.CTkButton(
                    parent,
                    image=ctk_image,
                    text="",
                    command=lambda: self._zoom_image(self.media_path),
                    hover_color="#555555"
                )
                image_btn.pack(anchor="w")

                # Bind right-click to image button for deletion if allowed
                if self.can_delete:
                    image_btn.bind("<Button-3>", self._show_context_menu)

            except Exception as e:
                logger.error(f"Error loading image: {e}")
                error_label = ctk.CTkLabel(
                    parent,
                    text=f"❌ Error loading image: {str(e)}",
                    text_color="#e74c3c"
                )
                error_label.pack(anchor="w")

    def _build_voice_content(self, parent):
        """Build voice message content"""
        voice_widget = VoiceMessageWidget(
            parent,
            file_path=self.media_path or "",
            on_play=self._play_voice_message
        )
        voice_widget.pack(fill="x", anchor="w")

        # Bind right-click to voice widget for deletion if allowed
        if self.can_delete:
            voice_widget.bind("<Button-3>", self._show_context_menu)

    def _zoom_image(self, image_path: str):
        """Open image in zoom dialog"""
        try:
            ImageZoomDialog(self, image_path)
        except Exception as e:
            logger.error(f"Error opening image zoom: {e}")
            messagebox.showerror("Error", f"Could not open image: {str(e)}")

    def _play_voice_message(self, file_path: str, on_complete: Callable):
        """Play voice message"""
        if not AUDIO_PLAYBACK_AVAILABLE:
            messagebox.showwarning("Audio Unavailable", "Audio playback is not available")
            return

        def play_thread():
            try:
                if not os.path.exists(file_path) or os.path.getsize(file_path) == 0:
                    return

                sound = pygame.mixer.Sound(file_path)
                channel = sound.play()

                if channel:
                    while channel.get_busy():
                        time.sleep(0.1)

            except Exception as e:
                logger.error(f"Audio playback error: {e}")
            finally:
                if on_complete:
                    on_complete()

        threading.Thread(target=play_thread, daemon=True).start()

    def _show_context_menu(self, event):
        """Show context menu for message deletion"""
        if not self.can_delete:
            return

        context_menu = tk.Menu(self, tearoff=0)
        context_menu.add_command(
            label="🗑️ Delete Message",
            command=self._delete_message
        )

        try:
            context_menu.tk_popup(event.x_root, event.y_root)
        finally:
            context_menu.grab_release()

    def _delete_message(self):
        """Delete this message"""
        if messagebox.askyesno("Delete Message", "Delete this message for everyone?"):
            # Emit delete event through parent
            parent_app = self._get_parent_app()
            if parent_app and hasattr(parent_app, '_delete_message'):
                parent_app._delete_message(self.message_id)

    def _get_parent_app(self):
        """Get the parent ChatApp instance"""
        widget = self.master
        while widget:
            if isinstance(widget, ChatApp):
                return widget
            widget = widget.master
        return None

class ImageZoomDialog(ctk.CTkToplevel):
    """Modal dialog for viewing images in full size"""

    def __init__(self, parent, image_path: str):
        super().__init__(parent)

        self.title("Image Viewer")
        self.geometry("800x600")
        self.resizable(True, True)

        # Center the window
        self.transient(parent)
        self.grab_set()
        self.focus()

        try:
            # Load image
            image = Image.open(image_path)

            # Calculate size to fit window
            window_width, window_height = 750, 550
            img_width, img_height = image.size
            ratio = min(window_width / img_width, window_height / img_height)

            new_width = int(img_width * ratio)
            new_height = int(img_height * ratio)

            resized_image = image.resize((new_width, new_height), Image.Resampling.LANCZOS)

            # Create CTk image
            ctk_image = ctk.CTkImage(
                light_image=resized_image,
                dark_image=resized_image,
                size=(new_width, new_height)
            )

            # Display image
            image_label = ctk.CTkLabel(self, image=ctk_image, text="")
            image_label.pack(expand=True, padx=20, pady=20)

        except Exception as e:
            logger.error(f"Error loading image in zoom dialog: {e}")
            error_label = ctk.CTkLabel(
                self,
                text=f"Error loading image: {str(e)}",
                text_color="#e74c3c"
            )
            error_label.pack(expand=True)

        # Close on click or escape
        self.bind("<Button-1>", lambda e: self.destroy())
        self.bind("<Escape>", lambda e: self.destroy())

class ChatApp(ctk.CTk):
    """Main chat application window"""

    def __init__(self):
        super().__init__()

        # Window configuration
        self.title("ChatBox - Secure Encrypted Chat")
        self.geometry(Config.WINDOW_SIZE)
        self.minsize(*Config.MIN_WINDOW_SIZE)

        # Application state
        self.sio = socketio.Client(reconnection_attempts=3, reconnection_delay=5)
        self.username: Optional[str] = None
        self.fernet: Optional[Fernet] = None
        self.is_admin: bool = False
        self.is_muted: bool = False
        self.online_users: set = set()  # Track online users
        self.typing_users: set = set()  # Track users who are typing
        self.typing_timer: Optional[str] = None  # Timer for stopping typing indicator
        self.server_config: Dict[str, Any] = {}

        # UI state
        self.current_screen = "login"
        self.messages: List[Dict[str, Any]] = []
        self.message_widgets: Dict[str, ChatMessage] = {}
        self.temp_files: List[str] = []

        # Recording state
        self.is_recording = False
        self.recorded_frames = []

        # Build UI
        self._setup_styles()
        self._fetch_server_config()
        self._build_login_ui()
        self._build_chat_ui()
        self._setup_socket_handlers()

        # Show login screen initially
        self._show_login_screen()

        # Bind close event
        self.protocol("WM_DELETE_WINDOW", self._on_closing)

    def _setup_styles(self):
        """Setup application styles and themes"""
        # This is handled by CustomTkinter's theming system
        pass

    def _fetch_server_config(self):
        """Fetch server configuration"""
        try:
            response = requests.get(f"{Config.HTTP_SERVER_URL}/config", timeout=5)
            if response.status_code == 200:
                self.server_config = response.json()
                logger.info(f"Server config loaded: {self.server_config}")
            else:
                logger.warning(f"Failed to fetch server config: {response.status_code}")
                # Use defaults
                self.server_config = {"registration_enabled": True}
        except Exception as e:
            logger.warning(f"Could not fetch server config: {e}")
            # Use defaults
            self.server_config = {"registration_enabled": True}

    def _build_login_ui(self):
        """Build the login interface"""
        self.login_frame = ctk.CTkFrame(self)

        # Main container
        login_container = ctk.CTkFrame(self.login_frame)
        login_container.place(relx=0.5, rely=0.5, anchor="center")

        # Title
        title_label = ctk.CTkLabel(
            login_container,
            text="🔐 ChatBox",
            font=ctk.CTkFont(size=32, weight="bold")
        )
        title_label.pack(pady=(30, 10))

        # Subtitle
        subtitle_label = ctk.CTkLabel(
            login_container,
            text="Secure End-to-End Encrypted Chat",
            font=ctk.CTkFont(size=14),
            text_color="#b0b3b8"
        )
        subtitle_label.pack(pady=(0, 30))

        # Username field
        username_label = ctk.CTkLabel(
            login_container,
            text="Username:",
            font=ctk.CTkFont(weight="bold")
        )
        username_label.pack(anchor="w", padx=20)

        self.username_entry = ctk.CTkEntry(
            login_container,
            placeholder_text="Enter your username",
            width=300,
            height=40,
            font=ctk.CTkFont(size=14)
        )
        self.username_entry.pack(pady=(5, 15), padx=20)

        # Password field
        password_label = ctk.CTkLabel(
            login_container,
            text="Password:",
            font=ctk.CTkFont(weight="bold")
        )
        password_label.pack(anchor="w", padx=20)

        self.password_entry = ctk.CTkEntry(
            login_container,
            placeholder_text="Enter your password",
            show="*",
            width=300,
            height=40,
            font=ctk.CTkFont(size=14)
        )
        self.password_entry.pack(pady=(5, 20), padx=20)

        # Buttons
        button_frame = ctk.CTkFrame(login_container, fg_color="transparent")
        button_frame.pack(pady=10)

        self.login_btn = ctk.CTkButton(
            button_frame,
            text="Login",
            command=self._login,
            width=140,
            height=40,
            font=ctk.CTkFont(size=14, weight="bold")
        )
        self.login_btn.pack(side="left", padx=(0, 10))

        # Only show register button if registration is enabled
        if self.server_config.get("registration_enabled", True):
            self.register_btn = ctk.CTkButton(
                button_frame,
                text="Register",
                command=self._register_user,
                width=140,
                height=40,
                font=ctk.CTkFont(size=14),
                fg_color="transparent",
                border_width=2
            )
            self.register_btn.pack(side="left")
        else:
            self.register_btn = None

        # Status label
        self.status_label = ctk.CTkLabel(
            login_container,
            text="",
            font=ctk.CTkFont(size=12)
        )
        self.status_label.pack(pady=(20, 30))

        # Bind Enter key
        self.username_entry.bind("<Return>", lambda e: self._login())
        self.password_entry.bind("<Return>", lambda e: self._login())

    def _build_chat_ui(self):
        """Build the main chat interface"""
        self.chat_frame = ctk.CTkFrame(self)

        # Header
        header_frame = ctk.CTkFrame(self.chat_frame, height=60)
        header_frame.pack(fill="x", padx=10, pady=(10, 0))
        header_frame.pack_propagate(False)

        # Title and user info
        title_label = ctk.CTkLabel(
            header_frame,
            text="🔐 ChatBox",
            font=ctk.CTkFont(size=20, weight="bold")
        )
        title_label.pack(side="left", padx=20, pady=15)

        self.user_info_label = ctk.CTkLabel(
            header_frame,
            text="",
            font=ctk.CTkFont(size=12)
        )
        self.user_info_label.pack(side="left", padx=(20, 0), pady=15)

        # Online users label
        self.online_users_label = ctk.CTkLabel(
            header_frame,
            text="👥 Online: Loading...",
            font=ctk.CTkFont(size=11),
            text_color="#888888"
        )
        self.online_users_label.pack(side="left", padx=(30, 0), pady=15)

        # Logout button
        self.logout_btn = ctk.CTkButton(
            header_frame,
            text="Logout",
            command=self._logout,
            width=80,
            height=30,
            font=ctk.CTkFont(size=12)
        )
        self.logout_btn.pack(side="right", padx=20, pady=15)

        # Chat area
        chat_container = ctk.CTkFrame(self.chat_frame)
        chat_container.pack(fill="both", expand=True, padx=10, pady=10)

        # Scrollable frame for messages
        self.chat_scroll = ctk.CTkScrollableFrame(chat_container)
        self.chat_scroll.pack(fill="both", expand=True, padx=10, pady=10)

        # Typing indicator
        self.typing_label = ctk.CTkLabel(
            chat_container,
            text="",
            font=ctk.CTkFont(size=11, slant="italic"),
            text_color="#888888",
            anchor="w"
        )
        self.typing_label.pack(fill="x", padx=20, pady=(0, 5))

        # Input area
        input_frame = ctk.CTkFrame(self.chat_frame)
        input_frame.pack(fill="x", padx=10, pady=(0, 10))

        # Media buttons
        media_frame = ctk.CTkFrame(input_frame, fg_color="transparent")
        media_frame.pack(fill="x", padx=10, pady=(10, 5))

        self.image_btn = ctk.CTkButton(
            media_frame,
            text="📷 Image",
            command=self._upload_image,
            width=100,
            height=30,
            font=ctk.CTkFont(size=12)
        )
        self.image_btn.pack(side="left", padx=(0, 10))

        self.voice_btn = ctk.CTkButton(
            media_frame,
            text="🎤 Record",
            command=self._toggle_recording,
            width=100,
            height=30,
            font=ctk.CTkFont(size=12)
        )
        self.voice_btn.pack(side="left")

        if not AUDIO_RECORDING_AVAILABLE:
            self.voice_btn.configure(state="disabled", text="🎤 N/A")

        # Text input
        text_frame = ctk.CTkFrame(input_frame, fg_color="transparent")
        text_frame.pack(fill="x", padx=10, pady=(0, 10))

        self.message_entry = ctk.CTkTextbox(
            text_frame,
            height=80,
            font=ctk.CTkFont(size=14)
        )
        self.message_entry.pack(side="left", fill="both", expand=True, padx=(0, 10))

        self.send_btn = ctk.CTkButton(
            text_frame,
            text="Send",
            command=self._send_message,
            width=80,
            height=80,
            font=ctk.CTkFont(size=14, weight="bold")
        )
        self.send_btn.pack(side="right")

        # Bind Enter key (Ctrl+Enter for new line)
        self.message_entry.bind("<Return>", self._on_enter_key)
        self.message_entry.bind("<Control-Return>", lambda e: self.message_entry.insert("insert", "\n"))

        # Bind typing detection
        self.message_entry.bind("<KeyPress>", self._on_key_press)
        self.message_entry.bind("<KeyRelease>", self._on_key_release)

    def _setup_socket_handlers(self):
        """Setup Socket.IO event handlers"""
        self.sio.on("system", self._on_system_message)
        self.sio.on("chat_history", self._on_chat_history)
        self.sio.on("receive_message", self._on_receive_message)
        self.sio.on("user_status", self._on_user_status)
        self.sio.on("typing_status", self._on_typing_status)
        self.sio.on("message_deleted", self._on_message_deleted)
        self.sio.on("message_confirmed", self._on_message_confirmed)
        self.sio.on("connect", self._on_socket_connect)
        self.sio.on("disconnect", self._on_socket_disconnect)
        self.sio.on("connect_error", self._on_socket_connect_error)

    def _show_login_screen(self):
        """Show the login screen"""
        if hasattr(self, 'chat_frame'):
            self.chat_frame.pack_forget()
        self.login_frame.pack(fill="both", expand=True)
        self.username_entry.focus()

        # Ensure password field is masked
        self.password_entry.configure(show="*")

    def _show_chat_screen(self):
        """Show the main chat screen"""
        self.login_frame.pack_forget()
        self.chat_frame.pack(fill="both", expand=True)
        self.message_entry.focus()

        # Update user info
        user_text = f"👤 {self.username}"
        if self.is_admin:
            user_text += " (Admin)"
        if self.is_muted:
            user_text += " (Muted)"

        self.user_info_label.configure(text=user_text)

    def _login(self):
        """Handle login attempt"""
        username = self.username_entry.get().strip()
        password = self.password_entry.get()

        if not username or not password:
            self._show_status("Please enter both username and password", "error")
            return

        self._show_status("Logging in...", "info")
        self.login_btn.configure(state="disabled")

        threading.Thread(target=self._do_login, args=(username, password), daemon=True).start()

    def _do_login(self, username: str, password: str):
        """Perform login in background thread"""
        try:
            response = requests.post(
                f"{Config.HTTP_SERVER_URL}/login",
                json={"username": username, "password": password},
                timeout=10
            )

            if response.status_code == 200:
                data = response.json()

                if "fernet_key" not in data:
                    self.after(0, lambda: self._show_status("Invalid server response", "error"))
                    self.after(0, lambda: self.login_btn.configure(state="normal"))
                    return

                self.username = username
                self.fernet_key = data["fernet_key"]
                self.fernet = Fernet(self.fernet_key.encode())
                self.is_admin = data.get("is_admin", False)
                self.is_muted = data.get("is_muted", False)

                self.after(0, self._on_login_success)
            else:
                try:
                    error_msg = response.json().get("error", "Login failed")
                except:
                    error_msg = f"Login failed (HTTP {response.status_code})"

                self.after(0, lambda: self._show_status(error_msg, "error"))
                self.after(0, lambda: self.login_btn.configure(state="normal"))

        except requests.exceptions.RequestException as e:
            self.after(0, lambda: self._show_status(f"Connection error: {e}", "error"))
            self.after(0, lambda: self.login_btn.configure(state="normal"))
        except Exception as e:
            logger.error(f"Login error: {e}")
            self.after(0, lambda: self._show_status(f"Login error: {e}", "error"))
            self.after(0, lambda: self.login_btn.configure(state="normal"))

    def _register_user(self):
        """Handle registration attempt"""
        username = self.username_entry.get().strip()
        password = self.password_entry.get()

        if not username or not password:
            self._show_status("Please enter both username and password", "error")
            return

        if len(password) < 8:
            self._show_status("Password must be at least 8 characters", "error")
            return

        self._show_status("Registering...", "info")
        if self.register_btn:
            self.register_btn.configure(state="disabled")

        threading.Thread(target=self._do_register, args=(username, password), daemon=True).start()

    def _do_register(self, username: str, password: str):
        """Perform registration in background thread"""
        try:
            response = requests.post(
                f"{Config.HTTP_SERVER_URL}/register",
                json={"username": username, "password": password},
                timeout=10
            )

            if response.status_code == 201:
                self.after(0, lambda: self._show_status("Registration successful! Please login.", "success"))
            else:
                try:
                    error_msg = response.json().get("error", "Registration failed")
                except:
                    error_msg = f"Registration failed (HTTP {response.status_code})"

                self.after(0, lambda: self._show_status(error_msg, "error"))

            if self.register_btn:
                self.after(0, lambda: self.register_btn.configure(state="normal"))

        except requests.exceptions.RequestException as e:
            self.after(0, lambda: self._show_status(f"Connection error: {e}", "error"))
            if self.register_btn:
                self.after(0, lambda: self.register_btn.configure(state="normal"))
        except Exception as e:
            logger.error(f"Registration error: {e}")
            self.after(0, lambda: self._show_status(f"Registration error: {e}", "error"))
            if self.register_btn:
                self.after(0, lambda: self.register_btn.configure(state="normal"))

    def _show_status(self, message: str, status_type: str = "info"):
        """Show status message with appropriate color"""
        colors = {
            "info": "#3498db",
            "success": "#2fa572",
            "error": "#e74c3c",
            "warning": "#ff9f40"
        }

        color = colors.get(status_type, "#ffffff")
        self.status_label.configure(text=message, text_color=color)

    def _on_login_success(self):
        """Handle successful login"""
        # Show connecting status
        self._show_status("Connecting to chat server...", "info")

        # Set a timeout for connection attempt
        self._connection_timeout_id = self.after(15000, self._on_connection_timeout)

        # Connect in background thread to avoid UI freezing
        threading.Thread(target=self._connect_to_server, daemon=True).start()

    def _on_connection_timeout(self):
        """Handle connection timeout"""
        logger.warning("Connection attempt timed out")
        self._show_status("Connection timed out. Please try again.", "error")
        self.login_btn.configure(state="normal")
        # Don't call _logout_user here since we might not be connected

    def _connect_to_server(self):
        """Connect to server in background thread"""
        try:
            # Connect with timeout
            self.sio.connect(Config.WS_SERVER_URL, wait_timeout=10)

            # Cancel connection timeout and proceed
            self.after(0, self._cancel_connection_timeout)
            self.after(0, self._on_socket_connected)

        except Exception as e:
            logger.error(f"Socket connection error: {e}")
            # Cancel timeout and update UI on main thread
            self.after(0, self._cancel_connection_timeout)
            self.after(0, lambda: self._show_status("Failed to connect to chat server. Please try again.", "error"))
            self.after(0, lambda: self.login_btn.configure(state="normal"))
            self.after(0, self._logout_user)

    def _cancel_connection_timeout(self):
        """Cancel the connection timeout"""
        if hasattr(self, '_connection_timeout_id'):
            self.after_cancel(self._connection_timeout_id)

    def _on_socket_connected(self):
        """Handle successful socket connection (called on main thread)"""
        try:
            self.sio.emit("auth", {"username": self.username, "fernet_key": self.fernet_key})
            self._show_chat_screen()
        except Exception as e:
            logger.error(f"Auth error: {e}")
            self._show_status("Authentication failed. Please try again.", "error")
            self.login_btn.configure(state="normal")
            self._logout_user()

    def _logout(self):
        """Handle logout"""
        # Stop health check
        self._stop_health_check()

        if self.sio.connected:
            self.sio.disconnect()

        # Clear state
        self.username = None
        self.fernet = None
        self.is_admin = False
        self.is_muted = False
        self.online_users.clear()
        self.typing_users.clear()
        if self.typing_timer:
            self.after_cancel(self.typing_timer)
            self.typing_timer = None
        self.messages.clear()
        self.message_widgets.clear()

        # Clear chat area
        for widget in self.chat_scroll.winfo_children():
            widget.destroy()

        # Clear form
        self.username_entry.delete(0, "end")
        self.password_entry.delete(0, "end")
        self.password_entry.configure(show="*")  # Ensure password masking is restored
        self.status_label.configure(text="")
        self.login_btn.configure(state="normal")
        if self.register_btn:
            self.register_btn.configure(state="normal")

        self._show_login_screen()

    def _logout_user(self):
        """Clear user session without disconnecting socket (for disconnect handler)"""
        # Clear state
        self.username = None
        self.fernet = None
        self.fernet_key = None
        self.is_admin = False
        self.is_muted = False
        self.online_users.clear()
        self.typing_users.clear()
        if self.typing_timer:
            self.after_cancel(self.typing_timer)
            self.typing_timer = None
        self.messages.clear()
        self.message_widgets.clear()

        # Clear chat area
        for widget in self.chat_scroll.winfo_children():
            widget.destroy()

        # Clear form
        self.username_entry.delete(0, "end")
        self.password_entry.delete(0, "end")
        self.status_label.configure(text="")
        self.login_btn.configure(state="normal")
        if self.register_btn:
            self.register_btn.configure(state="normal")

        self._show_login_screen()

    def _start_health_check(self):
        """Start periodic connection health check"""
        self._health_check_after_id = self.after(30000, self._check_connection_health)  # Check every 30 seconds

    def _check_connection_health(self):
        """Check if connection is still healthy"""
        try:
            if not self.sio.connected:
                logger.warning("Health check: Socket not connected")
                self._on_socket_disconnect()
                return

            # Schedule next check
            self._health_check_after_id = self.after(30000, self._check_connection_health)
        except Exception as e:
            logger.error(f"Health check error: {e}")
            self._on_socket_disconnect()

    def _stop_health_check(self):
        """Stop the health check"""
        if hasattr(self, '_health_check_after_id'):
            self.after_cancel(self._health_check_after_id)

    def _on_enter_key(self, event):
        """Handle Enter key in message entry"""
        # Check if Shift is held for multiline
        if event.state & 0x1:  # Shift key
            return  # Allow default behavior (new line)
        else:
            self._send_message()
            return "break"  # Prevent default behavior

    def _send_message(self):
        """Send a text message"""
        message = self.message_entry.get("1.0", "end-1c").strip()
        if not message:
            return

        self.message_entry.delete("1.0", "end")

        # Stop typing indicator when sending message
        self._send_typing_status(False)

        try:
            encrypted = self.fernet.encrypt(message.encode()).decode()
            temp_id = str(uuid.uuid4())

            self.sio.emit("send_message", {
                "username": self.username,
                "message": encrypted,
                "type": MessageType.TEXT,
                "temp_id": temp_id,
                "client_timestamp": datetime.now().isoformat()
            })

            # Don't show immediately - wait for server confirmation to avoid duplicates

        except Exception as e:
            logger.error(f"Failed to send message: {e}")
            self._show_system_message(f"❌ Failed to send message: {e}")

    def _upload_image(self):
        """Handle image upload"""
        file_path = filedialog.askopenfilename(
            title="Select Image",
            filetypes=[
                ("Images", "*.png *.jpg *.jpeg *.gif *.bmp *.webp"),
                ("All Files", "*.*")
            ]
        )

        if file_path:
            threading.Thread(target=self._do_upload_media, args=(file_path, MessageType.IMAGE), daemon=True).start()

    def _toggle_recording(self):
        """Toggle voice recording"""
        if not AUDIO_RECORDING_AVAILABLE:
            messagebox.showwarning("Audio Unavailable", "Audio recording is not available")
            return

        if self.is_recording:
            self._stop_recording()
        else:
            self._start_recording()

    def _start_recording(self):
        """Start voice recording"""
        self.is_recording = True
        self.recorded_frames = []
        self.voice_btn.configure(text="⏹ Stop", fg_color="#e74c3c")

        threading.Thread(target=self._record_audio, daemon=True).start()

    def _stop_recording(self):
        """Stop voice recording"""
        self.is_recording = False
        self.voice_btn.configure(text="🎤 Record", fg_color="#1f538d")

    def _record_audio(self):
        """Record audio in background thread"""
        try:
            temp_file = tempfile.NamedTemporaryFile(delete=False, suffix=".wav")
            temp_path = temp_file.name
            temp_file.close()

            with sf.SoundFile(temp_path, mode='w', samplerate=Config.AUDIO_SAMPLE_RATE,
                            channels=Config.AUDIO_CHANNELS, subtype='PCM_16') as file:

                def callback(indata, frames, time, status):
                    if not self.is_recording:
                        raise sd.CallbackStop()
                    file.write(indata)

                with sd.InputStream(samplerate=Config.AUDIO_SAMPLE_RATE,
                                  channels=Config.AUDIO_CHANNELS, callback=callback):

                    start_time = time.time()
                    while self.is_recording and (time.time() - start_time) < Config.MAX_RECORDING_DURATION:
                        sd.sleep(100)

            if os.path.getsize(temp_path) > 0:
                self.after(0, lambda: self._do_upload_media(temp_path, MessageType.VOICE))
            else:
                os.unlink(temp_path)

        except Exception as e:
            logger.error(f"Recording error: {e}")
            self.after(0, lambda: self._show_system_message(f"❌ Recording error: {e}"))
        finally:
            self.after(0, self._stop_recording)

    def _do_upload_media(self, file_path: str, media_type: str):
        """Upload media file to server"""
        try:
            with open(file_path, "rb") as f:
                files = {"file": (os.path.basename(file_path), f)}
                response = requests.post(Config.UPLOAD_ENDPOINT, files=files, timeout=30)

            if response.status_code == 200:
                data = response.json()

                if not data.get("success"):
                    raise Exception(data.get('error', 'Unknown upload error'))

                filename = data["filename"]
                temp_id = str(uuid.uuid4())

                # Encrypt filename
                encrypted = self.fernet.encrypt(filename.encode()).decode()

                self.sio.emit("send_message", {
                    "username": self.username,
                    "message": encrypted,
                    "type": media_type,
                    "media_filename": filename,
                    "temp_id": temp_id,
                    "client_timestamp": datetime.now().isoformat()
                })

                # Don't show immediately - wait for server confirmation to avoid duplicates

            else:
                error_msg = f"Upload failed: HTTP {response.status_code}"
                self.after(0, lambda: self._show_system_message(f"❌ {error_msg}"))

        except Exception as e:
            logger.error(f"Media upload error: {e}")
            self.after(0, lambda: self._show_system_message(f"❌ Upload error: {e}"))

    def _add_message_to_chat(self, username: str, content: str, timestamp: str,
                           message_type: str = MessageType.TEXT, is_own: bool = False,
                           message_id: Optional[str] = None, can_delete: bool = False,
                           media_path: Optional[str] = None):
        """Add a message to the chat display"""

        # Create message widget
        message_widget = ChatMessage(
            parent=self.chat_scroll,
            username=username,
            content=content,
            timestamp=timestamp,
            message_type=message_type,
            is_own=is_own,
            message_id=message_id,
            can_delete=can_delete,
            media_path=media_path
        )

        message_widget.pack(fill="x", padx=10, pady=5)

        # Store reference
        if message_id:
            self.message_widgets[message_id] = message_widget

        # Auto-scroll to bottom
        self.after(100, lambda: self.chat_scroll._parent_canvas.yview_moveto(1.0))

    def _show_system_message(self, message: str):
        """Show a system message"""
        self._add_message_to_chat(
            username="System",
            content=message,
            timestamp=datetime.now().strftime("%H:%M:%S"),
            message_type=MessageType.SYSTEM
        )

    def _delete_message(self, message_id: str):
        """Delete a message"""
        self.sio.emit("delete_message", {"message_id": message_id})

    # Socket event handlers
    def _on_socket_connect(self):
        """Handle socket connection"""
        logger.info("Connected to chat server")

        # Start periodic connection health check
        self._start_health_check()

    def _on_socket_disconnect(self):
        """Handle socket disconnection"""
        logger.info("Disconnected from chat server")

        # Stop health check
        self._stop_health_check()

        # Clear user session and return to login
        self._logout_user()

        # Show disconnection message on login screen
        self.after(100, lambda: self._show_status("⚠️ Disconnected from server. Please log in again.", "error"))

    def _on_socket_connect_error(self, data):
        """Handle socket connection error"""
        logger.error(f"Socket connection error: {data}")

        # Show error and reset login state
        self.after(0, lambda: self._show_status("Failed to connect to server. Please try again.", "error"))
        self.after(0, lambda: self.login_btn.configure(state="normal") if hasattr(self, 'login_btn') else None)

    def _on_system_message(self, data):
        """Handle system message"""
        message = data.get("message", "")
        self._show_system_message(message)

    def _on_chat_history(self, messages):
        """Handle chat history"""
        logger.info(f"Received {len(messages)} historical messages")
        successful_decryptions = 0

        for i, msg in enumerate(messages):
            try:
                message_content = msg["message"]
                logger.debug(f"Decrypting message {i+1}: {message_content[:50]}...")
                decrypted = self.fernet.decrypt(message_content.encode()).decode()
                logger.debug(f"Decrypted message {i+1}: {decrypted[:50]}...")
                self._display_received_message(msg, decrypted)
                successful_decryptions += 1
            except Exception as e:
                logger.error(f"Failed to decrypt message {i+1}: {e}")
                logger.error(f"Message content: {msg.get('message', 'NO_MESSAGE')[:100]}...")
                logger.error(f"Message keys: {list(msg.keys())}")
                # Skip encrypted messages instead of showing them
                continue

        logger.info(f"Successfully decrypted {successful_decryptions} out of {len(messages)} historical messages")
        self._show_system_message("Chat history loaded")

    def _on_receive_message(self, data):
        """Handle new message"""
        try:
            decrypted = self.fernet.decrypt(data["message"].encode()).decode()
            self._display_received_message(data, decrypted)
        except Exception as e:
            logger.warning(f"Failed to decrypt message: {e}")
            self._show_system_message("[Could not decrypt a message]")

    def _display_received_message(self, data, decrypted_content):
        """Display a received message"""
        username = data.get("username", "Unknown")
        timestamp = iso_to_local_time(data.get("timestamp"))
        message_type = data.get("type", MessageType.TEXT)
        message_id = data.get("id")
        can_delete = data.get("can_delete", False)
        media_filename = data.get("media_filename")

        is_own = username == self.username

        if message_type in [MessageType.IMAGE, MessageType.VOICE] and media_filename:
            # Download media file
            media_url = f"{Config.MEDIA_BASE}/{media_filename}"
            threading.Thread(
                target=self._download_and_display_media,
                args=(media_url, username, timestamp, message_type, message_id, can_delete),
                daemon=True
            ).start()
        else:
            # Display text message
            display_username = username
            if message_type == MessageType.ANNOUNCEMENT:
                display_username = "📢 ANNOUNCEMENT"

            self._add_message_to_chat(
                username=display_username,
                content=decrypted_content,
                timestamp=timestamp,
                message_type=message_type,
                is_own=is_own,
                message_id=message_id,
                can_delete=can_delete
            )

    def _download_and_display_media(self, url: str, username: str, timestamp: str,
                                  message_type: str, message_id: Optional[str], can_delete: bool):
        """Download and display media file"""
        try:
            response = requests.get(url, timeout=20)
            response.raise_for_status()

            # Save to temp file
            ext = os.path.splitext(os.path.basename(url))[1]
            temp_file = tempfile.NamedTemporaryFile(delete=False, suffix=ext, prefix="chatbox_media_")
            temp_path = temp_file.name

            with open(temp_path, "wb") as f:
                f.write(response.content)

            self.temp_files.append(temp_path)

            # Display message
            self.after(0, lambda: self._add_message_to_chat(
                username=username,
                content=f"[{message_type.upper()}]",
                timestamp=timestamp,
                message_type=message_type,
                is_own=username == self.username,
                message_id=message_id,
                can_delete=can_delete,
                media_path=temp_path
            ))

        except Exception as e:
            logger.error(f"Media download error: {e}")
            self.after(0, lambda: self._show_system_message(f"❌ Media download failed: {e}"))

    def _on_user_status(self, data):
        """Handle user status update"""
        # Handle admin/mute status for current user
        if "is_admin" in data or "is_muted" in data:
            self.is_admin = data.get("is_admin", False)
            self.is_muted = data.get("is_muted", False)

            # Update current user UI
            user_text = f"👤 {self.username}"
            if self.is_admin:
                user_text += " (Admin)"
            if self.is_muted:
                user_text += " (Muted)"

            self.user_info_label.configure(text=user_text)

        # Handle online/offline status for all users
        if "username" in data and "online" in data:
            username = data["username"]
            online = data["online"]

            if online:
                self.online_users.add(username)
                logger.info(f"{username} is now online")
            else:
                self.online_users.discard(username)
                logger.info(f"{username} is now offline")

            # Update online users display
            self._update_online_users_display()

    def _update_online_users_display(self):
        """Update the online users display"""
        try:
            if hasattr(self, 'online_users_label') and self.online_users_label:
                online_count = len(self.online_users)
                if online_count == 0:
                    self.online_users_label.configure(text="👥 Online: None")
                elif online_count == 1:
                    user = list(self.online_users)[0]
                    self.online_users_label.configure(text=f"👥 Online: {user}")
                else:
                    self.online_users_label.configure(text=f"👥 Online ({online_count}): {', '.join(sorted(self.online_users))}")
        except Exception as e:
            logger.error(f"Failed to update online users display: {e}")

    def _on_typing_status(self, data):
        """Handle typing status from other users"""
        try:
            username = data.get("username")
            is_typing = data.get("typing", False)

            if not username:
                return

            if is_typing:
                self.typing_users.add(username)
            else:
                self.typing_users.discard(username)

            # Update typing display
            self._update_typing_display()

        except Exception as e:
            logger.error(f"Failed to handle typing status: {e}")

    def _update_typing_display(self):
        """Update the typing indicator display"""
        try:
            if not hasattr(self, 'typing_label'):
                return

            if not self.typing_users:
                self.typing_label.configure(text="")
                return

            typing_list = sorted(list(self.typing_users))
            if len(typing_list) == 1:
                text = f"{typing_list[0]} is typing..."
            elif len(typing_list) == 2:
                text = f"{typing_list[0]} and {typing_list[1]} are typing..."
            else:
                text = f"{typing_list[0]}, {typing_list[1]} and {len(typing_list)-2} others are typing..."

            self.typing_label.configure(text=text)

        except Exception as e:
            logger.error(f"Failed to update typing display: {e}")

    def _on_key_press(self, event):
        """Handle key press in message entry - start typing indicator"""
        try:
            # Ignore special keys
            if event.keysym in ['Return', 'Tab', 'Shift_L', 'Shift_R', 'Control_L', 'Control_R', 'Alt_L', 'Alt_R']:
                return

            # Only send typing if connected and not currently typing
            if self.sio and self.sio.connected and hasattr(self, 'typing_timer'):
                # Cancel previous timer
                if self.typing_timer:
                    self.after_cancel(self.typing_timer)

                # Send typing indicator
                self._send_typing_status(True)

                # Set timer to stop typing after 3 seconds of inactivity
                self.typing_timer = self.after(3000, lambda: self._send_typing_status(False))

        except Exception as e:
            logger.error(f"Key press error: {e}")

    def _on_key_release(self, event):
        """Handle key release in message entry"""
        # The typing timer will handle stopping typing indicator
        pass

    def _send_typing_status(self, is_typing: bool):
        """Send typing status to server"""
        try:
            if self.sio and self.sio.connected:
                self.sio.emit("typing", {"typing": is_typing})

            # Clear timer when stopping typing
            if not is_typing and self.typing_timer:
                self.typing_timer = None

        except Exception as e:
            logger.error(f"Failed to send typing status: {e}")

    def _on_message_deleted(self, data):
        """Handle message deletion"""
        message_id = data.get("message_id")
        if message_id and message_id in self.message_widgets:
            widget = self.message_widgets[message_id]
            widget.destroy()
            del self.message_widgets[message_id]

            # Show deletion notice
            self._show_system_message("🗑️ [Message deleted]")

    def _on_message_confirmed(self, data):
        """Handle message confirmation (temp ID -> real ID)"""
        temp_id = data.get("temp_id")
        real_id = data.get("real_id")

        if temp_id and real_id and temp_id in self.message_widgets:
            widget = self.message_widgets[temp_id]
            widget.message_id = real_id

            # Update reference
            self.message_widgets[real_id] = widget
            del self.message_widgets[temp_id]

    def _on_closing(self):
        """Handle application close"""
        try:
            # Stop health check
            self._stop_health_check()

            # Disconnect socket
            if self.sio.connected:
                self.sio.disconnect()

            # Clean up temp files
            for temp_file in self.temp_files:
                try:
                    os.unlink(temp_file)
                except:
                    pass

            # Stop audio
            if AUDIO_PLAYBACK_AVAILABLE and pygame:
                pygame.mixer.quit()

        except Exception as e:
            logger.error(f"Cleanup error: {e}")
        finally:
            self.destroy()

def main():
    """Main application entry point"""
    try:
        app = ChatApp()
        app.mainloop()
    except Exception as e:
        logger.error(f"Application error: {e}")
        messagebox.showerror("Application Error", f"An error occurred: {str(e)}")

if __name__ == "__main__":
    main()