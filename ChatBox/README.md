# ChatBox - Secure Encrypted Chat Application

🔐 **ChatBox** is a modern, secure chat application with end-to-end encryption, built with Python. Features include real-time messaging, file sharing, voice messages, and a beautiful modern UI powered by CustomTkinter.

## ✨ Features

### 🔒 Security
- **End-to-End Encryption**: All messages encrypted with Fernet (AES 128)
- **Secure Authentication**: bcrypt password hashing with salt
- **Session Management**: Secure session tokens and automatic cleanup
- **Rate Limiting**: Protection against spam and brute force attacks
- **Input Validation**: Comprehensive validation for all user inputs

### 💬 Communication
- **Real-time Messaging**: Instant message delivery via WebSocket
- **File Sharing**: Upload and share images with auto-thumbnailing
- **Voice Messages**: Record and share voice messages (with audio support)
- **Message History**: Persistent message storage with configurable retention
- **Message Deletion**: Delete messages for all users (admin/owner only)
- **Admin Features**: Announcements, user management, and moderation

### 🎨 Modern UI
- **CustomTkinter Interface**: Beautiful, modern dark/light theme support
- **Responsive Design**: Adaptive layout that scales with window size
- **Interactive Elements**: Hover effects, smooth animations, and intuitive UX
- **Media Viewer**: Click-to-zoom image viewer with full-screen support
- **Voice Player**: Integrated voice message player with waveform visualization

### 🛠 Architecture
- **Modular Design**: Clean separation of concerns with organized codebase
- **Type Hints**: Full type annotation for better code quality
- **Error Handling**: Comprehensive error handling with user-friendly messages
- **Logging**: Structured logging for debugging and monitoring
- **Configuration**: Environment-based configuration management

## 🚀 Quick Start

### Prerequisites

- **Python 3.8+** (recommended: Python 3.10+)
- **MySQL 8.0+** database server
- **Operating System**: Windows, macOS, or Linux

### 1. Installation

```bash
# Clone or download the repository
cd ChatBox

# Install dependencies
pip install -r requirements.txt

# Optional: Create virtual environment (recommended)
python -m venv venv
source venv/bin/activate  # On Windows: venv\\Scripts\\activate
pip install -r requirements.txt
```

### 2. Database Setup

```bash
# Create MySQL database
mysql -u root -p
CREATE DATABASE chatdb CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE USER 'chatapp'@'localhost' IDENTIFIED BY 'your_secure_password';
GRANT ALL PRIVILEGES ON chatdb.* TO 'chatapp'@'localhost';
FLUSH PRIVILEGES;
EXIT;
```

### 3. Environment Configuration

The application includes a pre-configured `.env` file. Update it with your settings:

```bash
# Edit the .env file with your database credentials
# The file already exists with default values - just update what you need

# Key settings to update:
# - DB_PASSWORD: Your MySQL password
# - FLASK_SECRET_KEY: A secure secret key for production
# - CHAT_SERVER_HOST: Server host (default: 127.0.0.1)
# - CHAT_SERVER_PORT: Server port (default: 5000)
```

**Note**: The `.env` file is automatically loaded by the application using `python-dotenv`. All configuration values have sensible defaults, so you only need to update what's specific to your environment.

### 4. Server Setup

```bash
# Run the modern server
python server_modern.py

# Or create users first
python server_modern.py --create-user --username alice --password secure123
python server_modern.py --create-admin --username admin --password admin123

# Then run the server
python server_modern.py --run
```

### 5. Client Setup

```bash
# Run the modern client
python main_modern.py
```

## 📖 Detailed Usage

### Server Management

#### Creating Users
```bash
# Create regular user
python server_modern.py --create-user --username john --password mypassword123

# Create admin user
python server_modern.py --create-admin --username admin --password adminpass456

# List all users
python server_modern.py --list-users

# Delete user
python server_modern.py --delete-user john
```

#### Server Operation
```bash
# Run with default settings
python server_modern.py

# Run with custom host/port
CHAT_SERVER_HOST=0.0.0.0 CHAT_SERVER_PORT=8080 python server_modern.py

# Run in debug mode
FLASK_DEBUG=true python server_modern.py
```

### Client Features

#### Login & Registration
- **Login**: Use existing credentials to access the chat
- **Register**: Create new account with username and secure password
- **Auto-validation**: Real-time validation of username and password requirements

#### Messaging
- **Text Messages**: Type and press Enter to send (Shift+Enter for new line)
- **File Sharing**: Click "📷 Image" to upload and share images
- **Voice Messages**: Click "🎤 Record" to record and send voice messages
- **Message Deletion**: Right-click messages to delete (if you have permission)

#### Admin Features
Admin users have additional capabilities:
- Send announcements visible to all users
- Delete any user's messages
- Manage user permissions (via server CLI)

### File Types Supported

#### Images
- PNG, JPG, JPEG, GIF, BMP, WebP
- Automatic thumbnailing and compression
- Click-to-zoom functionality

#### Audio
- WAV, MP3, OGG, M4A, FLAC
- Voice message recording (requires `sounddevice` and `soundfile`)
- Integrated playback with visual waveform

## 🔧 Configuration

### Environment Variables

| Variable | Description | Default | Required |
|----------|-------------|---------|----------|
| `DB_HOST` | Database host | localhost | No |
| `DB_USER` | Database username | root | No |
| `DB_PASSWORD` | Database password | password | **Yes** (production) |
| `DB_NAME` | Database name | chatdb | No |
| `FLASK_SECRET_KEY` | Flask secret key | (auto-generated) | **Yes** (production) |
| `CHAT_SERVER_HOST` | Server bind address | 127.0.0.1 | No |
| `CHAT_SERVER_PORT` | Server port | 5000 | No |
| `UPLOAD_DIR` | File upload directory | ./uploads | No |
| `MAX_FILE_SIZE` | Max file size (bytes) | 10485760 (10MB) | No |
| `LOG_LEVEL` | Logging level | INFO | No |
| `RATE_LIMIT_ENABLED` | Enable rate limiting | true | No |

### Security Configuration

#### Password Requirements
- Minimum 8 characters (configurable)
- No common passwords (password, 123456, etc.)
- Alphanumeric with special characters recommended

#### File Upload Security
- File type validation by extension and MIME type
- Secure filename generation (prevents path traversal)
- Size limits and storage in isolated directory
- Automatic cleanup of temporary files

#### Rate Limiting
- Configurable requests per time window
- Automatic IP blocking for excessive requests
- Separate limits for authentication and API calls

## 🏗 Architecture

### Project Structure
```
ChatBox/
├── requirements.txt          # Unified dependencies
├── README.md                # This documentation
├── config.py                # Centralized configuration
├── main_modern.py           # Modern client application
├── server_modern.py         # Modern server application
├── main.py                  # Legacy client (backup)
├── server.py                # Legacy server (backup)
├── uploads/                 # File storage directory
└── logs/                    # Application logs
```

### Client Architecture (main_modern.py)

#### Key Components
- **`ChatApp`**: Main application window and controller
- **`ChatMessage`**: Individual message widget with media support
- **`VoiceMessageWidget`**: Specialized voice message player
- **`ImageZoomDialog`**: Full-screen image viewer
- **`Config`**: Centralized configuration management

#### UI Framework
- **CustomTkinter**: Modern, themeable UI components
- **Responsive Layout**: Adaptive design with proper scaling
- **Dark/Light Themes**: Automatic theme detection and switching
- **Modern Components**: Rounded buttons, hover effects, animations

### Server Architecture (server_modern.py)

#### Key Components
- **`ChatServer`**: Main server application and coordinator
- **`DatabaseManager`**: Database operations and connection management
- **`SecurityManager`**: Authentication, validation, and rate limiting
- **`MessageManager`**: Message storage, retrieval, and encryption
- **`SessionManager`**: User session and connection management

#### API Endpoints
- `GET /`: Server status and information
- `GET /config`: Client configuration
- `POST /login`: User authentication
- `POST /register`: User registration
- `POST /upload`: File upload
- `GET /media/<filename>`: Media file serving

#### WebSocket Events
- `auth`: Socket authentication
- `send_message`: Send new message
- `receive_message`: Receive new message
- `delete_message`: Delete message
- `message_confirmed`: Message confirmation
- `system`: System messages
- `chat_history`: Message history

### Database Schema

#### Users Table
```sql
CREATE TABLE users (
    id INT AUTO_INCREMENT PRIMARY KEY,
    username VARCHAR(50) UNIQUE NOT NULL,
    password VARCHAR(255) NOT NULL,
    is_admin BOOLEAN DEFAULT FALSE,
    is_muted BOOLEAN DEFAULT FALSE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    last_login TIMESTAMP NULL,
    login_attempts INT DEFAULT 0,
    locked_until TIMESTAMP NULL
);
```

#### Messages Table
```sql
CREATE TABLE messages (
    id INT AUTO_INCREMENT PRIMARY KEY,
    username VARCHAR(50) NOT NULL,
    message TEXT NOT NULL,
    message_type ENUM('text', 'image', 'voice', 'announcement') DEFAULT 'text',
    media_filename VARCHAR(255) NULL,
    timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    deleted BOOLEAN DEFAULT FALSE
);
```

#### Sessions Table
```sql
CREATE TABLE user_sessions (
    id INT AUTO_INCREMENT PRIMARY KEY,
    username VARCHAR(50) NOT NULL,
    session_id VARCHAR(255) NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    expires_at TIMESTAMP NOT NULL,
    ip_address VARCHAR(45),
    user_agent TEXT
);
```

## 🐛 Troubleshooting

### Common Issues

#### Database Connection
```
Error: Database connection failed
```
**Solution**: Check MySQL service, credentials, and network connectivity.

#### Audio Features
```
Warning: Audio recording/playback unavailable
```
**Solution**: Install audio dependencies:
```bash
pip install sounddevice soundfile pygame
```

#### Port Already in Use
```
Error: Address already in use
```
**Solution**: Change port or kill existing process:
```bash
# Find process using port 5000
lsof -i :5000  # macOS/Linux
netstat -ano | findstr :5000  # Windows

# Kill process or use different port
CHAT_SERVER_PORT=8080 python server_modern.py
```

#### File Upload Issues
```
Error: Upload failed
```
**Solution**: Check upload directory permissions and file size limits.

### Performance Optimization

#### Database
- Create indexes on frequently queried columns
- Use connection pooling for high-traffic scenarios
- Configure MySQL query cache and buffer sizes

#### File Storage
- Use external storage (S3, CDN) for production
- Implement file compression for large uploads
- Regular cleanup of old/unused files

#### Server
- Use reverse proxy (nginx) for production
- Enable gzip compression for HTTP responses
- Configure proper logging levels for production

## 🔐 Security Best Practices

### Production Deployment

1. **Environment Variables**: Use secure environment variable management
2. **HTTPS**: Deploy with SSL/TLS encryption
3. **Firewall**: Restrict database and server ports
4. **Updates**: Keep all dependencies updated
5. **Monitoring**: Implement logging and monitoring
6. **Backups**: Regular database and file backups

### User Security

1. **Strong Passwords**: Enforce complex password requirements
2. **Session Management**: Implement automatic session expiration
3. **Rate Limiting**: Protect against brute force attacks
4. **Input Validation**: Sanitize all user inputs
5. **File Scanning**: Consider malware scanning for uploads

## 📝 API Reference

### Authentication Flow

1. **Registration**: `POST /register` with username/password
2. **Login**: `POST /login` returns session key
3. **Socket Auth**: Connect WebSocket with session key
4. **Session**: Automatic renewal and cleanup

### Message Types

- **`text`**: Plain text messages
- **`image`**: Image files with thumbnails
- **`voice`**: Audio recordings
- **`announcement`**: Admin broadcasts
- **`system`**: Server notifications

### Error Codes

| Code | Description | Action |
|------|-------------|--------|
| 400 | Bad Request | Check input format |
| 401 | Unauthorized | Login required |
| 403 | Forbidden | Insufficient permissions |
| 409 | Conflict | Username already exists |
| 413 | Payload Too Large | Reduce file size |
| 429 | Too Many Requests | Wait and retry |
| 500 | Internal Server Error | Check server logs |

## 🤝 Contributing

### Development Setup

1. Fork the repository
2. Create feature branch: `git checkout -b feature-name`
3. Install development dependencies: `pip install -r requirements.txt`
4. Make changes and test thoroughly
5. Submit pull request with clear description

### Code Style

- Follow PEP 8 style guidelines
- Use type hints for all functions
- Add docstrings for public methods
- Include error handling and logging
- Write tests for new features

### Testing

```bash
# Run manual tests
python test_client.py
python test_server.py

# Test different scenarios
# - Multiple users
# - File uploads
# - Voice messages
# - Error conditions
```

## 📄 License

This project is licensed under the MIT License. See LICENSE file for details.

## 🆘 Support

### Getting Help

1. **Documentation**: Check this README and code comments
2. **Issues**: Search existing GitHub issues
3. **Community**: Join our Discord/Slack community
4. **Contact**: Email support for critical issues

### Reporting Bugs

Please include:
- Operating system and Python version
- Complete error message and stack trace
- Steps to reproduce the issue
- Configuration details (without sensitive data)

---

**Made with ❤️ by the ChatBox Team**

*Secure, Modern, and Beautiful Chat for Everyone*