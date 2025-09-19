import tkinter as tk
from tkinter import ttk, scrolledtext, filedialog, messagebox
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

# --- Configuration ---
HTTP_SERVER_URL = os.getenv("CHAT_SERVER_URL", "https://444e6ecdf29b.ngrok-free.app")
WS_SERVER_URL = os.getenv("CHAT_WS_URL", "wss://444e6ecdf29b.ngrok-free.app")
UPLOAD_ENDPOINT = f"{HTTP_SERVER_URL}/upload"
MEDIA_BASE = f"{HTTP_SERVER_URL}/media"
COLORS = {'bg': '#2b2b2b', 'fg': '#ffffff', 'select_bg': '#404040', 'select_fg': '#ffffff', 'entry_bg': '#404040',
          'entry_fg': '#ffffff', 'button_bg': '#505050', 'button_fg': '#ffffff', 'button_active': '#606060',
          'accent': '#0d7377', 'accent_hover': '#14a085', 'error': '#ff6b6b', 'success': '#27ae60', 'info': '#3498db',
          'you_color': '#00bcd4', 'other_color': '#ff9800', 'system_color': '#9e9e9e', 'admin_color': '#FFD700'}


# --- Utility Functions ---
def iso_to_local_time(iso_str):
    """Converts an ISO 8601 UTC string to a local time string (HH:MM:SS)."""
    try:
        from datetime import timezone
        utc_time = datetime.fromisoformat(iso_str.replace('Z', '+00:00'))
        return utc_time.astimezone().strftime("%H:%M:%S")
    except (ValueError, TypeError):
        return datetime.now().strftime("%H:%M:%S")


@atexit.register
def cleanup_temp_files():
    """Removes temporary media files on application exit."""
    try:
        for f in os.listdir(tempfile.gettempdir()):
            if f.startswith('chat_media_'):
                os.remove(os.path.join(tempfile.gettempdir(), f))
    except OSError:
        pass


# --- Custom Widgets ---
class ImageZoomDialog(tk.Toplevel):
    """A modal dialog window to display a zoomed-in image."""

    def __init__(self, parent, image_path):
        super().__init__(parent)
        self.title("Image Viewer")
        self.configure(bg='black')
        self.attributes('-topmost', True)
        w, h = 800, 600
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        x, y = (sw - w) // 2, (sh - h) // 2
        self.geometry(f'{w}x{h}+{x}+{y}')
        try:
            img = Image.open(image_path)
            img.thumbnail((w - 50, h - 50), Image.Resampling.LANCZOS)
            self.photo = ImageTk.PhotoImage(img)
            label = tk.Label(self, image=self.photo, bg='black')
            label.pack(expand=True, padx=20, pady=20)
        except Exception as e:
            tk.Label(self, text=f"Error: {e}", fg="red", bg="black").pack(expand=True)
        self.bind('<Escape>', lambda e: self.destroy())
        self.bind('<Button-1>', lambda e: self.destroy())
        self.transient(parent);
        self.grab_set();
        self.wait_window(self)


class ModernButton(tk.Button):
    """A custom styled button with modern appearance and hover effects."""

    def __init__(self, parent, text="", command=None, **kwargs):
        # Set default styling
        default_config = {
            'bg': COLORS['button_bg'],
            'fg': COLORS['button_fg'],
            'activebackground': COLORS['button_active'],
            'activeforeground': COLORS['button_fg'],
            'relief': 'flat',
            'bd': 0,
            'font': ('Segoe UI', 10),
            'cursor': 'hand2',
            'padx': 15,
            'pady': 8
        }

        # Update with any provided kwargs
        default_config.update(kwargs)

        super().__init__(parent, text=text, command=command, **default_config)

        # Bind hover effects
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)

        # Store original colors
        self.original_bg = self['bg']
        self.hover_bg = COLORS['accent_hover']

    def _on_enter(self, event):
        """Handle mouse enter event."""
        self.config(bg=self.hover_bg)

    def _on_leave(self, event):
        """Handle mouse leave event."""
        self.config(bg=self.original_bg)


# --- Main Application ---
class ChatApp(tk.Tk):
    """
    The main chat application window.

    Manages UI state, user authentication, message display, and communication
    with the chat server via Socket.IO.
    """

    def __init__(self):
        super().__init__()
        self.title("Encrypted Chat")
        self.geometry("900x700")
        self.minsize(700, 500)
        self.configure(bg=COLORS['bg'])

        # State initialization
        self.sio = socketio.Client(reconnection_attempts=3, reconnection_delay=5)
        self.username, self.fernet, self.is_admin = None, None, False
        self._image_refs, self._clickable_media = {}, {}
        self._sending_message = False

        # UI state
        self.current_screen = "login"  # "login" or "chat"
        self.login_frame = None
        self.chat_frame = None

        self._build_ui()
        self._register_socket_handlers()
        self._show_login_screen()

    def _build_ui(self):
        """Constructs the entire user interface."""
        # Create main container
        self.main_container = tk.Frame(self, bg=COLORS['bg'])
        self.main_container.pack(fill='both', expand=True)

        # Configure text tags for different message types
        self._configure_text_tags()

    def _configure_text_tags(self):
        """Configure text tags for different message types."""
        # We'll configure these when chat area is created
        pass

    def _show_login_screen(self):
        """Display the login screen."""
        if self.chat_frame:
            self.chat_frame.destroy()

        self.login_frame = tk.Frame(self.main_container, bg=COLORS['bg'])
        self.login_frame.pack(fill='both', expand=True)

        # Center the login form
        login_container = tk.Frame(self.login_frame, bg=COLORS['bg'])
        login_container.place(relx=0.5, rely=0.5, anchor='center')

        # Title
        title_label = tk.Label(login_container, text="🔐 Encrypted Chat",
                              font=('Segoe UI', 24, 'bold'),
                              fg=COLORS['accent'], bg=COLORS['bg'])
        title_label.pack(pady=(0, 30))

        # Username field
        tk.Label(login_container, text="Username:",
                font=('Segoe UI', 12), fg=COLORS['fg'], bg=COLORS['bg']).pack(anchor='w', pady=(10, 5))

        self.username_entry = tk.Entry(login_container, font=('Segoe UI', 12),
                                      bg=COLORS['entry_bg'], fg=COLORS['entry_fg'],
                                      insertbackground=COLORS['fg'], relief='flat', bd=5, width=30)
        self.username_entry.pack(pady=(0, 10), ipady=8)

        # Password field
        tk.Label(login_container, text="Password:",
                font=('Segoe UI', 12), fg=COLORS['fg'], bg=COLORS['bg']).pack(anchor='w', pady=(10, 5))

        self.password_entry = tk.Entry(login_container, font=('Segoe UI', 12), show='*',
                                      bg=COLORS['entry_bg'], fg=COLORS['entry_fg'],
                                      insertbackground=COLORS['fg'], relief='flat', bd=5, width=30)
        self.password_entry.pack(pady=(0, 20), ipady=8)

        # Buttons frame
        buttons_frame = tk.Frame(login_container, bg=COLORS['bg'])
        buttons_frame.pack(pady=10)

        # Login button
        self.login_btn = ModernButton(buttons_frame, text="Login", command=self._login,
                                     bg=COLORS['accent'], font=('Segoe UI', 12, 'bold'))
        self.login_btn.pack(side='left', padx=(0, 10))

        # Register button
        self.register_btn = ModernButton(buttons_frame, text="Register", command=self._register,
                                        font=('Segoe UI', 12))
        self.register_btn.pack(side='left')

        # Status label
        self.status_label = tk.Label(login_container, text="",
                                    font=('Segoe UI', 10), bg=COLORS['bg'])
        self.status_label.pack(pady=(20, 0))

        # Bind Enter key to login
        self.username_entry.bind('<Return>', lambda e: self._login())
        self.password_entry.bind('<Return>', lambda e: self._login())

        # Focus on username entry
        self.username_entry.focus()

    def _show_chat_screen(self):
        """Display the main chat screen."""
        if self.login_frame:
            self.login_frame.destroy()

        self.chat_frame = tk.Frame(self.main_container, bg=COLORS['bg'])
        self.chat_frame.pack(fill='both', expand=True)

        # Top bar with user info
        top_bar = tk.Frame(self.chat_frame, bg=COLORS['select_bg'], height=40)
        top_bar.pack(fill='x', pady=(0, 5))
        top_bar.pack_propagate(False)

        # User info
        user_info = f"👤 {self.username}"
        if self.is_admin:
            user_info += " (Admin)"

        tk.Label(top_bar, text=user_info, font=('Segoe UI', 11),
                fg=COLORS['admin_color'] if self.is_admin else COLORS['fg'],
                bg=COLORS['select_bg']).pack(side='left', padx=10, pady=10)

        # Logout button
        ModernButton(top_bar, text="Logout", command=self._logout,
                    font=('Segoe UI', 9)).pack(side='right', padx=10, pady=5)

        # Chat area
        self.chat_area = scrolledtext.ScrolledText(self.chat_frame, wrap=tk.WORD, state=tk.DISABLED,
                                                  bg=COLORS['bg'], fg=COLORS['fg'],
                                                  font=('Segoe UI', 11), relief='flat', bd=0)
        self.chat_area.pack(expand=True, fill='both', padx=5, pady=5)

        # Configure text tags
        self.chat_area.tag_config("you", foreground=COLORS['you_color'])
        self.chat_area.tag_config("other", foreground=COLORS['other_color'])
        self.chat_area.tag_config("system", foreground=COLORS['system_color'], font=('Segoe UI', 10, 'italic'))
        self.chat_area.tag_config("announcement", foreground=COLORS['admin_color'], font=('Segoe UI', 11, 'bold'))

        # BIND THE CENTRAL CLICK HANDLER
        self.chat_area.bind("<Button-1>", self._on_chat_area_click)

        # Bottom frame for input
        bottom_frame = tk.Frame(self.chat_frame, bg=COLORS['bg'])
        bottom_frame.pack(fill='x', padx=5, pady=5)

        # Message input
        self.message_entry = tk.Entry(bottom_frame, font=('Segoe UI', 11),
                                     bg=COLORS['entry_bg'], fg=COLORS['entry_fg'],
                                     insertbackground=COLORS['fg'], relief='flat', bd=5)
        self.message_entry.pack(side='left', fill='x', expand=True, padx=(0, 5), ipady=8)

        # Buttons frame
        buttons_frame = tk.Frame(bottom_frame, bg=COLORS['bg'])
        buttons_frame.pack(side='right')

        # Send button
        self.send_btn = ModernButton(buttons_frame, text="Send", command=self._send_text_message,
                                    bg=COLORS['accent'], font=('Segoe UI', 10, 'bold'))
        self.send_btn.pack(side='left', padx=(0, 5))

        # Upload button
        self.upload_btn = ModernButton(buttons_frame, text="📎", command=self._upload_file,
                                      font=('Segoe UI', 12))
        self.upload_btn.pack(side='left')

        # Bind Enter key to send message
        self.message_entry.bind('<Return>', lambda e: self._send_text_message())

        # Focus on message entry
        self.message_entry.focus()

    def _register_socket_handlers(self):
        """Registers all Socket.IO event handlers."""
        self.sio.on("system", self._on_system)
        self.sio.on("chat_history", self._on_chat_history)
        self.sio.on("receive_message", self._on_receive_message)
        self.sio.on("message_deleted", self._on_message_deleted)
        self.sio.on("message_confirmed", self._on_message_confirmed)

    # --- Socket Handlers ---
    def _on_system(self, data):
        """Displays a system message in the chat area."""
        self._insert_text_block(f"💬 [{iso_to_local_time(None)}] {data['message']}\n\n", ("system",))

    def _on_chat_history(self, messages):
        """Processes and displays the initial batch of messages from history."""
        for m in messages:
            try:
                decrypted = self.fernet.decrypt(m["message"].encode()).decode()
                self._display_any_message(m, decrypted)
            except Exception:
                continue  # Skip messages that can't be decrypted
        self._on_system({'message': 'Chat history loaded.'})

    def _on_receive_message(self, data):
        """Processes and displays a single new message."""
        try:
            decrypted = self.fernet.decrypt(data["message"].encode()).decode()
            self._display_any_message(data, decrypted)
        except Exception:
            self._on_system({'message': '[Could not decrypt a message]'})

    def _on_message_deleted(self, data):
        """
        Handles a message deletion event using stable tags.
        This is robust and works regardless of scroll position or other messages.
        """
        message_id = data.get('message_id')
        if not message_id: return

        message_tag = f"msg_{message_id}"
        ranges = self.chat_area.tag_ranges(message_tag)

        if ranges:
            start_pos = ranges[0]
            self.chat_area.config(state=tk.NORMAL)
            self.chat_area.delete(start_pos, ranges[1])
            self.chat_area.insert(start_pos, f"🗑️ [{iso_to_local_time(None)}] [Message deleted]\n\n", ("system",))
            self.chat_area.tag_delete(message_tag)
            self.chat_area.config(state=tk.DISABLED)

    def _on_message_confirmed(self, data):
        """
        Updates a message's temporary tag with its real ID from the server.
        This is crucial for making sent messages immediately deletable.
        """
        temp_id, real_id = data.get("temp_id"), data.get("real_id")
        if not (temp_id and real_id): return

        temp_tag, real_tag = f"msg_{temp_id}", f"msg_{real_id}"
        ranges = self.chat_area.tag_ranges(temp_tag)

        if ranges:
            self.chat_area.tag_remove(temp_tag, ranges[0], ranges[1])
            self.chat_area.tag_add(real_tag, ranges[0], ranges[1])
            self.chat_area.tag_bind(real_tag, "<Button-3>", lambda e, mid=real_id: self._show_delete_menu(e, mid))

    # --- Display Logic ---
    def _display_any_message(self, data, decrypted_content):
        """Dispatcher that routes a message object to the correct display function."""
        mtype = data.get("type", "text")
        if mtype == "image" and data.get("media_filename"):
            full_url = f"{MEDIA_BASE}/{data['media_filename']}"
            threading.Thread(target=self._download_and_display_media, args=(full_url, data), daemon=True).start()
        else:  # Default to text display
            self._display_text_message(data, decrypted_content)

    def _download_and_display_media(self, url, data):
        """Downloads media and then displays it."""
        try:
            r = requests.get(url, timeout=20);
            r.raise_for_status()
            ext = os.path.splitext(os.path.basename(url))[1]
            temp_path = tempfile.mktemp(suffix=ext, prefix="chat_media_")
            with open(temp_path, "wb") as f:
                f.write(r.content)
            self.after(0, lambda: self._display_image_message(data, temp_path))
        except Exception as e:
            self.after(0, self._on_system, {'message': f"❌ Media download failed: {e}"})

    def _insert_text_block(self, text, tags=(), message_id=None, can_delete=False):
        """A helper to insert any block of text and apply the main message tag."""
        self.chat_area.config(state=tk.NORMAL)
        start_index = self.chat_area.index("end-1c")
        self.chat_area.insert(tk.END, text, tags)
        end_index = self.chat_area.index("end-1c")
        if can_delete and message_id:
            msg_tag = f"msg_{message_id}"
            self.chat_area.tag_add(msg_tag, start_index, end_index)
            self.chat_area.tag_bind(msg_tag, "<Button-3>", lambda e, mid=message_id: self._show_delete_menu(e, mid))
        self.chat_area.config(state=tk.DISABLED)
        self.chat_area.yview(tk.END)

    def _display_text_message(self, data, content):
        """Displays a regular text message."""
        who, ts = data.get("username", "Unk"), iso_to_local_time(data.get("timestamp"))
        tag = "you" if who == self.username else "other"
        if data.get("type") == "announcement": tag, who = "announcement", "📢 ANNOUNCEMENT"

        full_text = f"[{ts}] {who}: {content}\n\n"
        self._insert_text_block(full_text, (tag,), data.get("id"), data.get("can_delete"))

    def _display_image_message(self, data, local_path):
        """Displays an image message, making it clickable for zoom."""
        who, ts = data.get("username", "Unk"), iso_to_local_time(data.get("timestamp"))
        message_id = data.get("id");
        can_delete = data.get("can_delete")
        tag = "you" if who == self.username else "other"

        self.chat_area.config(state=tk.NORMAL)
        start_index = self.chat_area.index("end-1c")

        # Insert header
        self.chat_area.insert(tk.END, f"[{ts}] {who}:\n", tag)

        try:
            # Create and insert image
            img = Image.open(local_path);
            img.thumbnail((250, 250), Image.Resampling.LANCZOS)
            tk_img = ImageTk.PhotoImage(img)
            unique_key = f"clickable_img_{message_id or uuid.uuid4()}"
            self._image_refs[unique_key] = tk_img
            self._clickable_media[unique_key] = {'type': 'image', 'path': local_path}

            # This inserts the image and immediately applies the clickable tag
            self.chat_area.image_create(tk.END, image=tk_img)
            self.chat_area.tag_add(unique_key, "end-2c", "end-1c")
            self.chat_area.tag_bind(unique_key, "<Enter>", lambda e: self.config(cursor="hand2"))
            self.chat_area.tag_bind(unique_key, "<Leave>", lambda e: self.config(cursor=""))

            self.chat_area.insert(tk.END, "\n\n")
            end_index = self.chat_area.index("end-1c")

            if can_delete and message_id:
                msg_tag = f"msg_{message_id}"
                self.chat_area.tag_add(msg_tag, start_index, end_index)
                self.chat_area.tag_bind(msg_tag, "<Button-3>", lambda e, mid=message_id: self._show_delete_menu(e, mid))
        except Exception as e:
            self.chat_area.insert(tk.END, f"[Error displaying image: {e}]\n\n", "system")
        finally:
            self.chat_area.config(state=tk.DISABLED);
            self.chat_area.yview(tk.END)

    # --- User Actions & Event Handlers ---
    def _on_chat_area_click(self, event):
        """Central handler for left-clicks on media in the chat area."""
        index = self.chat_area.index(f"@{event.x},{event.y}")
        tags = self.chat_area.tag_names(index)
        for tag in tags:
            if tag in self._clickable_media:
                media = self._clickable_media[tag]
                if media['type'] == 'image':
                    self._zoom_image(media['path'])
                    return
                # Add voice logic here if needed

    def _send_text_message(self):
        # ... (Same as before, sends temp_id) ...
        pass

    def _upload_and_send_media(self, filepath, mtype):
        # ... (Same as before, sends temp_id) ...
        pass

    def _zoom_image(self, image_path):
        """Creates the image zoom dialog."""
        try:
            ImageZoomDialog(self, image_path)
        except Exception as e:
            self._on_system({'message': f"❌ Could not open image: {e}"})

    def _show_delete_menu(self, event, message_id):
        """Displays the right-click context menu for deleting a message."""
        menu = tk.Menu(self, tearoff=0, bg=COLORS['bg'], fg=COLORS['fg'])
        menu.add_command(label="🗑️ Delete Message", command=lambda: self._delete_message(message_id))
        menu.tk_popup(event.x_root, event.y_root)

    def _delete_message(self, message_id):
        """Asks for confirmation and sends a delete request to the server."""
        if messagebox.askyesno("Confirm Delete", "Delete this message for everyone?", icon='warning'):
            self.sio.emit("delete_message", {"message_id": message_id})

    def on_close(self):
        """Gracefully closes the application."""
        if self.sio.connected: self.sio.disconnect()
        self.destroy()


if __name__ == "__main__":
    app = ChatApp()
    app.protocol("WM_DELETE_WINDOW", app.on_close)
    # This is where you would call a method to show the login screen
    # For now, we assume login is handled and we proceed to mainloop
    app.mainloop()