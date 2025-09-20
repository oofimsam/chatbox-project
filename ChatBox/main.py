import tkinter as tk
from tkinter import ttk, scrolledtext, filedialog, messagebox
import threading
import requests
import socketio
from datetime import datetime
from cryptography.fernet import Fernet
import os
import io
import tempfile
import time
from PIL import Image, ImageTk
import base64
import atexit
import uuid

# Optional audio libraries
try:
    import sounddevice as sd
    import soundfile as sf
except Exception:
    sd = None
    sf = None

try:
    import pygame
    pygame.mixer.pre_init(frequency=22050, size=-16, channels=2, buffer=512)
    pygame.mixer.init()
    AUDIO_BACKEND = 'pygame'
    print("Audio backend: pygame")
except Exception as e:
    AUDIO_BACKEND = None
    print(f"No audio backend available: {e}")

# ... (Config and utility functions remain the same) ...
HTTP_SERVER_URL = os.getenv("CHAT_SERVER_URL", "http://localhost:5000")
WS_SERVER_URL = os.getenv("CHAT_WS_URL", "http://localhost:5000")
UPLOAD_ENDPOINT = f"{HTTP_SERVER_URL}/upload"
MEDIA_BASE = f"{HTTP_SERVER_URL}/media"
COLORS = {'bg':'#2b2b2b','fg':'#ffffff','select_bg':'#404040','select_fg':'#ffffff','entry_bg':'#404040','entry_fg':'#ffffff','button_bg':'#505050','button_fg':'#ffffff','button_active':'#606060','accent':'#0d7377','accent_hover':'#14a085','error':'#ff6b6b','success':'#27ae60','info':'#3498db','you_color':'#00bcd4','other_color':'#ff9800','system_color':'#9e9e9e','admin_color':'#FFD700'}
def iso_to_time(iso_str):
    try:
        from datetime import timezone
        utc_time=datetime.fromisoformat(iso_str.replace('Z','+00:00'));
        if utc_time.tzinfo is None:utc_time=utc_time.replace(tzinfo=timezone.utc)
        local_time=utc_time.astimezone();return local_time.strftime("%H:%M:%S")
    except Exception:return datetime.now().strftime("%H:%M:%S")
def save_bytes_to_temp(prefix,ext,data_bytes):
    if not ext.startswith('.'):ext='.'+ext
    ext=os.path.basename(ext)
    if'..'in ext or'/'in ext or'\\'in ext:raise ValueError("Invalid file extension")
    if len(data_bytes)>50*1024*1024:raise ValueError("File too large")
    try:
        fd,path=tempfile.mkstemp(suffix=ext,prefix=prefix,dir=tempfile.gettempdir())
        try:
            with os.fdopen(fd,"wb")as f:f.write(data_bytes);f.flush();os.fsync(f.fileno())
        except Exception as e:
            try:os.close(fd)
            except:pass
            raise e
        if not os.path.exists(path):raise Exception("Temporary file was not created")
        actual_size=os.path.getsize(path)
        if actual_size!=len(data_bytes):
            try:os.remove(path)
            except:pass
            raise Exception(f"File size mismatch - expected {len(data_bytes)}, got {actual_size}")
        try:os.chmod(path,0o600)
        except:pass
        return path
    except Exception as e:print(f"[ERROR] save_bytes_to_temp failed: {e}");raise e
def cleanup_temp_files():
    try:
        temp_dir=tempfile.gettempdir()
        for file in os.listdir(temp_dir):
            if file.startswith('media_')or file.startswith('tmp'):
                try:os.remove(os.path.join(temp_dir,file))
                except:pass
    except:pass
atexit.register(cleanup_temp_files)
class ImageZoomDialog:
    def __init__(self,parent,image_path,title="Image Zoom"):
        self.parent=parent;self.image_path=image_path
        self.dialog=tk.Toplevel(parent);self.dialog.title(title);self.dialog.configure(bg='black')
        self.dialog.attributes('-topmost',True)
        screen_width=self.dialog.winfo_screenwidth();screen_height=self.dialog.winfo_screenheight()
        width=min(800,screen_width-100);height=min(600,screen_height-100)
        x=(screen_width-width)//2;y=(screen_height-height)//2
        self.dialog.geometry(f"{width}x{height}+{x}+{y}")
        self.image_label=tk.Label(self.dialog,bg='black');self.image_label.pack(expand=True)
        self._load_zoomed_image()
        self.dialog.bind('<Button-1>',self._close);self.image_label.bind('<Button-1>',self._close);self.dialog.bind('<Escape>',self._close)
        self.dialog.transient(parent);self.dialog.grab_set();self.dialog.focus_set()
    def _load_zoomed_image(self):
        try:
            im=Image.open(self.image_path);dialog_width=750;dialog_height=550
            img_width,img_height=im.size;ratio=min(dialog_width/img_width,dialog_height/img_height)
            new_width=int(img_width*ratio);new_height=int(img_height*ratio)
            im_resized=im.resize((new_width,new_height),Image.Resampling.LANCZOS)
            self.zoom_image=ImageTk.PhotoImage(im_resized)
            self.image_label.configure(image=self.zoom_image)
        except Exception as e:self.image_label.configure(text=f"Error loading image: {e}",fg='white',font=('Segoe UI',12))
    def _close(self,event=None):self.dialog.grab_release();self.dialog.destroy()
def apply_dark_theme(root):
    style=ttk.Style()
    try:style.theme_use('clam')
    except:pass
    style.configure('Dark.TFrame',background=COLORS['bg']);style.configure('Dark.TLabel',background=COLORS['bg'],foreground=COLORS['fg'])
    style.configure('Dark.TButton',background=COLORS['button_bg'],foreground=COLORS['button_fg'],focuscolor='none',borderwidth=1)
    style.map('Dark.TButton',background=[('active',COLORS['button_active']),('pressed',COLORS['accent'])])
    style.configure('Accent.TButton',background=COLORS['accent'],foreground='white',focuscolor='none',borderwidth=0)
    style.map('Accent.TButton',background=[('active',COLORS['accent_hover']),('pressed',COLORS['accent'])])
    style.configure('Dark.TEntry',background=COLORS['entry_bg'],foreground=COLORS['entry_fg'],insertcolor=COLORS['fg'],selectbackground=COLORS['select_bg'],selectforeground=COLORS['select_fg'],borderwidth=1)
    root.configure(bg=COLORS['bg'])
class ModernButton(tk.Button):
    def __init__(self,parent,text,command=None,style='normal',**kwargs):
        if style=='accent':bg=COLORS['accent'];fg='white';active_bg=COLORS['accent_hover']
        else:bg=COLORS['button_bg'];fg=COLORS['button_fg'];active_bg=COLORS['button_active']
        super().__init__(parent,text=text,command=command,bg=bg,fg=fg,activebackground=active_bg,activeforeground=fg,relief='flat',borderwidth=0,padx=12,pady=8,font=('Segoe UI',9),cursor='hand2',**kwargs)
        self.bind('<Enter>',lambda e:self.config(bg=active_bg));self.bind('<Leave>',lambda e:self.config(bg=bg))

class ChatApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Encrypted Chat — Modern & Secure")
        self.geometry("900x700")
        self.minsize(700, 500)
        self.configure(bg=COLORS['bg'])
        apply_dark_theme(self)
        self.sio = socketio.Client()
        self.username = None; self.fernet = None; self.syncing_history = False
        self._pending_system_msgs = []; self._message_sending = False
        self.is_admin = False; self.is_muted = False
        self._image_refs = {}; self._temp_files = []
        self._clickable_media = {}; self._is_playing = False
        self._recording = False; self._recorded_frames = []; self._record_path = None
        self._build_login_ui(); self._build_chat_ui()
        self.sio.on("system", self._on_system)
        self.sio.on("chat_history", self._on_chat_history)
        self.sio.on("receive_message", self._on_receive_message)
        self.sio.on("user_status", self._on_user_status)
        self.sio.on("message_deleted", self._on_message_deleted)
        self.sio.on("message_confirmed", self._on_message_confirmed)

    def _build_login_ui(self):
        container=tk.Frame(self,bg=COLORS['bg']);container.pack(expand=True,fill='both')
        login_frame=tk.Frame(container,bg=COLORS['bg']);login_frame.place(relx=0.5,rely=0.5,anchor='center')
        title_label=tk.Label(login_frame,text="🔐 Secure Chat",font=('Segoe UI',24,'bold'),bg=COLORS['bg'],fg=COLORS['accent']);title_label.pack(pady=(0,30))
        subtitle=tk.Label(login_frame,text="Enter your credentials to continue",font=('Segoe UI',11),bg=COLORS['bg'],fg=COLORS['fg']);subtitle.pack(pady=(0,20))
        user_frame=tk.Frame(login_frame,bg=COLORS['bg']);user_frame.pack(fill='x',pady=8)
        tk.Label(user_frame,text="Username",font=('Segoe UI',10,'bold'),bg=COLORS['bg'],fg=COLORS['fg']).pack(anchor='w')
        self.username_var=tk.StringVar()
        username_entry=tk.Entry(user_frame,textvariable=self.username_var,font=('Segoe UI',11),width=25,bg=COLORS['entry_bg'],fg=COLORS['entry_fg'],insertbackground=COLORS['fg'],selectbackground=COLORS['select_bg'],relief='solid',borderwidth=1);username_entry.pack(fill='x',pady=(5,0))
        pass_frame=tk.Frame(login_frame,bg=COLORS['bg']);pass_frame.pack(fill='x',pady=8)
        tk.Label(pass_frame,text="Password",font=('Segoe UI',10,'bold'),bg=COLORS['bg'],fg=COLORS['fg']).pack(anchor='w')
        self.password_var=tk.StringVar()
        password_entry=tk.Entry(pass_frame,textvariable=self.password_var,show="*",font=('Segoe UI',11),width=25,bg=COLORS['entry_bg'],fg=COLORS['entry_fg'],insertbackground=COLORS['fg'],selectbackground=COLORS['select_bg'],relief='solid',borderwidth=1);password_entry.pack(fill='x',pady=(5,0))
        password_entry.bind('<Return>',lambda e:self._on_login())
        self.login_status=tk.Label(login_frame,text="",font=('Segoe UI',9),bg=COLORS['bg'],fg=COLORS['error']);self.login_status.pack(pady=10)
        ModernButton(login_frame,"Login",command=self._on_login,style='accent',width=20).pack(pady=(10,0))
        self.login_frame=container

    def _build_chat_ui(self):
        main_frame=tk.Frame(self,bg=COLORS['bg'])
        header=tk.Frame(main_frame,bg=COLORS['accent'],height=50);header.pack(fill='x');header.pack_propagate(False)
        tk.Label(header,text="🔐 Encrypted Chat",font=('Segoe UI',14,'bold'),bg=COLORS['accent'],fg='white').pack(side='left',padx=15,pady=15)
        chat_container=tk.Frame(main_frame,bg=COLORS['bg']);chat_container.pack(fill='both',expand=True,padx=15,pady=15)
        self.chat_area=scrolledtext.ScrolledText(chat_container,wrap=tk.WORD,state=tk.DISABLED,font=('Segoe UI',11),bg=COLORS['bg'],fg=COLORS['fg'],insertbackground=COLORS['fg'],selectbackground=COLORS['select_bg'],selectforeground=COLORS['select_fg'],relief='solid',borderwidth=1);self.chat_area.pack(fill='both',expand=True)
        self.chat_area.tag_configure("you",foreground=COLORS['you_color'],font=('Segoe UI',11,'bold'));self.chat_area.tag_configure("other",foreground=COLORS['other_color'],font=('Segoe UI',11,'bold'));self.chat_area.tag_configure("system",foreground=COLORS['system_color'],font=('Segoe UI',10,'italic'));self.chat_area.tag_configure("announcement",foreground=COLORS['admin_color'],font=('Segoe UI',12,'bold'))
        input_frame=tk.Frame(main_frame,bg=COLORS['bg']);input_frame.pack(fill='x',padx=15,pady=(0,15))
        self.admin_info=tk.Label(input_frame,text="👑 Admin commands: /announce <msg>, /mute <user>, /unmute <user>, /help",bg=COLORS['bg'],fg=COLORS['accent'],font=('Segoe UI',9))
        media_frame=tk.Frame(input_frame,bg=COLORS['bg']);media_frame.pack(fill='x',pady=(0,10))
        ModernButton(media_frame,"📷 Image",command=self._on_upload_image).pack(side='left',padx=(0,5))
        self.record_btn=ModernButton(media_frame,"🎤 Record",command=self._on_toggle_record);self.record_btn.pack(side='left',padx=5)
        msg_frame=tk.Frame(input_frame,bg=COLORS['bg']);msg_frame.pack(fill='x')
        self.input_text=tk.Text(msg_frame,height=3,font=('Segoe UI',11),bg=COLORS['entry_bg'],fg=COLORS['entry_fg'],insertbackground=COLORS['fg'],selectbackground=COLORS['select_bg'],selectforeground=COLORS['select_fg'],relief='solid',borderwidth=1,wrap='word');self.input_text.pack(side='left',fill='both',expand=True,padx=(0,10))
        self.input_text.bind("<Return>",self._on_enter);self.input_text.bind("<Control-Return>",self._on_ctrl_enter)
        ModernButton(msg_frame,"Send",command=self._send_text_message,style='accent').pack(side='right')
        self.chat_frame=main_frame
        self.chat_area.bind("<Button-1>", self._on_chat_area_click)

    def _on_login(self):
        u=self.username_var.get().strip();p=self.password_var.get()
        if not u or not p:self.login_status.config(text="Please enter both username and password");return
        self.login_status.config(text="Connecting...",fg=COLORS['info'])
        threading.Thread(target=self._login_worker,args=(u,p),daemon=True).start()

    def _login_worker(self,username,password):
        try:r=requests.post(f"{HTTP_SERVER_URL}/login",json={"username":username,"password":password},timeout=8)
        except Exception as e:self.after(0,lambda:self.login_status.config(text=f"Cannot reach server: {str(e)}",fg=COLORS['error']));return
        if not r.ok:
            try:data=r.json();err=data.get("error","Login failed")
            except Exception:err="Login failed"
            self.after(0,lambda:self.login_status.config(text=err,fg=COLORS['error']));return
        data=r.json()
        if not data.get("success"):self.after(0,lambda:self.login_status.config(text=data.get("error","Login failed"),fg=COLORS['error']));return
        try:
            key=data["fernet_key"];self.fernet=Fernet(key.encode())
            self.is_admin=data.get("is_admin",False);self.is_muted=data.get("is_muted",False)
        except Exception:self.after(0,lambda:self.login_status.config(text="Invalid encryption key from server",fg=COLORS['error']));return
        self.username=username;print(f"[LOGIN] User logged in - Admin: {self.is_admin}, Muted: {self.is_muted}")
        self.after(0,self._on_login_success,key)

    def _on_login_success(self, key):
        self.login_frame.pack_forget()
        self.chat_frame.pack(fill='both', expand=True)
        if self.is_admin:
            self.title("Encrypted Chat — Admin Mode")
            self.admin_info.pack(fill='x', pady=(0, 5))
        else:
            self.title("Encrypted Chat — Modern & Secure")
            self.admin_info.pack_forget()
        self.syncing_history = True
        self._pending_system_msgs = []
        threading.Thread(target=self._connect_socket, args=(key,), daemon=True).start()

    def _on_user_status(self, data):
        old_admin = self.is_admin
        self.is_admin = data.get('is_admin', False)
        self.is_muted = data.get('is_muted', False)
        print(f"[STATUS] User status updated - Admin: {self.is_admin}, Muted: {self.is_muted}")
        if self.is_admin != old_admin:
            if self.is_admin:
                self.title("Encrypted Chat — Admin Mode")
                self.admin_info.pack(fill='x', pady=(0, 5))
            else:
                self.title("Encrypted Chat — Modern & Secure")
                self.admin_info.pack_forget()

    def _connect_socket(self, key):
        try:
            self.sio.connect(WS_SERVER_URL, wait_timeout=5)
            self.sio.emit("auth", {"username": self.username, "fernet_key": key})
        except Exception as e:
            self._append_chat("System", f"Failed to connect to server: {e}", tag="system")

    def _on_system(self, data):
        msg = data.get("message", "")
        if self.syncing_history:
            self._pending_system_msgs.append(msg)
        else:
            self._append_chat("System", msg, tag="system")

    def _on_chat_history(self, messages):
        def _process():
            for m in messages:
                try: decrypted = self.fernet.decrypt(m["message"].encode()).decode()
                except Exception: decrypted = "[decryption failed]"
                self._display_message(m['username'], decrypted, m)
            self.syncing_history = False
            for s in self._pending_system_msgs: self._append_chat("System", s, tag="system")
            self._pending_system_msgs = []
        self.after(0, _process)

    def _on_receive_message(self, data):
        def _process():
            try: decrypted = self.fernet.decrypt(data["message"].encode()).decode()
            except Exception: decrypted = "[decryption failed]"
            self._display_message(data['username'], decrypted, data)
        self.after(0, _process)

    def _display_message(self, who, decrypted_msg, msg_data):
        ts = iso_to_time(msg_data.get("timestamp"))
        mtype = msg_data.get("type", "text")
        media_filename = msg_data.get("media_filename")
        message_id = msg_data.get("id")
        can_delete = msg_data.get("can_delete", False)
        tag = "you" if who == self.username else "other"
        if mtype == "announcement":
            tag = "announcement"
            who = "📢 ANNOUNCEMENT"
        if mtype in ("image", "voice") and media_filename:
            full_url = f"{MEDIA_BASE}/{media_filename}"
            threading.Thread(target=self._download_media_and_display, args=(full_url, who, ts, mtype, message_id, can_delete), daemon=True).start()
        else:
            self._append_chat(who, decrypted_msg, tag=tag, ts=ts, message_id=message_id, can_delete=can_delete)

    def _download_media_and_display(self, url, who, ts, mtype, message_id, can_delete):
        try:
            r = requests.get(url, stream=True, timeout=15, headers={'User-Agent': 'ChatApp/1.0', 'Accept': '*/*'})
            if r.status_code == 200:
                ext = os.path.splitext(os.path.basename(url))[1] or (".wav" if mtype == "voice" else ".bin")
                data = r.content
                if len(data) == 0: raise Exception("Downloaded file is empty")
                local_path = save_bytes_to_temp("media_", ext, data)
                self._temp_files.append(local_path)
                def _update_ui():
                    if mtype == "image": self._display_image(local_path, who, ts, message_id, can_delete)
                    elif mtype == "voice": self._display_voice_message(local_path, who, ts, message_id, can_delete)
                self.after(0, _update_ui)
            else:
                self.after(0, lambda: self._append_chat("System", f"❌ Failed to download media: HTTP {r.status_code}", tag="system"))
        except Exception as e:
            self.after(0, lambda: self._append_chat("System", f"❌ Media download error: {e}", tag="system"))

    def _on_chat_area_click(self, event):
        try:
            index = self.chat_area.index(f"@{event.x},{event.y}")
            tags = self.chat_area.tag_names(index)
            for tag in tags:
                if tag in self._clickable_media:
                    media_info = self._clickable_media[tag]
                    media_type = media_info['type']
                    path = media_info['path']
                    if media_type == 'image':
                        self._zoom_image(path)
                        return
                    elif media_type == 'voice':
                        if self._is_playing: return
                        self._is_playing = True
                        self.chat_area.tag_configure(tag, foreground=COLORS['system_color'], underline=False)
                        def on_complete():
                            self._is_playing = False
                            try: self.chat_area.tag_configure(tag, foreground=COLORS['accent'], underline=True)
                            except tk.TclError: pass
                        self._play_audio_safe(path, on_complete=on_complete)
                        return
        except Exception: pass

    def _display_image(self, local_path, who, ts, message_id=None, can_delete=False):
        try:
            im = Image.open(local_path); im.thumbnail((300, 300), Image.Resampling.LANCZOS)
            tkimg = ImageTk.PhotoImage(im)
            unique_key = f"img_{message_id or str(uuid.uuid4())}"; self._image_refs[unique_key] = tkimg
            self.chat_area.config(state=tk.NORMAL)
            img_tag = f"clickable_{unique_key}"
            self._clickable_media[img_tag] = {'type': 'image', 'path': local_path}
            message_body = tk.Frame(self.chat_area, bg=COLORS['bg'])
            tk.Label(message_body, text=f"[{ts}] {who}:\n", fg=COLORS['you_color'] if who == self.username else COLORS['other_color'], bg=COLORS['bg'], font=('Segoe UI', 11, 'bold')).pack(anchor='w')
            img_label = tk.Label(message_body, image=tkimg, bg=COLORS['bg'], cursor="hand2"); img_label.pack()
            img_label.bind("<Button-1>", lambda e, p=local_path: self._zoom_image(p))
            self.chat_area.window_create(tk.END, window=message_body)
            self.chat_area.insert(tk.END, '\n\n')
            if can_delete and message_id:
                msg_tag = f"msg_{message_id}"
                self.chat_area.tag_add(msg_tag, message_body, f"{message_body}.+1c") # Incorrect usage
                self.chat_area.tag_bind(msg_tag, "<Button-3>", lambda e, mid=message_id: self._show_delete_menu(e, mid))
            self.chat_area.config(state=tk.DISABLED); self.chat_area.yview(tk.END)
        except Exception as e: self._append_chat("System", f"❌ Error displaying image: {e}", tag="system")

    def _display_voice_message(self, local_path, who, ts, message_id=None, can_delete=False):
        self._append_chat(who, "🎤 [Play Voice Message]", ts=ts, message_id=message_id, can_delete=can_delete)
        # This is simplified. Needs proper implementation later.

    def _show_delete_menu(self, event, message_id):
        context_menu=tk.Menu(self,tearoff=0,bg=COLORS['bg'],fg=COLORS['fg'],activebackground=COLORS['accent'],activeforeground='white')
        context_menu.add_command(label="🗑️ Delete Message",command=lambda:self._confirm_delete_message(message_id))
        context_menu.tk_popup(event.x_root,event.y_root)

    def _confirm_delete_message(self, message_id):
        if messagebox.askyesno("Delete Message","Are you sure you want to delete this message?",icon='warning'):
            self._delete_message(message_id)

    def _play_audio_safe(self, path, on_complete):
        def _play_thread():
            try:
                if not os.path.exists(path)or os.path.getsize(path)==0:self.after(0,on_complete);return
                if AUDIO_BACKEND!='pygame':self.after(0,on_complete);return
                pygame.mixer.stop();sound=pygame.mixer.Sound(path);channel=sound.play()
                if not channel:raise pygame.error("Failed to get audio channel")
                while channel.get_busy():time.sleep(0.1)
            except Exception: pass
            finally: self.after(0, on_complete)
        threading.Thread(target=_play_thread, daemon=True).start()

    def _on_upload_image(self):
        fpath = filedialog.askopenfilename(filetypes=[("Images", "*.png *.jpg *.jpeg *.gif")])
        if not fpath: return
        threading.Thread(target=self._upload_and_send_media, args=(fpath, "image"), daemon=True).start()

    def _delete_message(self, message_id):
        self.sio.emit("delete_message", {"message_id": message_id})

    def _upload_and_send_media(self, filepath, mtype):
        try:
            with open(filepath, "rb") as f:
                files = {"file": (os.path.basename(filepath), f)}
                r = requests.post(UPLOAD_ENDPOINT, files=files, timeout=30)
            if not r.ok: raise Exception(f"Upload failed: {r.status_code}")
            data = r.json()
            if not data.get("success"): raise Exception(data.get('error', 'Unknown upload error'))
            filename = data["filename"]
            temp_id = f"temp_{uuid.uuid4()}"
            enc = self.fernet.encrypt(filename.encode()).decode()
            self.sio.emit("send_message", {"username": self.username, "message": enc, "type": mtype, "media_filename": filename, "temp_id": temp_id})
            ts = datetime.now().strftime("%H:%M:%S")
            if mtype == "image": self._display_image(filepath, self.username, ts, temp_id, can_delete=True)
            elif mtype == "voice": self._display_voice_message(filepath, self.username, ts, temp_id, can_delete=True)
        except Exception as e: self._append_chat("System", f"❌ Failed to send media: {e}", tag="system")

    def _on_toggle_record(self):
        if self._recording: self._recording = False; self.record_btn.config(text="🎤 Record")
        else:
            if sd is None: messagebox.showerror("Missing Dependencies", "sounddevice is required for recording."); return
            self._recording = True; self.record_btn.config(text="⏹ Stop")
            threading.Thread(target=self._record_voice_thread, daemon=True).start()

    def _record_voice_thread(self):
        try:
            temp_file = tempfile.NamedTemporaryFile(delete=False, suffix=".wav"); temp_path = temp_file.name; temp_file.close()
            with sf.SoundFile(temp_path, mode='w', samplerate=16000, channels=1, subtype='PCM_16') as file:
                def callback(indata, frames, time, status):
                    if not self._recording: raise sd.CallbackStop()
                    file.write(indata)
                with sd.InputStream(samplerate=16000, channels=1, callback=callback):
                    while self._recording: sd.sleep(100)
            self._upload_and_send_media(temp_path, "voice")
        except Exception as e: self._append_chat("System", f"❌ Recording error: {e}", tag="system")
        finally: self._recording = False; self.after(0, lambda: self.record_btn.config(text="🎤 Record"))

    def _on_enter(self, event): self._send_text_message(); return "break"
    def _on_ctrl_enter(self, event): return None

    def _on_message_deleted(self, data):
        message_id = data.get('message_id')
        message_tag = f"msg_{message_id}"
        ranges = self.chat_area.tag_ranges(message_tag)
        if ranges:
            start_pos = ranges[0]
            self.chat_area.config(state=tk.NORMAL)
            self.chat_area.delete(start_pos, ranges[1])
            self.chat_area.insert(start_pos, f"🗑️ [{datetime.now().strftime('%H:%M:%S')}] [Message deleted]\n\n")
            self.chat_area.tag_delete(message_tag)
            self.chat_area.config(state=tk.DISABLED)

    def _on_message_confirmed(self, data):
        temp_id, real_id = data.get("temp_id"), data.get("real_id")
        if not (temp_id and real_id): return
        temp_tag, real_tag = f"msg_{temp_id}", f"msg_{real_id}"
        ranges = self.chat_area.tag_ranges(temp_tag)
        if ranges:
            self.chat_area.tag_remove(temp_tag, ranges[0], ranges[1])
            self.chat_area.tag_add(real_tag, ranges[0], ranges[1])
            self.chat_area.tag_bind(real_tag, "<Button-3>", lambda e, mid=real_id: self._show_delete_menu(e, mid))

    def _send_text_message(self):
        txt = self.input_text.get("1.0", tk.END).strip()
        if not txt: return
        self.input_text.delete("1.0", tk.END)
        try:
            temp_id = f"temp_{uuid.uuid4()}"
            enc = self.fernet.encrypt(txt.encode()).decode()
            self.sio.emit("send_message", {"username": self.username, "message": enc, "type": "text", "temp_id": temp_id})
            if not txt.startswith('/'): self._append_chat(self.username, txt, tag="you", ts=datetime.now().strftime("%H:%M:%S"), message_id=temp_id, can_delete=True)
        except Exception as e: self._append_chat("System", f"❌ Failed to send message: {e}", tag="system")

    def _append_chat(self, who, message, tag="other", ts=None, message_id=None, can_delete=False):
        self.chat_area.config(state=tk.NORMAL)
        start_index = self.chat_area.index(tk.INSERT)
        ts = ts or datetime.now().strftime("%H:%M:%S")
        self.chat_area.insert(tk.END, f"[{ts}] {who}: ", tag)
        self.chat_area.insert(tk.END, f"{message}\n\n")
        if can_delete and message_id:
            message_tag = f"msg_{message_id}"
            self.chat_area.tag_add(message_tag, start_index, f"{start_index} + {len(message)+len(who)+len(ts)+6} chars")
            self.chat_area.tag_bind(message_tag, "<Button-3>", lambda e, mid=message_id: self._show_delete_menu(e, mid))
        self.chat_area.config(state=tk.DISABLED)
        self.chat_area.yview(tk.END)

    def _cleanup_resources(self):
        self._recording = False
        if AUDIO_BACKEND == 'pygame': pygame.mixer.quit()
        cleanup_temp_files()
        if self.sio and self.sio.connected: self.sio.disconnect()
    def on_close(self): self._cleanup_resources(); self.destroy()

if __name__ == "__main__":
    app = ChatApp()
    app.protocol("WM_DELETE_WINDOW", app.on_close)
    try: app.mainloop()
    except KeyboardInterrupt: app.on_close()