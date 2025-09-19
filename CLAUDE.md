# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

This is a secure chat application with end-to-end encryption built in Python. The application consists of:

- **Client**: A Tkinter-based GUI desktop application (`main.py`)  
- **Server**: A Flask + SocketIO server (`server.py`) with MySQL database
- **Architecture**: Real-time messaging with file/media sharing capabilities

## Development Commands

### Server Setup and Management

```bash
# Install server dependencies
pip install -r server-req.txt

# Run the server
python server.py

# Create a regular user
python server.py --create-user --username <username> --password <password>

# Create an admin user  
python server.py --create-admin --username <username> --password <password>

# List all users
python server.py --list-users

# Delete a user
python server.py --delete-user <username>

# Grant admin privileges
python server.py --make-admin <username>

# Remove admin privileges  
python server.py --remove-admin <username>
```

### Client Setup

```bash
# Install client dependencies
pip install -r client-req.txt

# Run the client application
python main.py
```

### Database Setup

The server requires MySQL database with these credentials (configurable in `server.py`):
- Host: localhost
- User: root  
- Password: password
- Database: chatdb

## Architecture Overview

### Security Model
- **Encryption**: Messages are encrypted with per-user Fernet keys
- **Storage**: Server stores messages encrypted with a master key
- **Authentication**: bcrypt-hashed passwords with session-based authentication
- **File Security**: Uploaded files are encrypted server-side

### Client Architecture (`main.py`)
- **UI Framework**: Tkinter with custom dark theme
- **Networking**: python-socketio for real-time communication + requests for HTTP
- **Media**: PIL for images, pygame for audio playback, sounddevice/soundfile for recording
- **Key Components**:
  - `ChatApp` class: Main application window and logic
  - `ImageZoomDialog`: Image viewer for uploaded images  
  - `ModernButton`: Custom styled UI components

### Server Architecture (`server.py`)
- **Framework**: Flask with Flask-SocketIO for WebSocket support
- **Database**: MySQL with mysql-connector-python
- **Key Components**:
  - Message storage with encryption (`messages` list)
  - User session management (`user_keys`, `user_sids`)
  - Admin command system (`handle_admin_command`)
  - File upload/serving with encryption (`/upload`, `/media/<filename>`)

### Configuration Points

**Server (`server.py`)**:
```python
DB_CONFIG = {...}  # Database connection settings
SERVER_HOST/PORT   # Server bind address  
UPLOAD_DIR        # File storage directory
MAX_FILE_SIZE     # Upload size limit
ALLOWED_EXTENSIONS # Valid file types
```

**Client (`main.py`)**:
```python  
HTTP_SERVER_URL   # Server HTTP endpoint
WS_SERVER_URL     # Server WebSocket endpoint
COLORS           # UI color scheme
```

### Message Flow
1. Client encrypts message with user key → Server
2. Server decrypts with user key → Re-encrypts with master key → Stores
3. Server decrypts from master key → Re-encrypts for each recipient → Broadcasts

### Admin Features
- Golden announcements (`/announce <message>`)
- User muting (`/mute <username>`, `/unmute <username>`)
- Message deletion (right-click context menu)
- Admin status displayed in UI

### File Handling
- Images: Auto-thumbnailing, click-to-zoom functionality
- Audio: Voice recording, playback with pygame
- Security: Server-side encryption, safe filename generation
- Supported formats defined in `ALLOWED_EXTENSIONS`

## Important Notes

- No automated testing framework is present
- No linting configuration detected  
- Server uses threading for concurrent connections
- Client prevents double message sending
- Background cleanup tasks for old messages and inactive sessions
- Media files stored in `uploads/` directory (encrypted)