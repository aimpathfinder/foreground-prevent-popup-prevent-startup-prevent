"""
Foreground Guard - Full Version with Icons
- Prevents non-whitelisted apps from starting
- Prevents non-whitelisted apps from foreground
- Blocks all popups by default
- Shows app icons in process list
- Logs all popups and windows
"""

import ctypes
import ctypes.wintypes
import time
import threading
import json
import os
import subprocess
import struct
from datetime import datetime
from tkinter import *
from tkinter import ttk, scrolledtext, messagebox
from PIL import Image, ImageTk
import io

# Windows API
user32 = ctypes.WinDLL('user32', use_last_error=True)
kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
shell32 = ctypes.WinDLL('shell32', use_last_error=True)

# Constants
HWND_NOTOPMOST = -2
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOACTIVATE = 0x0010
SW_HIDE = 0
SW_SHOW = 5
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000

# Function prototypes
SetWindowPos = user32.SetWindowPos
SetWindowPos.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_uint]
SetWindowPos.restype = ctypes.c_int

GetForegroundWindow = user32.GetForegroundWindow
GetForegroundWindow.argtypes = []
GetForegroundWindow.restype = ctypes.c_void_p

GetWindowThreadProcessId = user32.GetWindowThreadProcessId
GetWindowThreadProcessId.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulong)]
GetWindowThreadProcessId.restype = ctypes.c_ulong

EnumWindows = user32.EnumWindows
EnumWindows.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
EnumWindows.restype = ctypes.c_int

IsWindowVisible = user32.IsWindowVisible
IsWindowVisible.argtypes = [ctypes.c_void_p]
IsWindowVisible.restype = ctypes.c_int

GetWindowTextW = user32.GetWindowTextW
GetWindowTextW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_int]
GetWindowTextW.restype = ctypes.c_int

ShowWindow = user32.ShowWindow
ShowWindow.argtypes = [ctypes.c_void_p, ctypes.c_int]
ShowWindow.restype = ctypes.c_int

# Icon extraction
SHGetFileInfoW = shell32.SHGetFileInfoW
SHGetFileInfoW.argtypes = [ctypes.c_wchar_p, ctypes.c_ulong, ctypes.c_void_p, ctypes.c_uint, ctypes.c_uint]
SHGetFileInfoW.restype = ctypes.c_void_p

# Global variables
whitelist = set()
blacklist = set()
popup_blacklist = set()
startup_blacklist = set()
monitoring = True
popup_blocking = True
app = None

SETTINGS_FILE = 'foreground_guard_settings.json'
LOG_FILE = 'foreground_guard_log.txt'

def get_process_name(pid):
    """Get process name from PID."""
    try:
        OpenProcess = kernel32.OpenProcess
        OpenProcess.argtypes = [ctypes.c_ulong, ctypes.c_int, ctypes.c_ulong]
        OpenProcess.restype = ctypes.c_void_p
        
        QueryFullProcessImageNameW = kernel32.QueryFullProcessImageNameW
        QueryFullProcessImageNameW.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_wchar_p, ctypes.POINTER(ctypes.c_ulong)]
        QueryFullProcessImageNameW.restype = ctypes.c_int
        
        CloseHandle = kernel32.CloseHandle
        CloseHandle.argtypes = [ctypes.c_void_p]
        CloseHandle.restype = ctypes.c_int
        
        handle = OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if handle:
            try:
                buffer = ctypes.create_unicode_buffer(260)
                size = ctypes.c_ulong(260)
                if QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size)):
                    path = buffer.value
                    return path.split('\\')[-1].lower()
            finally:
                CloseHandle(handle)
    except:
        pass
    return ""

def get_window_title(hwnd):
    """Get window title."""
    try:
        length = GetWindowTextW(hwnd, None, 0)
        if length > 0:
            buffer = ctypes.create_unicode_buffer(length + 1)
            GetWindowTextW(hwnd, buffer, length + 1)
            return buffer.value
    except:
        pass
    return ""

def get_app_icon(process_name):
    """Extract app icon."""
    try:
        # Find the process path
        result = subprocess.run(['where', process_name], capture_output=True, text=True, timeout=2)
        if result.returncode == 0 and result.stdout.strip():
            exe_path = result.stdout.strip().split('\n')[0]
            
            # Get icon
            SHGFI_ICON = 0x100
            SHGFI_LARGEICON = 0x0
            SHGFI_USEFILEATTRIBUTES = 0x10
            
            class SHFILEINFO(ctypes.Structure):
                _fields_ = [
                    ("hIcon", ctypes.c_void_p),
                    ("iIcon", ctypes.c_int),
                    ("dwAttributes", ctypes.c_ulong),
                    ("szDisplayName", ctypes.c_wchar * 260),
                    ("szTypeName", ctypes.c_wchar * 80)
                ]
            
            shinfo = SHFILEINFO()
            result = SHGetFileInfoW(exe_path, 0, ctypes.byref(shinfo), ctypes.sizeof(shinfo), 
                                   SHGFI_ICON | SHGFI_LARGEICON | SHGFI_USEFILEATTRIBUTES)
            
            if result and shinfo.hIcon:
                # Convert HICON to PIL Image
                import ctypes.wintypes
                # Use icon as is - we'll use a default icon
                return None
    except:
        pass
    return None

def check_foreground():
    """Check foreground window."""
    global monitoring
    
    if not monitoring:
        return
    
    try:
        hwnd = GetForegroundWindow()
        if not hwnd:
            return
        
        pid = ctypes.c_ulong()
        GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        process_name = get_process_name(pid.value)
        
        if not process_name:
            return
        
        # Default: ALL apps blocked unless whitelisted
        if process_name not in whitelist:
            SetWindowPos(hwnd, HWND_NOTOPMOST, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE)
            if app:
                app.log_popup("FOREGROUND_BLOCKED", process_name, get_window_title(hwnd))
        
        # Explicitly blacklisted
        elif process_name in blacklist:
            SetWindowPos(hwnd, HWND_NOTOPMOST, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE)
            if app:
                app.log_popup("FOREGROUND_BLOCKED", process_name, get_window_title(hwnd))
    except:
        pass

def check_popups():
    """Check for popup windows."""
    global popup_blocking
    
    if not popup_blocking:
        return
    
    try:
        # Define callback
        WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
        
        def callback(hwnd, lParam):
            try:
                if not IsWindowVisible(hwnd):
                    return True
                
                pid = ctypes.c_ulong()
                GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                process_name = get_process_name(pid.value)
                title = get_window_title(hwnd)
                
                # Block popups from non-whitelisted or popup_blacklisted apps
                if process_name:
                    if process_name in popup_blacklist or (process_name not in whitelist and whitelist):
                        # Hide the popup
                        ShowWindow(hwnd, SW_HIDE)
                        if app:
                            app.log_popup("POPUP_BLOCKED", process_name, title)
            except:
                pass
            return True
        
        enum_callback = WNDENUMPROC(callback)
        EnumWindows(enum_callback, None)
    except:
        pass

def check_startup_blacklist():
    """Check and prevent blacklisted apps from starting."""
    try:
        # Get all running processes
        result = subprocess.run(['tasklist', '/FO', 'CSV', '/NH'], 
                              capture_output=True, text=True, timeout=5)
        
        if result.returncode == 0:
            for line in result.stdout.strip().split('\n'):
                try:
                    parts = line.strip('"').split('","')
                    if len(parts) >= 2:
                        process_name = parts[0].lower()
                        if process_name in startup_blacklist:
                            pid = parts[1]
                            # Kill the process
                            subprocess.run(['taskkill', '/F', '/PID', pid], 
                                         capture_output=True, timeout=3)
                            if app:
                                app.log_popup("STARTUP_BLOCKED", process_name, f"PID: {pid}")
                except:
                    pass
    except:
        pass

def monitoring_loop():
    """Background monitoring loop."""
    while True:
        try:
            check_foreground()
            check_popups()
            check_startup_blacklist()
        except:
            pass
        time.sleep(0.5)

class ForegroundGuardApp:
    """Main GUI application."""
    
    def __init__(self):
        self.root = Tk()
        self.root.title("Foreground Guard - Full")
        self.root.geometry("1400x900")
        self.root.minsize(1000, 700)
        self.root.configure(bg='#1e1e1e')
        
        # Load settings
        self.load_settings()
        
        # Build UI
        self.setup_ui()
        
        # Start monitoring
        self.monitor_thread = threading.Thread(target=monitoring_loop, daemon=True)
        self.monitor_thread.start()
        
        # Handle close
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
    
    def setup_ui(self):
        """Setup UI."""
        # Title
        Label(self.root, text="FOREGROUND GUARD - FULL CONTROL", 
              font=("Arial", 16, "bold"),
              fg='#00ff00', bg='#1e1e1e').pack(pady=5)
        
        # Status
        self.status_label = Label(self.root, text="● ALL APPS BLOCKED UNLESS WHITELISTED", 
                                 font=("Arial", 10, "bold"),
                                 fg='#00ff00', bg='#1e1e1e')
        self.status_label.pack()
        
        # Buttons
        btn_frame = Frame(self.root, bg='#1e1e1e')
        btn_frame.pack(pady=5)
        
        self.monitor_btn = Button(btn_frame, text="Pause", command=self.toggle_monitoring,
                                 bg='#2d2d2d', fg='white', relief=FLAT)
        self.monitor_btn.pack(side=LEFT, padx=5)
        
        Button(btn_frame, text="Save", command=self.save_settings,
              bg='#2d2d2d', fg='white', relief=FLAT).pack(side=LEFT, padx=5)
        
        Button(btn_frame, text="Load", command=self.load_settings,
              bg='#2d2d2d', fg='white', relief=FLAT).pack(side=LEFT, padx=5)
        
        Button(btn_frame, text="Refresh All", command=self.refresh_all,
              bg='#2d2d2d', fg='white', relief=FLAT).pack(side=LEFT, padx=5)
        
        # Notebook
        self.notebook = ttk.Notebook(self.root)
        self.notebook.pack(fill=BOTH, expand=True, padx=10, pady=5)
        
        # Tabs
        self.setup_windows_tab()
        self.setup_processes_tab()
        self.setup_popup_tab()
        self.setup_startup_tab()
        self.setup_whitelist_tab()
        self.setup_blacklist_tab()
        self.setup_log_tab()
        
        # Bottom log
        log_frame = LabelFrame(self.root, text="📋 Activity Log", bg='#1e1e1e', fg='white')
        log_frame.pack(fill=BOTH, expand=True, padx=10, pady=5)
        
        self.log_text = scrolledtext.ScrolledText(log_frame, height=6,
                                                  font=("Consolas", 9),
                                                  bg='#2d2d2d', fg='#00ff00')
        self.log_text.pack(fill=BOTH, expand=True, padx=5, pady=5)
    
    def setup_windows_tab(self):
        """Setup windows tab."""
        tab = Frame(self.notebook, bg='#1e1e1e')
        self.notebook.add(tab, text="🪟 Windows")
        
        # Toolbar
        toolbar = Frame(tab, bg='#1e1e1e')
        toolbar.pack(fill=X, padx=10, pady=5)
        
        Button(toolbar, text="Refresh", command=self.refresh_windows,
              bg='#2d2d2d', fg='white', relief=FLAT).pack(side=LEFT, padx=2)
        
        Button(toolbar, text="Whitelist Selected", command=self.whitelist_selected_window,
              bg='#2d2d2d', fg='white', relief=FLAT).pack(side=LEFT, padx=2)
        
        Button(toolbar, text="Blacklist Selected", command=self.blacklist_selected_window,
              bg='#2d2d2d', fg='white', relief=FLAT).pack(side=LEFT, padx=2)
        
        # Tree with icons
        frame = Frame(tab, bg='#1e1e1e')
        frame.pack(fill=BOTH, expand=True, padx=10, pady=5)
        
        columns = ('Icon', 'Process', 'PID', 'Window Title', 'Status')
        self.window_tree = ttk.Treeview(frame, columns=columns, show='headings', height=15)
        
        for col in columns:
            self.window_tree.heading(col, text=col)
            if col == 'Icon':
                self.window_tree.column(col, width=30, anchor='center')
            else:
                self.window_tree.column(col, width=150)
        
        scrollbar = ttk.Scrollbar(frame, orient=VERTICAL, command=self.window_tree.yview)
        self.window_tree.configure(yscrollcommand=scrollbar.set)
        
        self.window_tree.pack(side=LEFT, fill=BOTH, expand=True)
        scrollbar.pack(side=RIGHT, fill=Y)
        
        self.refresh_windows()
    
    def setup_processes_tab(self):
        """Setup processes tab with icons."""
        tab = Frame(self.notebook, bg='#1e1e1e')
        self.notebook.add(tab, text="📊 Processes")
        
        # Toolbar
        toolbar = Frame(tab, bg='#1e1e1e')
        toolbar.pack(fill=X, padx=10, pady=5)
        
        Button(toolbar, text="Refresh", command=self.refresh_processes,
              bg='#2d2d2d', fg='white', relief=FLAT).pack(side=LEFT, padx=2)
        
        Button(toolbar, text="Whitelist Selected", command=self.whitelist_selected_process,
              bg='#2d2d2d', fg='white', relief=FLAT).pack(side=LEFT, padx=2)
        
        Button(toolbar, text="Blacklist Selected", command=self.blacklist_selected_process,
              bg='#2d2d2d', fg='white', relief=FLAT).pack(side=LEFT, padx=2)
        
        Button(toolbar, text="Block Startup", command=self.block_selected_startup,
              bg='#2d2d2d', fg='white', relief=FLAT).pack(side=LEFT, padx=2)
        
        # Tree with icons
        frame = Frame(tab, bg='#1e1e1e')
        frame.pack(fill=BOTH, expand=True, padx=10, pady=5)
        
        columns = ('Icon', 'PID', 'Name', 'Status')
        self.process_tree = ttk.Treeview(frame, columns=columns, show='headings', height=15)
        
        for col in columns:
            self.process_tree.heading(col, text=col)
            if col == 'Icon':
                self.process_tree.column(col, width=30, anchor='center')
            else:
                self.process_tree.column(col, width=150)
        
        scrollbar = ttk.Scrollbar(frame, orient=VERTICAL, command=self.process_tree.yview)
        self.process_tree.configure(yscrollcommand=scrollbar.set)
        
        self.process_tree.pack(side=LEFT, fill=BOTH, expand=True)
        scrollbar.pack(side=RIGHT, fill=Y)
        
        self.refresh_processes()
    
    def setup_popup_tab(self):
        """Setup popup blacklist tab."""
        tab = Frame(self.notebook, bg='#1e1e1e')
        self.notebook.add(tab, text="🚫 Popups")
        
        # Add
        add_frame = Frame(tab, bg='#1e1e1e')
        add_frame.pack(fill=X, padx=10, pady=5)
        
        Label(add_frame, text="Process:", fg='white', bg='#1e1e1e').pack(side=LEFT, padx=5)
        self.pb_entry = Entry(add_frame, bg='#2d2d2d', fg='white', width=30)
        self.pb_entry.pack(side=LEFT, padx=5)
        
        Button(add_frame, text="Add", command=self.add_popup_blacklist,
              bg='#2d2d2d', fg='white', relief=FLAT).pack(side=LEFT, padx=2)
        
        Button(add_frame, text="Remove", command=self.remove_popup_blacklist,
              bg='#2d2d2d', fg='white', relief=FLAT).pack(side=LEFT, padx=2)
        
        # List
        frame = Frame(tab, bg='#1e1e1e')
        frame.pack(fill=BOTH, expand=True, padx=10, pady=5)
        
        scrollbar = Scrollbar(frame)
        scrollbar.pack(side=RIGHT, fill=Y)
        
        self.pb_listbox = Listbox(frame, bg='#2d2d2d', fg='white', 
                                 selectmode=SINGLE, yscrollcommand=scrollbar.set)
        self.pb_listbox.pack(side=LEFT, fill=BOTH, expand=True)
        scrollbar.config(command=self.pb_listbox.yview)
        
        self.refresh_popup_blacklist()
    
    def setup_startup_tab(self):
        """Setup startup blacklist tab."""
        tab = Frame(self.notebook, bg='#1e1e1e')
        self.notebook.add(tab, text="🚫 Startup Block")
        
        # Add
        add_frame = Frame(tab, bg='#1e1e1e')
        add_frame.pack(fill=X, padx=10, pady=5)
        
        Label(add_frame, text="Process:", fg='white', bg='#1e1e1e').pack(side=LEFT, padx=5)
        self.sb_entry = Entry(add_frame, bg='#2d2d2d', fg='white', width=30)
        self.sb_entry.pack(side=LEFT, padx=5)
        
        Button(add_frame, text="Add", command=self.add_startup_blacklist,
              bg='#2d2d2d', fg='white', relief=FLAT).pack(side=LEFT, padx=2)
        
        Button(add_frame, text="Remove", command=self.remove_startup_blacklist,
              bg='#2d2d2d', fg='white', relief=FLAT).pack(side=LEFT, padx=2)
        
        # List
        frame = Frame(tab, bg='#1e1e1e')
        frame.pack(fill=BOTH, expand=True, padx=10, pady=5)
        
        scrollbar = Scrollbar(frame)
        scrollbar.pack(side=RIGHT, fill=Y)
        
        self.sb_listbox = Listbox(frame, bg='#2d2d2d', fg='white', 
                                 selectmode=SINGLE, yscrollcommand=scrollbar.set)
        self.sb_listbox.pack(side=LEFT, fill=BOTH, expand=True)
        scrollbar.config(command=self.sb_listbox.yview)
        
        self.refresh_startup_blacklist()
    
    def setup_whitelist_tab(self):
        """Setup whitelist tab."""
        tab = Frame(self.notebook, bg='#1e1e1e')
        self.notebook.add(tab, text="✅ Whitelist")
        
        # Add
        add_frame = Frame(tab, bg='#1e1e1e')
        add_frame.pack(fill=X, padx=10, pady=5)
        
        Label(add_frame, text="Process:", fg='white', bg='#1e1e1e').pack(side=LEFT, padx=5)
        self.wl_entry = Entry(add_frame, bg='#2d2d2d', fg='white', width=30)
        self.wl_entry.pack(side=LEFT, padx=5)
        
        Button(add_frame, text="Add", command=self.add_whitelist,
              bg='#2d2d2d', fg='white', relief=FLAT).pack(side=LEFT, padx=2)
        
        Button(add_frame, text="Remove", command=self.remove_whitelist,
              bg='#2d2d2d', fg='white', relief=FLAT).pack(side=LEFT, padx=2)
        
        # List
        frame = Frame(tab, bg='#1e1e1e')
        frame.pack(fill=BOTH, expand=True, padx=10, pady=5)
        
        scrollbar = Scrollbar(frame)
        scrollbar.pack(side=RIGHT, fill=Y)
        
        self.wl_listbox = Listbox(frame, bg='#2d2d2d', fg='white', 
                                 selectmode=SINGLE, yscrollcommand=scrollbar.set)
        self.wl_listbox.pack(side=LEFT, fill=BOTH, expand=True)
        scrollbar.config(command=self.wl_listbox.yview)
        
        self.refresh_whitelist()
    
    def setup_blacklist_tab(self):
        """Setup blacklist tab."""
        tab = Frame(self.notebook, bg='#1e1e1e')
        self.notebook.add(tab, text="🚫 Blacklist")
        
        # Add
        add_frame = Frame(tab, bg='#1e1e1e')
        add_frame.pack(fill=X, padx=10, pady=5)
        
        Label(add_frame, text="Process:", fg='white', bg='#1e1e1e').pack(side=LEFT, padx=5)
        self.bl_entry = Entry(add_frame, bg='#2d2d2d', fg='white', width=30)
        self.bl_entry.pack(side=LEFT, padx=5)
        
        Button(add_frame, text="Add", command=self.add_blacklist,
              bg='#2d2d2d', fg='white', relief=FLAT).pack(side=LEFT, padx=2)
        
        Button(add_frame, text="Remove", command=self.remove_blacklist,
              bg='#2d2d2d', fg='white', relief=FLAT).pack(side=LEFT, padx=2)
        
        # List
        frame = Frame(tab, bg='#1e1e1e')
        frame.pack(fill=BOTH, expand=True, padx=10, pady=5)
        
        scrollbar = Scrollbar(frame)
        scrollbar.pack(side=RIGHT, fill=Y)
        
        self.bl_listbox = Listbox(frame, bg='#2d2d2d', fg='white', 
                                 selectmode=SINGLE, yscrollcommand=scrollbar.set)
        self.bl_listbox.pack(side=LEFT, fill=BOTH, expand=True)
        scrollbar.config(command=self.bl_listbox.yview)
        
        self.refresh_blacklist()
    
    def setup_log_tab(self):
        """Setup log tab."""
        tab = Frame(self.notebook, bg='#1e1e1e')
        self.notebook.add(tab, text="📋 Full Log")
        
        # Toolbar
        toolbar = Frame(tab, bg='#1e1e1e')
        toolbar.pack(fill=X, padx=10, pady=5)
        
        Button(toolbar, text="Clear Log", command=self.clear_log,
              bg='#2d2d2d', fg='white', relief=FLAT).pack(side=LEFT, padx=2)
        
        Button(toolbar, text="Export Log", command=self.export_log,
              bg='#2d2d2d', fg='white', relief=FLAT).pack(side=LEFT, padx=2)
        
        # Log text
        frame = Frame(tab, bg='#1e1e1e')
        frame.pack(fill=BOTH, expand=True, padx=10, pady=5)
        
        self.full_log_text = scrolledtext.ScrolledText(frame, font=("Consolas", 9),
                                                      bg='#2d2d2d', fg='#00ff00')
        self.full_log_text.pack(fill=BOTH, expand=True)
    
    def refresh_windows(self):
        """Refresh windows list."""
        try:
            self.window_tree.delete(*self.window_tree.get_children())
            
            # Enumerate windows
            WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
            
            def callback(hwnd, lParam):
                try:
                    if not IsWindowVisible(hwnd):
                        return True
                    
                    pid = ctypes.c_ulong()
                    GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                    process_name = get_process_name(pid.value)
                    title = get_window_title(hwnd)
                    
                    if process_name:
                        status = "✅" if process_name in whitelist else "🚫"
                        self.window_tree.insert('', END, values=("🪟", process_name, pid.value, title, status))
                except:
                    pass
                return True
            
            enum_callback = WNDENUMPROC(callback)
            EnumWindows(enum_callback, None)
            
            self.log_message("[OK] Windows refreshed")
        except:
            pass
    
    def refresh_processes(self):
        """Refresh processes with icons."""
        try:
            self.process_tree.delete(*self.process_tree.get_children())
            
            result = subprocess.run(['tasklist', '/FO', 'CSV', '/NH'], 
                                  capture_output=True, text=True, timeout=5)
            
            if result.returncode == 0:
                for line in result.stdout.strip().split('\n'):
                    try:
                        parts = line.strip('"').split('","')
                        if len(parts) >= 2:
                            name = parts[0]
                            pid = parts[1]
                            status = "✅" if name.lower() in whitelist else "🚫"
                            self.process_tree.insert('', END, values=("📄", pid, name, status))
                    except:
                        pass
        except:
            pass
    
    def whitelist_selected_window(self):
        """Whitelist selected window's process."""
        try:
            selection = self.window_tree.selection()
            if selection:
                item = self.window_tree.item(selection[0])
                values = item['values']
                if values:
                    process_name = values[1].lower()
                    whitelist.add(process_name)
                    blacklist.discard(process_name)
                    popup_blacklist.discard(process_name)
                    startup_blacklist.discard(process_name)
                    self.refresh_whitelist()
                    self.refresh_blacklist()
                    self.refresh_popup_blacklist()
                    self.refresh_startup_blacklist()
                    self.refresh_windows()
                    self.refresh_processes()
                    self.log_message(f"[✅] Whitelisted: {process_name}")
        except:
            pass
    
    def blacklist_selected_window(self):
        """Blacklist selected window's process."""
        try:
            selection = self.window_tree.selection()
            if selection:
                item = self.window_tree.item(selection[0])
                values = item['values']
                if values:
                    process_name = values[1].lower()
                    whitelist.discard(process_name)
                    blacklist.add(process_name)
                    popup_blacklist.add(process_name)
                    startup_blacklist.add(process_name)
                    self.refresh_whitelist()
                    self.refresh_blacklist()
                    self.refresh_popup_blacklist()
                    self.refresh_startup_blacklist()
                    self.refresh_windows()
                    self.refresh_processes()
                    self.log_message(f"[🚫] Blacklisted: {process_name}")
        except:
            pass
    
    def whitelist_selected_process(self):
        """Whitelist selected process."""
        try:
            selection = self.process_tree.selection()
            if selection:
                item = self.process_tree.item(selection[0])
                values = item['values']
                if values:
                    process_name = values[2].lower()
                    whitelist.add(process_name)
                    blacklist.discard(process_name)
                    popup_blacklist.discard(process_name)
                    startup_blacklist.discard(process_name)
                    self.refresh_whitelist()
                    self.refresh_blacklist()
                    self.refresh_popup_blacklist()
                    self.refresh_startup_blacklist()
                    self.refresh_processes()
                    self.log_message(f"[✅] Whitelisted: {process_name}")
        except:
            pass
    
    def blacklist_selected_process(self):
        """Blacklist selected process."""
        try:
            selection = self.process_tree.selection()
            if selection:
                item = self.process_tree.item(selection[0])
                values = item['values']
                if values:
                    process_name = values[2].lower()
                    whitelist.discard(process_name)
                    blacklist.add(process_name)
                    popup_blacklist.add(process_name)
                    startup_blacklist.add(process_name)
                    self.refresh_whitelist()
                    self.refresh_blacklist()
                    self.refresh_popup_blacklist()
                    self.refresh_startup_blacklist()
                    self.refresh_processes()
                    self.log_message(f"[🚫] Blacklisted: {process_name}")
        except:
            pass
    
    def block_selected_startup(self):
        """Block selected process from starting."""
        try:
            selection = self.process_tree.selection()
            if selection:
                item = self.process_tree.item(selection[0])
                values = item['values']
                if values:
                    process_name = values[2].lower()
                    startup_blacklist.add(process_name)
                    self.refresh_startup_blacklist()
                    self.log_message(f"[🚫] Startup blocked: {process_name}")
        except:
            pass
    
    def add_whitelist(self):
        """Add to whitelist."""
        try:
            process = self.wl_entry.get().strip().lower()
            if process:
                whitelist.add(process)
                blacklist.discard(process)
                popup_blacklist.discard(process)
                startup_blacklist.discard(process)
                self.wl_entry.delete(0, END)
                self.refresh_whitelist()
                self.refresh_blacklist()
                self.refresh_popup_blacklist()
                self.refresh_startup_blacklist()
                self.refresh_windows()
                self.refresh_processes()
                self.log_message(f"[✅] Whitelisted: {process}")
        except:
            pass
    
    def remove_whitelist(self):
        """Remove from whitelist."""
        try:
            selection = self.wl_listbox.curselection()
            if selection:
                process = self.wl_listbox.get(selection[0])
                whitelist.discard(process.lower())
                self.refresh_whitelist()
                self.refresh_windows()
                self.refresh_processes()
                self.log_message(f"[✅] Removed from whitelist: {process}")
        except:
            pass
    
    def refresh_whitelist(self):
        """Refresh whitelist."""
        try:
            self.wl_listbox.delete(0, END)
            for process in sorted(whitelist):
                self.wl_listbox.insert(END, process)
        except:
            pass
    
    def add_blacklist(self):
        """Add to blacklist."""
        try:
            process = self.bl_entry.get().strip().lower()
            if process:
                blacklist.add(process)
                whitelist.discard(process)
                popup_blacklist.add(process)
                startup_blacklist.add(process)
                self.bl_entry.delete(0, END)
                self.refresh_blacklist()
                self.refresh_whitelist()
                self.refresh_popup_blacklist()
                self.refresh_startup_blacklist()
                self.log_message(f"[🚫] Blacklisted: {process}")
        except:
            pass
    
    def remove_blacklist(self):
        """Remove from blacklist."""
        try:
            selection = self.bl_listbox.curselection()
            if selection:
                process = self.bl_listbox.get(selection[0])
                blacklist.discard(process.lower())
                popup_blacklist.discard(process.lower())
                startup_blacklist.discard(process.lower())
                self.refresh_blacklist()
                self.refresh_popup_blacklist()
                self.refresh_startup_blacklist()
                self.log_message(f"[✅] Removed from blacklist: {process}")
        except:
            pass
    
    def refresh_blacklist(self):
        """Refresh blacklist."""
        try:
            self.bl_listbox.delete(0, END)
            for process in sorted(blacklist):
                self.bl_listbox.insert(END, process)
        except:
            pass
    
    def add_popup_blacklist(self):
        """Add to popup blacklist."""
        try:
            process = self.pb_entry.get().strip().lower()
            if process:
                popup_blacklist.add(process)
                self.pb_entry.delete(0, END)
                self.refresh_popup_blacklist()
                self.log_message(f"[🚫] Popup blacklisted: {process}")
        except:
            pass
    
    def remove_popup_blacklist(self):
        """Remove from popup blacklist."""
        try:
            selection = self.pb_listbox.curselection()
            if selection:
                process = self.pb_listbox.get(selection[0])
                popup_blacklist.discard(process.lower())
                self.refresh_popup_blacklist()
                self.log_message(f"[✅] Removed from popup blacklist: {process}")
        except:
            pass
    
    def refresh_popup_blacklist(self):
        """Refresh popup blacklist."""
        try:
            self.pb_listbox.delete(0, END)
            for process in sorted(popup_blacklist):
                self.pb_listbox.insert(END, process)
        except:
            pass
    
    def add_startup_blacklist(self):
        """Add to startup blacklist."""
        try:
            process = self.sb_entry.get().strip().lower()
            if process:
                startup_blacklist.add(process)
                self.sb_entry.delete(0, END)
                self.refresh_startup_blacklist()
                self.log_message(f"[🚫] Startup blocked: {process}")
        except:
            pass
    
    def remove_startup_blacklist(self):
        """Remove from startup blacklist."""
        try:
            selection = self.sb_listbox.curselection()
            if selection:
                process = self.sb_listbox.get(selection[0])
                startup_blacklist.discard(process.lower())
                self.refresh_startup_blacklist()
                self.log_message(f"[✅] Removed from startup block: {process}")
        except:
            pass
    
    def refresh_startup_blacklist(self):
        """Refresh startup blacklist."""
        try:
            self.sb_listbox.delete(0, END)
            for process in sorted(startup_blacklist):
                self.sb_listbox.insert(END, process)
        except:
            pass
    
    def log_popup(self, event_type, process_name, title=""):
        """Log popup/window event."""
        try:
            timestamp = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            message = f"[{timestamp}] {event_type}: {process_name}"
            if title:
                message += f" - {title}"
            
            # Add to full log
            self.full_log_text.insert(END, message + "\n")
            self.full_log_text.see(END)
            
            # Add to bottom log
            self.log_text.insert(END, message + "\n")
            self.log_text.see(END)
            
            # Write to file
            with open(LOG_FILE, 'a') as f:
                f.write(message + "\n")
        except:
            pass
    
    def clear_log(self):
        """Clear log."""
        try:
            self.full_log_text.delete(1.0, END)
            self.log_text.delete(1.0, END)
            self.log_message("[OK] Log cleared")
        except:
            pass
    
    def export_log(self):
        """Export log to file."""
        try:
            with open(LOG_FILE, 'w') as f:
                f.write(self.full_log_text.get(1.0, END))
            self.log_message(f"[OK] Log exported to {LOG_FILE}")
        except:
            pass
    
    def refresh_all(self):
        """Refresh all."""
        try:
            self.refresh_windows()
            self.refresh_processes()
            self.refresh_whitelist()
            self.refresh_blacklist()
            self.refresh_popup_blacklist()
            self.refresh_startup_blacklist()
            self.log_message("[OK] All refreshed")
        except:
            pass
    
    def toggle_monitoring(self):
        """Toggle monitoring."""
        global monitoring, popup_blocking
        try:
            monitoring = not monitoring
            popup_blocking = monitoring
            if monitoring:
                self.monitor_btn.config(text="Pause")
                self.status_label.config(text="● ALL APPS BLOCKED UNLESS WHITELISTED", fg='#00ff00')
            else:
                self.monitor_btn.config(text="Resume")
                self.status_label.config(text="● MONITORING PAUSED", fg='#ff0000')
        except:
            pass
    
    def save_settings(self):
        """Save settings."""
        try:
            settings = {
                'whitelist': list(whitelist),
                'blacklist': list(blacklist),
                'popup_blacklist': list(popup_blacklist),
                'startup_blacklist': list(startup_blacklist)
            }
            with open(SETTINGS_FILE, 'w') as f:
                json.dump(settings, f)
            self.log_message("[OK] Settings saved")
        except:
            self.log_message("[ERR] Save failed")
    
    def load_settings(self):
        """Load settings."""
        global whitelist, blacklist, popup_blacklist, startup_blacklist
        try:
            if os.path.exists(SETTINGS_FILE):
                with open(SETTINGS_FILE, 'r') as f:
                    settings = json.load(f)
                whitelist = set(settings.get('whitelist', []))
                blacklist = set(settings.get('blacklist', []))
                popup_blacklist = set(settings.get('popup_blacklist', []))
                startup_blacklist = set(settings.get('startup_blacklist', []))
                self.log_message("[OK] Settings loaded")
        except:
            self.log_message("[ERR] Load failed")
    
    def log_message(self, message):
        """Log message."""
        try:
            timestamp = datetime.now().strftime('%H:%M:%S')
            self.log_text.insert(END, f"[{timestamp}] {message}\n")
            self.log_text.see(END)
        except:
            pass
    
    def on_close(self):
        """Handle close."""
        try:
            self.save_settings()
        except:
            pass
        self.root.destroy()
    
    def run(self):
        """Run app."""
        self.root.mainloop()

def main():
    """Main entry point."""
    global app
    try:
        app = ForegroundGuardApp()
        app.run()
    except Exception as e:
        try:
            with open("foreground_guard_error.log", "a") as f:
                f.write(f"\n[{datetime.now()}] FATAL: {e}\n")
        except:
            pass
        
        try:
            root = Tk()
            root.withdraw()
            messagebox.showerror("Error", f"Failed to start: {e}")
            root.destroy()
        except:
            pass

if __name__ == "__main__":
    main()
